import datetime
import decimal
import uuid
from sqlalchemy import event, inspect
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import Session
from app.models.audit_log import AuditLog
from app.models.role_permission import RolePermission

# AuditLog itself is excluded to avoid auditing the audit trail.
#
# RolePermission is excluded for a different reason: it has a composite
# `(role_id, permission_id)` primary key and no single `id` column at all,
# so `entity_id = getattr(obj, "id", None)` below silently resolves to
# None for it. `audit_logs.entity_id` is NOT NULL, so auditing it via the
# ORM crashes with a NotNullViolationError on insert (confirmed on a fresh
# database: the very first RolePermission row inserted during
# `scripts/seed.py` crashed this way). A synthetic entity_id derived from
# the composite key (e.g. f"{obj.role_id}:{obj.permission_id}") was
# considered, but entity_id is a UUID column, so that would require either
# a new migration to widen the column (out of scope for this fix) or
# writing a non-UUID string into a UUID column (rejected by Postgres the
# same way). Plain exclusion keeps this consistent with AuditLog's
# precedent and reflects that role_permissions is a pure link/join table
# with no independently meaningful "entity" to audit.
AUDITED_EXCLUDE = {AuditLog, RolePermission}

# Tracks which (resolved) session classes already have the interceptor's
# listeners attached, so `register_audit_interceptor` is safe to call more
# than once for the same underlying session class (e.g. once eagerly by a
# test module, and later again when it is wired onto the production session
# factory) without double-writing audit rows.
_REGISTERED_SESSION_CLASSES: set = set()


def _resolve_sync_session_class(session_class):
    """Resolve `session_class` to the synchronous `Session` subclass that
    actually flushes, since ORM-level events like `before_flush`/
    `after_flush` are not supported directly on `async_sessionmaker`/
    `AsyncSession` targets — SQLAlchemy's asyncio extension always delegates
    flush/commit work to an internally-held sync `Session` (by default the
    plain `sqlalchemy.orm.Session` class, unless a custom
    `sync_session_class` was passed to the sessionmaker).
    """
    if isinstance(session_class, async_sessionmaker):
        return session_class.kw.get("sync_session_class", Session)
    return session_class


def _jsonable(value):
    """Coerce a column value into something the JSONB codec can serialize.

    `before`/`after` are stored as JSONB, and column values routinely
    include types (UUID, datetime) the JSON encoder can't handle on its
    own, for every audited model (every model here has `created_at`/
    `updated_at` timestamp columns). `Numeric` columns (e.g. `Site.area_m2`)
    are loaded back from Postgres as `decimal.Decimal`, which the JSON
    encoder also rejects, so it is coerced the same way. Array columns
    (e.g. `Anomaly.data_source_ids`, `ARRAY(UUID(...))`) are loaded back as
    plain Python lists whose *elements* are still these same unserializable
    types, so each element is coerced recursively too.
    """
    if isinstance(value, (uuid.UUID, datetime.date, datetime.time, decimal.Decimal)):
        return str(value)
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _model_to_dict(obj) -> dict:
    mapper = inspect(obj).mapper
    result = {}
    for col in mapper.columns:
        result[col.name] = _jsonable(getattr(obj, col.name))
    return result


def register_audit_interceptor(session_class) -> None:
    session_class = _resolve_sync_session_class(session_class)
    if session_class in _REGISTERED_SESSION_CLASSES:
        return
    _REGISTERED_SESSION_CLASSES.add(session_class)

    @event.listens_for(session_class, "before_flush")
    def before_flush(session: Session, flush_context, instances):
        pending = []
        for obj in list(session.new):
            if type(obj) in AUDITED_EXCLUDE:
                continue
            pending.append(("create", obj, None, None))
        for obj in list(session.dirty):
            if type(obj) in AUDITED_EXCLUDE or not session.is_modified(obj):
                continue
            history_before = {}
            for attr in inspect(obj).mapper.column_attrs:
                hist = inspect(obj).attrs[attr.key].history
                if hist.deleted:
                    history_before[attr.key] = _jsonable(hist.deleted[0])
            pending.append(("update", obj, history_before, None))
        for obj in list(session.deleted):
            if type(obj) in AUDITED_EXCLUDE:
                continue
            pending.append(("delete", obj, _model_to_dict(obj), None))

        session.info["_pending_audit_entries"] = session.info.get("_pending_audit_entries", []) + pending

    @event.listens_for(session_class, "after_flush")
    def after_flush(session: Session, flush_context):
        pending = session.info.pop("_pending_audit_entries", [])
        for action, obj, before_override, after_override in pending:
            table_name = obj.__tablename__
            entity_id = getattr(obj, "id", None)
            organization_id = getattr(obj, "organization_id", None)
            after_data = after_override if action == "delete" else _model_to_dict(obj)
            before_data = before_override if action != "create" else None
            session.add(AuditLog(
                organization_id=organization_id,
                action=action,
                entity_type=table_name,
                entity_id=entity_id,
                before=before_data,
                after=None if action == "delete" else after_data,
            ))

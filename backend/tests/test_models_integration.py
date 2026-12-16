def test_integrations_table_has_expected_columns_and_constraints():
    from app.models.integration import Integration
    cols = {c.name for c in Integration.__table__.columns}
    assert {"id", "organization_id", "type", "name", "config", "credential_ref", "status",
            "last_heartbeat_at", "health_status", "created_at", "updated_at"} <= cols
    assert Integration.__table__.c.organization_id.nullable is False
    assert Integration.__table__.c.type.nullable is False
    assert Integration.__table__.c.credential_ref.nullable is True
    assert Integration.__table__.c.last_heartbeat_at.nullable is True
    constraint_names = {c.name for c in Integration.__table__.constraints}
    assert "ck_integrations_type" in constraint_names
    assert "ck_integrations_status" in constraint_names
    assert "ck_integrations_health_status" in constraint_names


def test_integration_type_is_restricted_to_the_two_v1_reference_connectors():
    from app.models.integration import Integration
    ck = next(c for c in Integration.__table__.constraints if c.name == "ck_integrations_type")
    # V1 scope boundary (ADR-0020): bacnet/opc_ua/manufacturer_api/bms/ems are NOT in this
    # constraint's text at all, unlike baselines.method's IPMVP_B/C/D placeholders.
    assert "modbus_tcp" in str(ck.sqltext) and "mqtt" in str(ck.sqltext)
    for excluded in ("bacnet", "opc_ua", "manufacturer_api", "bms", "ems"):
        assert excluded not in str(ck.sqltext)

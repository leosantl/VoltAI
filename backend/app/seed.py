from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.organization import Organization
from app.models.user import User
from app.models.membership import Membership

DEMO_USER_EMAIL = "admin@demo.voltai.local"

PERMISSION_CATALOG = [
    ("users.manage", "Create/update/remove users and memberships"),
    ("users.view", "View users and memberships"),
    ("memberships.manage", "Invite/change roles of memberships"),
    ("sites.write", "Create/update regions, sites and utility accounts"),
    ("sites.read", "View regions, sites and utility accounts"),
    ("meters.write", "Create/update meters"),
    ("meters.read", "View meters"),
    ("readings.write", "Import meter readings and manage ingestion batches"),
    ("readings.read", "View meter readings and ingestion batch status"),
    ("bills.write", "Upload and correct energy bills and their line items"),
    ("bills.read", "View energy bills, their line items and comparison/audit history"),
    ("bills.audit", "Confirm an energy bill into audited status"),
    ("tariffs.write", "Create/update tariffs"),
    ("tariffs.read", "View tariffs"),
    ("dashboard.read", "View consumption dashboards, portfolio drill-down and executive KPIs"),
    ("anomalies.read", "View detected anomalies (central de anomalias + detalhamento)"),
    ("anomalies.resolve", "Mark an anomaly as investigating or resolved (with a cause note)"),
    ("forecasts.read", "View consumption/cost/demand forecasts and scenario simulations"),
    ("forecasts.simulate", "Run a what-if scenario simulation against a site's base forecast"),
    ("recommendations.read", "View efficiency recommendations and their priority ranking"),
    ("recommendations.manage", "Create, approve or reject efficiency recommendations"),
    ("action_plans.read", "View action plans, their status and before/after estimate"),
    ("action_plans.manage", "Create action plans and transition their status"),
    ("notifications.read", "View and acknowledge your own in-app notifications"),
    ("measurements.read", "View energy baselines and estimated/verified savings measurements"),
    ("measurements.manage", "Register a new baseline version or a savings measurement"),
    ("integrations.read", "View configured IoT integrations and their connection/heartbeat health"),
    ("integrations.manage", "Create an integration, test its connection, and activate/deactivate it"),
    ("reports.read", "View executive/technical/audit reports"),
    ("reports.export", "Export a report as PDF, XLSX or CSV"),
    ("benchmarking.read", "View internal benchmarking between comparable units"),
    ("notification_preferences.manage", "View and change your own notification mute preferences"),
    ("audit_logs.read", "Search the organization's activity audit trail"),
    ("organizations.manage", "View and update organization-wide settings"),
    ("roles.read", "View the system roles and their permission catalog"),
    ("platform.read", "View cross-organization platform administration data"),
    ("platform.manage", "Manage cross-organization feature flags"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage",
                  "sites.write", "sites.read", "meters.write", "meters.read",
                  "readings.write", "readings.read",
                  "bills.write", "bills.read", "bills.audit", "tariffs.write", "tariffs.read",
                  "dashboard.read", "anomalies.read", "anomalies.resolve",
                  "forecasts.read", "forecasts.simulate",
                  "recommendations.read", "recommendations.manage",
                  "action_plans.read", "action_plans.manage", "notifications.read",
                  "measurements.read", "measurements.manage",
                  "integrations.read", "integrations.manage",
                  "reports.read", "reports.export", "benchmarking.read",
                  "notification_preferences.manage", "audit_logs.read", "organizations.manage",
                  "roles.read"],
    "facility_manager": ["users.view", "sites.write", "sites.read",
                          "meters.write", "meters.read",
                          "readings.write", "readings.read",
                          "bills.write", "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "anomalies.resolve",
                          "forecasts.read", "forecasts.simulate",
                          "recommendations.read", "recommendations.manage",
                          "action_plans.read", "action_plans.manage", "notifications.read",
                          "measurements.read", "measurements.manage",
                          "integrations.read",
                          "reports.read", "reports.export", "benchmarking.read",
                          "notification_preferences.manage"],
    "auditor": ["users.view", "sites.read", "meters.read", "readings.read",
                "bills.write", "bills.read", "bills.audit", "tariffs.read",
                "dashboard.read", "anomalies.read", "forecasts.read",
                "recommendations.read", "action_plans.read", "notifications.read",
                "measurements.read", "integrations.read",
                "reports.read", "reports.export", "benchmarking.read",
                "notification_preferences.manage", "audit_logs.read"],
    "executive_viewer": ["sites.read", "meters.read", "readings.read",
                          "bills.read", "tariffs.read",
                          "dashboard.read", "anomalies.read", "forecasts.read",
                          "recommendations.read", "action_plans.read", "notifications.read",
                          "measurements.read", "integrations.read",
                          "reports.read", "reports.export", "benchmarking.read",
                          "notification_preferences.manage"],
    "platform_admin": ["platform.read", "platform.manage"],
}


async def _get_or_create_permission(session: AsyncSession, code: str, description: str) -> Permission:
    existing = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one_or_none()
    if existing:
        return existing
    perm = Permission(code=code, description=description)
    session.add(perm)
    await session.flush()
    return perm


async def _get_or_create_system_role(session: AsyncSession, name: str) -> Role:
    existing = (await session.execute(
        select(Role).where(Role.name == name, Role.organization_id.is_(None))
    )).scalar_one_or_none()
    if existing:
        return existing
    role = Role(name=name, organization_id=None, is_system_role=True)
    session.add(role)
    await session.flush()
    return role


async def seed_permissions_and_system_roles(session: AsyncSession) -> None:
    permissions_by_code: dict[str, Permission] = {}
    for code, description in PERMISSION_CATALOG:
        permissions_by_code[code] = await _get_or_create_permission(session, code, description)

    for role_name, codes in SYSTEM_ROLES.items():
        role = await _get_or_create_system_role(session, role_name)
        for code in codes:
            existing_link = (await session.execute(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id == permissions_by_code[code].id,
                )
            )).scalar_one_or_none()
            if existing_link is None:
                session.add(RolePermission(role_id=role.id, permission_id=permissions_by_code[code].id))
    await session.flush()


async def seed_demo_org(session: AsyncSession) -> None:
    org = (await session.execute(select(Organization).where(Organization.name == "VoltAI Demo Org"))
           ).scalar_one_or_none()
    if org is None:
        org = Organization(name="VoltAI Demo Org", status="active")
        session.add(org)
        await session.flush()

    user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one_or_none()
    if user is None:
        user = User(email=DEMO_USER_EMAIL, full_name="Demo Org Admin", status="active")
        session.add(user)
        await session.flush()

    org_admin_role = (await session.execute(
        select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
    )).scalar_one()

    membership = (await session.execute(
        select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
    )).scalar_one_or_none()
    if membership is None:
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=org_admin_role.id,
                                status="active"))
    await session.flush()


PLATFORM_ADMIN_EMAIL = "platform-admin@voltai.internal"


async def seed_platform_org(session: AsyncSession) -> None:
    org = (await session.execute(
        select(Organization).where(Organization.is_platform.is_(True)))).scalar_one_or_none()
    if org is None:
        org = Organization(name="VoltAI Platform", status="active", is_platform=True)
        session.add(org)
        await session.flush()

    user = (await session.execute(
        select(User).where(User.email == PLATFORM_ADMIN_EMAIL))).scalar_one_or_none()
    if user is None:
        user = User(email=PLATFORM_ADMIN_EMAIL, full_name="VoltAI Platform Admin", status="active")
        session.add(user)
        await session.flush()

    platform_admin_role = (await session.execute(
        select(Role).where(Role.name == "platform_admin", Role.organization_id.is_(None))
    )).scalar_one()

    membership = (await session.execute(
        select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
    )).scalar_one_or_none()
    if membership is None:
        session.add(Membership(organization_id=org.id, user_id=user.id,
                                role_id=platform_admin_role.id, status="active"))
    await session.flush()


E2E_USER_EMAIL = "e2e@voltai.local"


async def seed_e2e_org(session: AsyncSession) -> None:
    """Fase 12 (ADR-0030): a dedicated organization + user for the Playwright E2E suite, kept
    separate from 'VoltAI Demo Org' so E2E runs never mutate data a backend integration test also
    relies on."""
    org = (await session.execute(
        select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one_or_none()
    if org is None:
        org = Organization(name="VoltAI E2E Org", status="active")
        session.add(org)
        await session.flush()

    user = (await session.execute(
        select(User).where(User.email == E2E_USER_EMAIL))).scalar_one_or_none()
    if user is None:
        user = User(email=E2E_USER_EMAIL, full_name="E2E Test User", status="active")
        session.add(user)
        await session.flush()

    org_admin_role = (await session.execute(
        select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
    )).scalar_one()

    membership = (await session.execute(
        select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
    )).scalar_one_or_none()
    if membership is None:
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=org_admin_role.id,
                                status="active"))
    await session.flush()


async def seed_all(session: AsyncSession) -> None:
    await seed_permissions_and_system_roles(session)
    await seed_demo_org(session)
    await seed_platform_org(session)
    await seed_e2e_org(session)

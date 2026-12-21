from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.api.routes_health import router as health_router
from app.api.routes_auth import router as auth_router
from app.api.routes_memberships import router as memberships_router
from app.api.routes_regions import router as regions_router
from app.api.routes_sites import router as sites_router
from app.api.routes_utility_accounts import router as utility_accounts_router
from app.api.routes_meters import router as meters_router
from app.api.routes_ingestion import router as ingestion_router
from app.api.routes_tariffs import router as tariffs_router
from app.api.routes_bills import router as bills_router
from app.api.routes_dashboard import router as dashboard_router
from app.api.routes_anomalies import router as anomalies_router
from app.api.routes_forecasts import router as forecasts_router
from app.api.routes_notifications import router as notifications_router
from app.api.routes_recommendations import router as recommendations_router
from app.api.routes_action_plans import router as action_plans_router
from app.api.routes_integrations import router as integrations_router
from app.api.routes_feature_flags import router as feature_flags_router
from app.api.routes_roles import router as roles_router
from app.api.routes_organizations import router as organizations_router
from app.api.routes_audit import router as audit_router
from app.api.routes_benchmarking import router as benchmarking_router
from app.api.routes_reports import router as reports_router
from app.api.routes_platform import router as platform_router
from app.api.routes_users import router as users_router


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_allowed_origins.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(memberships_router)
    application.include_router(regions_router)
    application.include_router(sites_router)
    application.include_router(utility_accounts_router)
    application.include_router(meters_router)
    application.include_router(ingestion_router)
    application.include_router(tariffs_router)
    application.include_router(bills_router)
    application.include_router(dashboard_router)
    application.include_router(anomalies_router)
    application.include_router(forecasts_router)
    application.include_router(notifications_router)
    application.include_router(recommendations_router)
    application.include_router(action_plans_router)
    application.include_router(integrations_router)
    application.include_router(feature_flags_router)
    application.include_router(roles_router)
    application.include_router(organizations_router)
    application.include_router(audit_router)
    application.include_router(benchmarking_router)
    application.include_router(reports_router)
    application.include_router(platform_router)
    application.include_router(users_router)
    return application


app = create_app()

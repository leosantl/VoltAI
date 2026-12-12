from fastapi import FastAPI
from app.api.routes_health import router as health_router


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    application.include_router(health_router)
    return application


app = create_app()

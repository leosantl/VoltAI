from fastapi import FastAPI


def create_app() -> FastAPI:
    application = FastAPI(title="VoltAI Enterprise API")
    return application


app = create_app()

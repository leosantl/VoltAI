from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://voltai:voltai@db:5432/voltai"
    redis_url: str = "redis://redis:6379/0"
    session_secret: str = "dev-secret-change-me"
    session_ttl_seconds: int = 8 * 60 * 60
    keycloak_issuer: str = "http://keycloak:8080/realms/voltai"
    keycloak_client_id: str = "voltai-api"
    keycloak_client_secret: str = "dev-only-not-a-real-secret"
    environment: str = "development"
    file_storage_dir: str = "./var/storage"
    bill_review_confidence_threshold: float = 0.8
    cors_allowed_origins: str = "http://localhost:3000"

    model_config = SettingsConfigDict(env_prefix="VOLTAI_", env_file=".env", extra="ignore")


settings = Settings()

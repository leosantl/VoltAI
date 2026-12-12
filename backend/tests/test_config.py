def test_settings_read_overrides_from_env(monkeypatch):
    monkeypatch.setenv("VOLTAI_DATABASE_URL", "postgresql+asyncpg://u:p@h:5432/d")
    monkeypatch.setenv("VOLTAI_REDIS_URL", "redis://h:6379/1")
    from app.config import Settings
    s = Settings()
    assert s.database_url == "postgresql+asyncpg://u:p@h:5432/d"
    assert s.redis_url == "redis://h:6379/1"


def test_settings_have_safe_defaults():
    from app.config import Settings
    s = Settings()
    assert s.session_ttl_seconds == 8 * 60 * 60
    assert s.keycloak_issuer.endswith("/realms/voltai")

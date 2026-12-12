def test_app_is_a_fastapi_instance():
    from fastapi import FastAPI
    from app.main import app
    assert isinstance(app, FastAPI)
    assert app.title == "VoltAI Enterprise API"

from fastapi import APIRouter, Depends
from app.auth.dependencies import get_current_session

router = APIRouter()


@router.get("/healthz")
async def healthz(session: dict = Depends(get_current_session)) -> dict:
    return {"status": "ok"}

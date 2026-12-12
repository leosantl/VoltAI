import json
import secrets
from redis.asyncio import Redis
from app.config import settings

SESSION_PREFIX = "session:"


class SessionStore:
    def __init__(self, redis: Redis, ttl_seconds: int = settings.session_ttl_seconds):
        self._redis = redis
        self._ttl = ttl_seconds

    async def create(self, data: dict) -> str:
        session_id = secrets.token_urlsafe(32)
        await self._redis.set(SESSION_PREFIX + session_id, json.dumps(data), ex=self._ttl)
        return session_id

    async def get(self, session_id: str) -> dict | None:
        raw = await self._redis.get(SESSION_PREFIX + session_id)
        return json.loads(raw) if raw else None

    async def delete(self, session_id: str) -> None:
        await self._redis.delete(SESSION_PREFIX + session_id)

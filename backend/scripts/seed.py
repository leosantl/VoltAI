import asyncio
from app.db import AsyncSessionLocal
from app.seed import seed_all


async def main() -> None:
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
    print("Seed complete.")


if __name__ == "__main__":
    asyncio.run(main())

"""Apply init_db.sql. Run before the server starts: python -m app.init_db"""

import asyncio
from pathlib import Path

from app.database import async_engine

SCHEMA = Path(__file__).resolve().parents[1] / "init_db.sql"


async def apply_schema() -> None:
    async with async_engine.begin() as conn:
        raw = await conn.get_raw_connection()
        # asyncpg runs a multi-statement script only through its own execute().
        await raw.driver_connection.execute(SCHEMA.read_text())
    await async_engine.dispose()


if __name__ == "__main__":
    asyncio.run(apply_schema())

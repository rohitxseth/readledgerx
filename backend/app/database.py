import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncConnection
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://user:password@localhost:5433/readledger"
)

async_engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)


async def get_db():
    async with async_engine.begin() as conn:
        yield conn

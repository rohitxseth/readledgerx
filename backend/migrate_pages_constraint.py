"""
Migration script to update pages constraint to allow 0 pages
Run this once to update the database constraint
"""

import asyncio
import asyncpg
import os
from dotenv import load_dotenv

load_dotenv()


async def migrate():
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres123@localhost:5432/readledger",
    )

    # Convert asyncpg URL format
    db_url = DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")

    conn = await asyncpg.connect(db_url)

    try:
        print("Dropping old constraint...")
        await conn.execute(
            "ALTER TABLE reading_sessions DROP CONSTRAINT IF EXISTS reading_sessions_pages_check;"
        )
        await conn.execute(
            "ALTER TABLE reading_sessions DROP CONSTRAINT IF EXISTS chk_pages_positive;"
        )

        print("Adding new constraint (pages >= 0)...")
        await conn.execute(
            "ALTER TABLE reading_sessions ADD CONSTRAINT reading_sessions_pages_check CHECK (pages >= 0);"
        )

        print("✅ Migration completed successfully!")
    except Exception as e:
        print(f"❌ Migration failed: {e}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(migrate())

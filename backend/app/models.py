"""
SQLAlchemy Core table definitions matching init_db.sql schema.
No ORM models, no relationships, no session usage.
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    MetaData,
    Table,
    Column,
    String,
    Integer,
    DateTime,
    Date,
    ForeignKey,
    Text,
    ARRAY,
    CheckConstraint,
    Boolean,
    Index,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import TIMESTAMP

metadata = MetaData()

# ==============================================================================
# USERS TABLE
# ==============================================================================
users = Table(
    "users",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("uuid_generate_v4()"),
    ),
    Column("email", Text, unique=True, nullable=False),
    Column("password_hash", Text, nullable=True),
    Column("auth_provider", Text, nullable=False, server_default="local"),
    Column("is_active", Boolean, nullable=False, server_default="true"),
    Column("last_login_at", TIMESTAMP(timezone=True), nullable=True),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    ),
    CheckConstraint("auth_provider IN ('local', 'google')", name="chk_auth_provider"),
)

# ==============================================================================
# BOOKS TABLE
# ==============================================================================
books = Table(
    "books",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("uuid_generate_v4()"),
    ),
    Column("google_volume_id", Text, unique=True, nullable=False),
    Column("title", Text, nullable=False),
    Column("subtitle", Text, nullable=True),
    Column("authors", ARRAY(Text), nullable=True),
    Column("published_year", Integer, nullable=True),
    Column("description", Text, nullable=True),
    Column("page_count", Integer, nullable=True),
    Column("categories", ARRAY(Text), nullable=True),
    Column("thumbnail_url", Text, nullable=True),
    Column("language", Text, nullable=True),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    ),
    CheckConstraint("page_count IS NULL OR page_count > 0", name="chk_page_count"),
    CheckConstraint(
        "published_year IS NULL OR (published_year >= 1000 AND published_year <= 2100)",
        name="chk_published_year",
    ),
)

# Books: Case-insensitive title index
Index("idx_books_title", text("LOWER(title)"))

# ==============================================================================
# READING_SESSIONS TABLE
# ==============================================================================
reading_sessions = Table(
    "reading_sessions",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("uuid_generate_v4()"),
    ),
    Column(
        "user_id",
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "book_id",
        UUID(as_uuid=True),
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("pages", Integer, nullable=False),
    Column("read_on", Date, nullable=False),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    ),
    CheckConstraint("pages > 0", name="chk_pages_positive"),
)

# Reading sessions indexes
Index("idx_reading_sessions_user_id", reading_sessions.c.user_id)
Index("idx_reading_sessions_book_id", reading_sessions.c.book_id)
Index("idx_reading_sessions_read_on", reading_sessions.c.read_on)
Index("idx_rs_user_book", reading_sessions.c.user_id, reading_sessions.c.book_id)

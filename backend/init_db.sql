-- Initialize ReadLedger database schema (Production-Ready)
-- Run this on PostgreSQL to set up tables
-- Date: January 19, 2026

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ==============================================================================
-- USERS TABLE: Authentication and user identity
-- Purpose: JWT-based auth with support for local and OAuth providers
-- ==============================================================================
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT,  -- NULL for OAuth users
    auth_provider TEXT NOT NULL DEFAULT 'local' CHECK (auth_provider IN ('local', 'google')),
    is_active BOOLEAN DEFAULT TRUE,
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==============================================================================
-- BOOKS TABLE: Global canonical book catalog
-- Purpose: Canonicalized books using Google Books volumeId
-- ==============================================================================
CREATE TABLE IF NOT EXISTS books (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    google_volume_id TEXT UNIQUE NOT NULL,  -- Canonical identity
    title TEXT NOT NULL,
    authors TEXT[],
    page_count INT CHECK (page_count > 0),
    thumbnail_url TEXT,
    published_year INT CHECK (published_year >= 1000 AND published_year <= 2100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==============================================================================
-- READING_SESSIONS TABLE: Core fact table (event-based, append-only)
-- Purpose: Source of truth for reading activity
-- ==============================================================================
CREATE TABLE IF NOT EXISTS reading_sessions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id UUID NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    pages INT NOT NULL CHECK (pages > 0),
    read_on DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==============================================================================
-- INDEXES: Performance optimization for common query patterns
-- ==============================================================================

-- Users: Implicit index on email via UNIQUE constraint

-- Books: Case-insensitive title search
CREATE INDEX IF NOT EXISTS idx_books_title ON books(LOWER(title));

-- Reading Sessions: Single-column indexes for basic queries
CREATE INDEX IF NOT EXISTS idx_reading_sessions_user_id ON reading_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_reading_sessions_book_id ON reading_sessions(book_id);
CREATE INDEX IF NOT EXISTS idx_reading_sessions_read_on ON reading_sessions(read_on);

-- Reading Sessions: Composite index for user+book queries
CREATE INDEX IF NOT EXISTS idx_rs_user_book ON reading_sessions(user_id, book_id);

-- ==============================================================================
-- DEFAULT TEST DATA
-- ==============================================================================

-- Insert a default test user
-- Password: "test123" (hashed)
INSERT INTO users (id, email, password_hash, auth_provider) 
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'test@readledger.com',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5NU7vjRJZNGZC',
    'local'
)
ON CONFLICT (id) DO UPDATE SET 
    email = EXCLUDED.email,
    password_hash = EXCLUDED.password_hash,
    auth_provider = EXCLUDED.auth_provider;

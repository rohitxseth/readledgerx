-- Migration: Production-Ready Schema Evolution
-- Purpose: Add data integrity constraints, timezone-aware timestamps, and performance indexes
-- Date: January 19, 2026
-- Execution: Run on existing databases to upgrade to production schema

-- ==============================================================================
-- SECTION 1: ALTER EXISTING TABLES - ADD CONSTRAINTS
-- ==============================================================================

-- Users Table: Add CHECK constraint on auth_provider
-- Ensures only 'local' or 'google' auth providers are allowed
ALTER TABLE users 
ADD CONSTRAINT chk_auth_provider 
CHECK (auth_provider IN ('local', 'google'));

-- Books Table: Add CHECK constraint on page_count
-- Ensures page count is positive when present
ALTER TABLE books 
ADD CONSTRAINT chk_page_count_positive 
CHECK (page_count IS NULL OR page_count > 0);

-- Books Table: Add published_year column with validation
-- Reasonable bounds: books published between 1000 and 2100
ALTER TABLE books 
ADD COLUMN IF NOT EXISTS published_year INT 
CHECK (published_year IS NULL OR (published_year >= 1000 AND published_year <= 2100));

-- Reading Sessions Table: Add CHECK constraint on pages
-- Ensures pages read is always positive (core business rule)
ALTER TABLE reading_sessions 
ADD CONSTRAINT chk_pages_positive 
CHECK (pages > 0);

-- ==============================================================================
-- SECTION 2: CONVERT TIMESTAMPS TO TIMESTAMPTZ
-- ==============================================================================
-- Assumes existing timestamps are UTC and allows PostgreSQL default conversion
-- TIMESTAMPTZ stores timezone information and is production best practice

-- Users Table: Convert timestamp columns to timezone-aware
ALTER TABLE users 
ALTER COLUMN last_login_at TYPE TIMESTAMPTZ USING last_login_at AT TIME ZONE 'UTC';

ALTER TABLE users 
ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';

-- Books Table: Convert timestamp columns to timezone-aware
ALTER TABLE books 
ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';

-- Reading Sessions Table: Convert timestamp columns to timezone-aware
ALTER TABLE reading_sessions 
ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';

-- ==============================================================================
-- SECTION 3: ADD PERFORMANCE INDEXES
-- ==============================================================================

-- Composite index for common query pattern: user's reading sessions for specific book
-- Supports queries like: SELECT * FROM reading_sessions WHERE user_id = ? AND book_id = ?
-- Kept alongside single-column user_id index for query flexibility
CREATE INDEX IF NOT EXISTS idx_rs_user_book ON reading_sessions(user_id, book_id);

-- NOTE: Keep existing indexes:
-- - idx_reading_sessions_user_id (single-column user queries)
-- - idx_reading_sessions_book_id (single-column book queries)
-- - idx_reading_sessions_read_on (date-based analytics)
-- - idx_books_title (case-insensitive title search)

-- ==============================================================================
-- MIGRATION COMPLETE
-- ==============================================================================
-- Schema is now production-ready with:
-- ✓ Data integrity constraints (CHECK clauses)
-- ✓ Timezone-aware timestamps (TIMESTAMPTZ)
-- ✓ Performance indexes (composite + single-column)
-- ✓ Defensive programming (positive values, enum validation)
-- ✓ Event-based design preserved (reading_sessions append-only)

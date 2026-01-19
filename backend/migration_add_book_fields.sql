-- Migration: Add new fields to books table
-- Date: January 19, 2026
-- Description: Adds subtitle, description, categories, and language fields to books table

-- Add new columns to books table
ALTER TABLE books ADD COLUMN IF NOT EXISTS subtitle TEXT;
ALTER TABLE books ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE books ADD COLUMN IF NOT EXISTS categories TEXT[];
ALTER TABLE books ADD COLUMN IF NOT EXISTS language TEXT;

-- Reorder columns for better organization (optional, PostgreSQL 12+)
-- Note: This is cosmetic and doesn't affect functionality
-- If you want to reorder, you'll need to recreate the table

-- The new column order will be:
-- 1. id
-- 2. google_volume_id
-- 3. title
-- 4. subtitle (NEW)
-- 5. authors
-- 6. published_year
-- 7. description (NEW)
-- 8. page_count
-- 9. categories (NEW)
-- 10. thumbnail_url
-- 11. language (NEW)
-- 12. created_at

-- Verify the changes
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_name = 'books'
ORDER BY ordinal_position;

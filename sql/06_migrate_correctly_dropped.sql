USE hex_intel;

-- 1) Add new review field for drop quality assessment.
ALTER TABLE reviews ADD COLUMNS (
  correctly_dropped STRING
);

-- 2) Backfill existing rows so old reviews remain queryable.
UPDATE reviews
SET correctly_dropped = 'n/a'
WHERE correctly_dropped IS NULL;

-- 3) Recreate views so dashboards expose the new metric.
-- Run: sql/02_create_views.sql


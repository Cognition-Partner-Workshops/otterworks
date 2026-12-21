ALTER TABLE analytics_daily_summary
    ADD COLUMN IF NOT EXISTS bytes_uploaded BIGINT;

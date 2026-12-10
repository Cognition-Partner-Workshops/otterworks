-- Both predicates need an index for ClickHouse to prune granules under OR.
ALTER TABLE default.otel_logs
    ADD INDEX IF NOT EXISTS idx_run_id LogAttributes['run'] TYPE bloom_filter(0.01) GRANULARITY 1,
    ADD INDEX IF NOT EXISTS idx_body_run_substring Body TYPE ngrambf_v1(8, 65536, 3, 0) GRANULARITY 1;

ALTER TABLE default.otel_logs
    MATERIALIZE INDEX idx_run_id,
    MATERIALIZE INDEX idx_body_run_substring;

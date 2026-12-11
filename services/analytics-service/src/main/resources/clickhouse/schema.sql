CREATE DATABASE IF NOT EXISTS app_analytics ENGINE = Atomic;

CREATE TABLE IF NOT EXISTS app_analytics.analytics_events_incoming_native (
    id Int64,
    event_id String,
    event_type LowCardinality(String),
    user_id LowCardinality(String),
    resource_id LowCardinality(String),
    resource_type LowCardinality(String),
    metadata String,
    occurred_at String,
    event_time DateTime64(9, 'UTC') MATERIALIZED fromUnixTimestamp64Nano(toInt64(occurred_at), 'UTC'),
    storage_bytes Int64 MATERIALIZED toInt64OrZero(JSONExtractString(metadata, 'bytes')),
    PROJECTION by_time (SELECT event_time, _part_offset ORDER BY event_time)
)
ENGINE = ReplacingMergeTree
ORDER BY id
SETTINGS deduplicate_merge_projection_mode = 'rebuild';

CREATE TABLE IF NOT EXISTS app_analytics.analytics_events
AS app_analytics.analytics_events_incoming_native;

CREATE TABLE IF NOT EXISTS app_analytics.documents (
    id Nullable(String),
    content_type Nullable(String),
    created_at Nullable(String)
)
ENGINE = MergeTree
ORDER BY id
SETTINGS allow_nullable_key = 1;

CREATE TABLE IF NOT EXISTS app_analytics.users (
    id Nullable(String),
    created_at Nullable(String)
)
ENGINE = MergeTree
ORDER BY id
SETTINGS allow_nullable_key = 1;

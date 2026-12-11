CREATE DATABASE IF NOT EXISTS app_analytics ENGINE = Atomic;

CREATE TABLE IF NOT EXISTS app_analytics.analytics_events (
    id Nullable(String),
    event_id Nullable(String),
    event_type Nullable(String),
    user_id Nullable(String),
    resource_id Nullable(String),
    resource_type Nullable(String),
    metadata Nullable(String),
    occurred_at Nullable(String)
)
ENGINE = ReplacingMergeTree
ORDER BY id
SETTINGS allow_nullable_key = 1;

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

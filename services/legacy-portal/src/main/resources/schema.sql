CREATE SCHEMA IF NOT EXISTS portal_operations;

CREATE TABLE IF NOT EXISTS portal_operations.saved_search (
    id bigint PRIMARY KEY, user_id varchar(100) NOT NULL, label varchar(120) NOT NULL,
    phrase varchar(120) NOT NULL, announcement_id bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS portal_operations.notification (
    id bigint PRIMARY KEY, user_id varchar(100) NOT NULL, feedback_id bigint NOT NULL,
    status varchar(20) NOT NULL
);
CREATE TABLE IF NOT EXISTS portal_operations.audit_entry (
    id bigint PRIMARY KEY, feedback_id bigint NOT NULL, action varchar(50) NOT NULL
);
CREATE TABLE IF NOT EXISTS portal_operations.billing_statement (
    id bigint PRIMARY KEY, user_id varchar(100) NOT NULL, period char(7) NOT NULL,
    amount_cents bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS portal_operations.profile_photo (
    id bigint PRIMARY KEY, user_id varchar(100) NOT NULL, asset_key varchar(200) NOT NULL
);
CREATE TABLE IF NOT EXISTS portal_operations.export_manifest (
    id bigint PRIMARY KEY, object_key varchar(200) NOT NULL
);

CREATE INDEX IF NOT EXISTS saved_search_user_idx ON portal_operations.saved_search (user_id, id);
CREATE INDEX IF NOT EXISTS notification_user_idx ON portal_operations.notification (user_id, id);
CREATE INDEX IF NOT EXISTS audit_feedback_idx ON portal_operations.audit_entry (feedback_id, id);
CREATE INDEX IF NOT EXISTS statement_user_idx ON portal_operations.billing_statement (user_id, id);
CREATE INDEX IF NOT EXISTS photo_user_idx ON portal_operations.profile_photo (user_id, id);

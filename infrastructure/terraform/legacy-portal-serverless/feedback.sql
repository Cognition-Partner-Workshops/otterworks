ALTER TABLE feedback.feedback ADD COLUMN IF NOT EXISTS submission_id varchar(36);
CREATE UNIQUE INDEX IF NOT EXISTS feedback_submission_id_unique ON feedback.feedback (submission_id);

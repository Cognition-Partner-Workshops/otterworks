DO $$
BEGIN
    IF to_regclass('feedback.submission_outbox') IS NOT NULL THEN
        TRUNCATE feedback.submission_outbox, feedback.feedback RESTART IDENTITY;
    ELSE
        TRUNCATE feedback.feedback RESTART IDENTITY;
    END IF;
END
$$;

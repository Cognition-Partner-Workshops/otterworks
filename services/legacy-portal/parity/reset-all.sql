DO $$
BEGIN
    IF to_regclass('feedback.submission_outbox') IS NOT NULL THEN
        TRUNCATE feedback.submission_outbox RESTART IDENTITY;
    END IF;
    TRUNCATE announcements.announcement, user_preferences.user_preference, feedback.feedback RESTART IDENTITY;
END
$$;

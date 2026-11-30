package com.otterworks.legacyportal.notifications;

import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public class NotificationDigestJob {
    private final JdbcTemplate jdbc;

    public NotificationDigestJob(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public List<String> recipients() {
        return jdbc.queryForList(
                "select distinct user_id from portal_operations.notification where status = 'pending'", String.class);
    }
}

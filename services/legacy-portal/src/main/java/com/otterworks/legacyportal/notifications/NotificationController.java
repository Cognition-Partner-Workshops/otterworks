package com.otterworks.legacyportal.notifications;

import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class NotificationController {
    private final JdbcTemplate jdbc;

    public NotificationController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/notifications")
    public List<Map<String, Object>> notifications(@RequestParam String userId) {
        return jdbc.queryForList(
                "select n.id as \"id\", n.status as \"status\", f.id as \"feedbackId\" "
                        + "from portal_operations.notification n "
                        + "join feedback.feedback f on f.id = n.feedback_id and f.user_id = n.user_id "
                        + "where n.user_id = ? order by n.id desc limit 50", userId);
    }
}

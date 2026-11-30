package com.otterworks.legacyportal.audit;

import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class AuditExportController {
    private final JdbcTemplate jdbc;

    public AuditExportController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/audit-export")
    public List<Map<String, Object>> auditExport(@RequestParam String userId) {
        return jdbc.queryForList(
                "select a.id as \"id\", a.action as \"action\", a.feedback_id as \"feedbackId\" from portal_operations.audit_entry a "
                        + "join feedback.feedback f on f.id = a.feedback_id "
                        + "where f.user_id = ? order by a.id desc limit 100", userId);
    }
}

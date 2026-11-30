package com.otterworks.legacyportal.billing;

import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class BillingStatementController {
    private final JdbcTemplate jdbc;

    public BillingStatementController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/billing-statements")
    public List<Map<String, Object>> statements(@RequestParam String userId) {
        return jdbc.queryForList(
                "select b.id as \"id\", b.period as \"period\", b.amount_cents as \"amountCents\", p.locale as \"locale\" "
                        + "from portal_operations.billing_statement b "
                        + "join user_preferences.user_preference p on p.user_id = b.user_id "
                        + "where b.user_id = ? order by b.period desc, b.id desc limit 12", userId);
    }
}

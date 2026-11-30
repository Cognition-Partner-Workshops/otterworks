package com.otterworks.legacyportal.reconciliation;

import java.time.LocalDate;
import java.util.Map;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class PartnerReceiptController {
    private final JdbcTemplate jdbc;

    public PartnerReceiptController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/partner-receipts/closeout")
    public Map<String, Object> closeout(
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate statementDate,
            @RequestParam String userId) {
        String period = statementDate.withDayOfMonth(1).toString().substring(0, 7);
        return jdbc.queryForObject("select count(*) as statement_count, coalesce(sum(amount_cents), 0) as total_cents "
                        + "from portal_operations.billing_statement where period = ? and user_id = ?",
                (row, i) -> Map.of("period", period, "statementCount", row.getLong("statement_count"),
                        "totalCents", row.getLong("total_cents")), period, userId);
    }
}

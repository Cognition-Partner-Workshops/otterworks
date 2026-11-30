package com.otterworks.legacyportal.billing;

import java.time.YearMonth;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ConditionalOnProperty(prefix = "portal.billing-ledger", name = "text-export", havingValue = "true")
class BillingLedgerDownloadController {
    private final JdbcTemplate jdbc;

    BillingLedgerDownloadController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/billing-ledger.txt")
    ResponseEntity<String> download(@RequestParam String userId, @RequestParam String period) {
        if (!period.matches("[0-9]{4}-(0[1-9]|1[0-2])")) {
            return ResponseEntity.badRequest().build();
        }
        StringBuilder rows = new StringBuilder("STATEMENT|PERIOD|TOTAL_CENTS\n");
        jdbc.query("select id, period, amount_cents from portal_operations.billing_statement "
                        + "where user_id = ? and period = ? order by id limit 200",
                row -> {
                    rows.append(row.getLong(1)).append('|').append(YearMonth.parse(row.getString(2).trim()))
                            .append('|').append(row.getLong(3)).append('\n');
                }, userId, period);
        return ResponseEntity.ok().contentType(MediaType.TEXT_PLAIN)
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=statement-" + period + ".txt")
                .body(rows.toString());
    }
}

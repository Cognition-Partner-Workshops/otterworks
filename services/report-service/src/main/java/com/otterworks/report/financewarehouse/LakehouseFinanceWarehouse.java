package com.otterworks.report.financewarehouse;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.function.BiFunction;

public class LakehouseFinanceWarehouse implements FinanceWarehouse {
    private final BiFunction<String, Integer, JsonNode> query;

    public LakehouseFinanceWarehouse(BiFunction<String, Integer, JsonNode> query) {
        this.query = query;
    }

    @Override
    public FinanceReconciliation reconcile(int period) {
        JsonNode summary = query.apply("report_summary", period).get(0);
        List<UnreconciledInvoice> invoices = new ArrayList<>();
        for (JsonNode row : query.apply("report_overdue", period)) {
            invoices.add(new UnreconciledInvoice(
                    value(row, "INVOICE_NUMBER"), value(row, "ACCOUNT_NUMBER"), value(row, "INVOICE_DATE"),
                    Integer.parseInt(value(row, "DAYS_OVERDUE")), decimal(row, "TOTAL_AMOUNT"), decimal(row, "PAID")));
        }
        return new FinanceReconciliation(Integer.parseInt(value(summary, "PERIOD_ID")),
                decimal(summary, "INVOICED_TOTAL"), decimal(summary, "PAID_TOTAL"),
                decimal(summary, "AR_GL_BALANCE"), invoices);
    }

    private static BigDecimal decimal(JsonNode row, String column) {
        return new BigDecimal(value(row, column));
    }

    private static String value(JsonNode row, String column) {
        JsonNode value = row.get(column);
        return value.isNull() ? null : value.asText();
    }
}

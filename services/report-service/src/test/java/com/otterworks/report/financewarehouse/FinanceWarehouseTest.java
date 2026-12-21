package com.otterworks.report.financewarehouse;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.math.BigDecimal;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

public class FinanceWarehouseTest {
    @Test
    public void dalBindsPeriodAndMapsDecimals() throws Exception {
        ObjectMapper mapper = new ObjectMapper();
        JsonNode summary = mapper.readTree("[{\"PERIOD_ID\":\"202601\",\"INVOICED_TOTAL\":\"18250.75\","
                + "\"PAID_TOTAL\":\"12000.25\",\"AR_GL_BALANCE\":\"6250.50\"}]");
        JsonNode overdue = mapper.readTree("[{\"INVOICE_NUMBER\":\"INV-2026-004812\","
                + "\"ACCOUNT_NUMBER\":\"ACC-0000012\",\"INVOICE_DATE\":\"2026-01-05\","
                + "\"DAYS_OVERDUE\":\"65\",\"TOTAL_AMOUNT\":\"4800.00\",\"PAID\":\"1200.00\"}]");
        FinanceReconciliation result = new LakehouseFinanceWarehouse((query, period) -> {
            assertEquals(Integer.valueOf(202601), period);
            if ("report_summary".equals(query)) {
                return summary;
            }
            assertEquals("report_overdue", query);
            return overdue;
        }).reconcile(202601);
        assertEquals(new BigDecimal("0.00"), result.variance);
        assertEquals(new BigDecimal("18250.75"), result.invoicedTotal);
        assertEquals(1, result.unreconciledInvoices.size());
        UnreconciledInvoice invoice = result.unreconciledInvoices.get(0);
        assertEquals("INV-2026-004812", invoice.invoiceNo);
        assertEquals("ACC-0000012", invoice.accountNo);
        assertEquals("2026-01-05", invoice.invoiceDate);
        assertEquals(65, invoice.daysOverdue);
        assertEquals(new BigDecimal("4800.00"), invoice.amountDue);
        assertEquals(new BigDecimal("1200.00"), invoice.paid);
    }

    @Test
    public void endpointReturnsReportAndEmptyPeriod() throws Exception {
        MockMvc mvc = mvc(period -> new FinanceReconciliation(period,
                new BigDecimal("0.00"), new BigDecimal("0.00"), new BigDecimal("0.00")));
        mvc.perform(get("/api/v1/reports/finance-reconciliation").param("period", "202602"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.period").value(202602))
                .andExpect(jsonPath("$.unreconciledInvoices").isEmpty())
                .andExpect(jsonPath("$.invoicedTotal").value(0)).andExpect(jsonPath("$.variance").value(0));
        MockMvc populated = mvc(period -> new FinanceReconciliation(period,
                new BigDecimal("100.00"), new BigDecimal("40.00"), new BigDecimal("59.00"),
                Collections.singletonList(new UnreconciledInvoice("INV-2026-004812", "ACC-0000012",
                        "2026-01-05", 65, new BigDecimal("100.00"), new BigDecimal("40.00")))));
        populated.perform(get("/api/v1/reports/finance-reconciliation").param("period", "202601"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.variance").value(1))
                .andExpect(jsonPath("$.unreconciledInvoices[0].invoiceNo").value("INV-2026-004812"));
    }

    @Test
    public void invalidPeriodsNeverReachWarehouse() throws Exception {
        MockMvc mvc = mvc(period -> {
            throw new AssertionError("warehouse must not be called");
        });
        for (String period : new String[]{"202613", "202600", "20261", "202601 OR 1=1", ""}) {
            mvc.perform(get("/api/v1/reports/finance-reconciliation").param("period", period))
                    .andExpect(status().isBadRequest());
        }
        mvc.perform(get("/api/v1/reports/finance-reconciliation")).andExpect(status().isBadRequest());
    }

    @Test
    public void warehouseErrorsReturn503WithoutDetails() throws Exception {
        mvc(period -> {
            throw new DataAccessResourceFailureException("private connection details");
        })
                .perform(get("/api/v1/reports/finance-reconciliation").param("period", "202601"))
                .andExpect(status().isServiceUnavailable());
    }

    @Test
    public void flagDisablesBeansAndDefaultDoesNotConnect() {
        new ApplicationContextRunner().withUserConfiguration(FinanceWarehouseConfig.class,
                FinanceReconciliationController.class).run(context ->
                        assertTrue(context.containsBean("financeWarehouse")));
        new ApplicationContextRunner().withUserConfiguration(FinanceWarehouseConfig.class,
                FinanceReconciliationController.class).withPropertyValues("finance.warehouse.enabled=false")
                .run(context -> assertEquals(0, context.getBeansOfType(FinanceWarehouse.class).size()));
    }

    private MockMvc mvc(FinanceWarehouse warehouse) {
        return MockMvcBuilders.standaloneSetup(new FinanceReconciliationController(warehouse)).build();
    }
}

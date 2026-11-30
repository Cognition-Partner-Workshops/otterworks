package com.otterworks.legacyportal.billing;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

@SpringBootTest(properties = "portal.billing-ledger.text-export=true")
@AutoConfigureMockMvc
@Transactional
class BillingLedgerDownloadTest {
    @Autowired private JdbcTemplate jdbc;
    @Autowired private MockMvc mvc;

    @Test
    void exportsOnlyStatementsForThatPeriodAndUser() throws Exception {
        jdbc.update("insert into portal_operations.billing_statement values "
                + "(241, 'ledger-a', '2026-04', 785), (242, 'ledger-a', '2026-05', 145), "
                + "(243, 'ledger-b', '2026-04', 1900)");
        mvc.perform(get("/api/billing-ledger.txt").param("userId", "ledger-a").param("period", "2026-04"))
                .andExpect(status().isOk()).andExpect(content().contentTypeCompatibleWith("text/plain"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=statement-2026-04.txt"))
                .andExpect(content().string("STATEMENT|PERIOD|TOTAL_CENTS\n241|2026-04|785\n"));
    }

    @Test
    void rejectsInvalidMonth() throws Exception {
        mvc.perform(get("/api/billing-ledger.txt").param("userId", "ledger-a").param("period", "2026-16"))
                .andExpect(status().isBadRequest());
    }
}

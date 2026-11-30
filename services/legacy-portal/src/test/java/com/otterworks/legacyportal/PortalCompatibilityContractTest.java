package com.otterworks.legacyportal;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class PortalCompatibilityContractTest {
    @Autowired private MockMvc mvc;
    @Autowired private JdbcTemplate jdbc;

    @Test
    void partnerStatementCloseoutIncludesOnlyTheRequestedMonth() throws Exception {
        jdbc.update("insert into portal_operations.billing_statement values "
                + "(871, 'desk-a', '2026-06', 750), (872, 'desk-b', '2026-06', 840), "
                + "(873, 'desk-a', '2026-05', 33)");
        mvc.perform(get("/api/partner-receipts/closeout").param("statementDate", "2026-06-30")
                        .param("userId", "desk-a"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.period").value("2026-06"))
                .andExpect(jsonPath("$.statementCount").value(1))
                .andExpect(jsonPath("$.totalCents").value(750));
    }

    @Test
    void olderPhotoClientsCanStillReadTheirAliases() throws Exception {
        jdbc.update("insert into portal_operations.profile_photo values "
                + "(991, 'photo-b', 'photos/photo-b.png'), (990, 'photo-a', 'photos/photo-a.png')");
        mvc.perform(get("/api/photo-aliases").param("userId", "photo-a"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].aliasId").value(990))
                .andExpect(jsonPath("$[0].assetKey").value("photos/photo-a.png"));
    }

    @Test
    void defaultDeploymentDoesNotEnableTheDeskOrTextLedger() throws Exception {
        mvc.perform(get("/desk-reporting")).andExpect(status().isNotFound());
        mvc.perform(get("/api/desk-reports")).andExpect(status().isNotFound());
        mvc.perform(get("/api/billing-ledger.txt").param("userId", "photo-a").param("period", "2026-06"))
                .andExpect(status().isNotFound());
    }
}

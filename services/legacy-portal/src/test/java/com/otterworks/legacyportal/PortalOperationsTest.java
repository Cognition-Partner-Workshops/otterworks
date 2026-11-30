package com.otterworks.legacyportal;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.BeforeEach;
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
class PortalOperationsTest {
    @Autowired JdbcTemplate jdbc;
    @Autowired MockMvc mvc;

    @BeforeEach
    void seed() {
        jdbc.update("insert into announcements.announcement (id, title, body, published, created_at) "
                + "values (900, 'Delivery schedule', 'Next delivery on Tuesday', true, current_timestamp)");
        jdbc.update("insert into feedback.feedback (id, user_id, message, rating, created_at) "
                + "values (901, 'operation-user', 'Useful notice', 5, current_timestamp)");
        jdbc.update("insert into user_preferences.user_preference (user_id, email_notifications, locale, theme) "
                + "values ('operation-user', true, 'fr-FR', 'light')");
        jdbc.update("insert into portal_operations.saved_search values (1, 'operation-user', 'Schedule', 'delivery', 900)");
        jdbc.update("insert into portal_operations.notification values (1, 'operation-user', 901, 'pending')");
        jdbc.update("insert into portal_operations.audit_entry values (1, 901, 'feedback_received')");
        jdbc.update("insert into portal_operations.billing_statement values (1, 'operation-user', '2026-11', 2500)");
        jdbc.update("insert into portal_operations.profile_photo values (1, 'operation-user', 'photos/profile-1.png')");
    }

    @Test
    void routesReadTheRelatedPortalData() throws Exception {
        mvc.perform(get("/api/saved-searches").param("userId", "operation-user"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].announcementTitle").value("Delivery schedule"));
        mvc.perform(get("/api/notifications").param("userId", "operation-user"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].feedbackId").value(901));
        mvc.perform(get("/api/audit-export").param("userId", "operation-user"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].action").value("feedback_received"));
        mvc.perform(get("/api/billing-statements").param("userId", "operation-user"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].amountCents").value(2500));
        mvc.perform(get("/api/profile-photos").param("userId", "operation-user"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].locale").value("fr-FR"));
    }

    @Test
    void retiredRoutesReturnNotFound() throws Exception {
        mvc.perform(get("/api/v1/announcement-feed")).andExpect(status().isNotFound());
        mvc.perform(get("/api/archive/export-manifest")).andExpect(status().isNotFound());
    }
}

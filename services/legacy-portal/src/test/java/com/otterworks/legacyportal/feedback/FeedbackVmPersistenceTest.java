package com.otterworks.legacyportal.feedback;

import static org.assertj.core.api.Assertions.assertThat;

import com.otterworks.legacyportal.LegacyPortalApplication;
import com.otterworks.legacyportal.savedsearch.SavedSearchController;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.jdbc.core.JdbcTemplate;

class FeedbackVmPersistenceTest {

    @Test
    void pendingReceiptSurvivesReopeningTheVmDatabase(@TempDir Path state) {
        String store = "file:" + state.resolve("legacyportal");
        String id;
        try (ConfigurableApplicationContext app = start(store)) {
            assertThat(app.getBean(SavedSearchController.class).savedSearches("vm-user")).isEmpty();
            id = app.getBean(FeedbackIntake.class).accept("vm-user", 5, "Keep me across restarts");
        }
        try (ConfigurableApplicationContext app = start(store)) {
            app.getBean(FeedbackIntake.class).drain();
            assertThat(app.getBean(JdbcTemplate.class).queryForObject(
                    "select message from feedback.feedback where submission_id = ?", String.class, id))
                    .isEqualTo("Keep me across restarts");
        }
    }

    private ConfigurableApplicationContext start(String store) {
        return new SpringApplicationBuilder(LegacyPortalApplication.class).web(WebApplicationType.NONE)
                .run("--PORTAL_H2_STORE=" + store, "--portal.feedback.worker.enabled=false");
    }
}

package com.otterworks.legacyportal.feedback;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties = "portal.feedback.worker.enabled=false")
@AutoConfigureMockMvc
class FeedbackAcceptanceTest {

    @DynamicPropertySource
    static void isolateOutboxStore(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> "jdbc:h2:mem:feedback-acceptance;DB_CLOSE_DELAY=-1;"
                + "INIT=CREATE SCHEMA IF NOT EXISTS ANNOUNCEMENTS\\;CREATE SCHEMA IF NOT EXISTS USER_PREFERENCES\\;"
                + "CREATE SCHEMA IF NOT EXISTS FEEDBACK");
    }

    @Autowired private MockMvc mvc;
    @Autowired private FeedbackIntake intake;
    @Autowired private ObjectMapper json;
    @Autowired private JdbcTemplate jdbc;

    @Test
    void commitsAcceptanceBeforeMaterializingTheRow() throws Exception {
        String body = mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"userId\":\"acceptance-test\",\"rating\":4,\"message\":\"On time\"}"))
                .andExpect(status().isAccepted())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andReturn().getResponse().getContentAsString();
        String id = json.readTree(body).get("submissionId").asText();
        assertThat(UUID.fromString(id).toString()).isEqualTo(id);
        assertThat(jdbc.queryForObject("select count(*) from feedback.submission_outbox where id = ?",
                Integer.class, id)).isEqualTo(1);
        mvc.perform(get("/api/feedback").param("userId", "acceptance-test"))
                .andExpect(content().json("[]"));

        intake.drain();
        intake.drain();

        assertThat(jdbc.queryForObject("select count(*) from feedback.submission_outbox where id = ?",
                Integer.class, id)).isZero();
        assertThat(jdbc.queryForObject("select count(*) from feedback.feedback where submission_id = ?",
                Integer.class, id)).isEqualTo(1);
        mvc.perform(get("/api/feedback").param("userId", "acceptance-test"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].message").value("On time"))
                .andExpect(jsonPath("$[0].submissionId").doesNotExist());
    }

    @Test
    void rejectsUnacceptableReceiptBeforeEnqueueing() throws Exception {
        for (String accept : new String[]{"application/xml", "application/json;q=0, */*;q=1",
                "application/json;profile", "application/json\"", "application/json;q=1e0",
                "application/json;profile=, */*"}) {
            mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                            .header("Accept", accept)
                            .content("{\"userId\":\"xml-client\",\"rating\":5,\"message\":\"On time\"}"))
                    .andExpect(status().isNotAcceptable())
                    .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                    .andExpect(content().string(""));
        }
        assertThat(jdbc.queryForObject(
                "select count(*) from feedback.submission_outbox where user_id = 'xml-client'",
                Integer.class)).isZero();
    }

    @Test
    void rejectsAnUnofferedReceiptProfileButAcceptsWildcardFallback() throws Exception {
        String profile = "application/json;profile=\"https://example.org/feedback-v2\"";
        String body = "{\"userId\":\"profile-client\",\"rating\":5,\"message\":\"On time\"}";
        String outboxQuery = "select count(*) from feedback.submission_outbox where user_id = 'profile-client'";
        mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .header("Accept", profile).content(body))
                .andExpect(status().isNotAcceptable())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(content().string(""));
        assertThat(jdbc.queryForObject(outboxQuery, Integer.class)).isZero();
        mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .header("Accept", profile + ";q=0, */*;q=1").content(body))
                .andExpect(status().isAccepted())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.submissionId").isString());
        assertThat(jdbc.queryForObject(outboxQuery, Integer.class)).isEqualTo(1);
    }

    @Test
    void acceptsEmptyMediaParameterSlotsBeforeEnqueueing() throws Exception {
        mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .header("Accept", "application/json;")
                        .content("{\"userId\":\"empty-slot\",\"rating\":5,\"message\":\"On time\"}"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.submissionId").isString());
    }

    @Test
    void negotiatesTheJsonRepresentationForBothReads() throws Exception {
        for (String path : new String[]{"/api/feedback?userId=acceptance-test", "/api/feedback/average-rating"}) {
            for (String accept : new String[]{"application/xml", "application/json;q=0",
                    "application/json;q=0, */*;q=1", "application/vnd.test+json", "*/*;q=0", "garbage, */*",
                    "application/json;note=\"a,b;c\";q=0",
                    "application/json;profile=\"https://example.org/feedback-v2\"",
                    "application/json;profile", "application/json\"", "application/json;q=1e0",
                    "application/json;profile=, */*", "application/json;;q=0;"}) {
                mvc.perform(get(path).header("Accept", accept))
                        .andExpect(status().isNotAcceptable())
                        .andExpect(header().string("Vary", "Accept"))
                        .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                        .andExpect(content().string(""));
            }
            for (String accept : new String[]{"text/html, application/*;q=0.5", "*", "application/json; q = 0.5",
                    "application/json;", "application/json; ;q=0.5;",
                    "application/json;profile=\"https://example.org/feedback-v2\";q=0, */*;q=1",
                    "application/json;profile=\"https://example.org/feedback-v2\";q=0, application/json;q=0.5"}) {
                mvc.perform(get(path).header("Accept", accept))
                        .andExpect(status().isOk())
                        .andExpect(header().string("Vary", "Accept"))
                        .andExpect(content().contentType(MediaType.APPLICATION_JSON));
            }
            mvc.perform(get(path).header("Accept", "application/json;q=0", "*/*;q=1"))
                    .andExpect(status().isNotAcceptable())
                    .andExpect(content().contentType(MediaType.APPLICATION_JSON));
        }
        mvc.perform(get("/api/feedback").accept(MediaType.APPLICATION_XML))
                .andExpect(status().isNotAcceptable());
        mvc.perform(get("/api/feedback").accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isBadRequest())
                .andExpect(header().string("Vary", "Accept"));
    }

    @Test
    void validatesMediaTypeEvenForEmptyPosts() throws Exception {
        mvc.perform(post("/api/feedback").accept(MediaType.APPLICATION_JSON).contentType(MediaType.TEXT_PLAIN))
                .andExpect(status().isUnsupportedMediaType());
        mvc.perform(post("/api/feedback").accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isUnsupportedMediaType());
        mvc.perform(post("/api/feedback").accept(MediaType.APPLICATION_XML).contentType(MediaType.APPLICATION_JSON))
                .andExpect(status().isNotAcceptable())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(content().string(""));
        mvc.perform(post("/api/feedback").accept(MediaType.APPLICATION_JSON).contentType(MediaType.APPLICATION_JSON))
                .andExpect(status().isBadRequest());
    }

    @Test
    void rejectsInvalidSubmissionWithoutEnqueueing() throws Exception {
        mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"userId\":\"invalid-test\",\"rating\":\"4\",\"message\":\"On time\"}"))
                .andExpect(status().isBadRequest());
        assertThat(jdbc.queryForObject(
                "select count(*) from feedback.submission_outbox where user_id = 'invalid-test'",
                Integer.class)).isZero();
    }
}

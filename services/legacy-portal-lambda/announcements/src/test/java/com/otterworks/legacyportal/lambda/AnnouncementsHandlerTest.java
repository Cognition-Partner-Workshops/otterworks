package com.otterworks.legacyportal.lambda;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;

class AnnouncementsHandlerTest {
    private static final String PATH = "/api/announcements";
    private static final Instant NOW = Instant.parse("2026-11-30T12:34:56.123456Z");
    private static final ObjectMapper JSON = new ObjectMapper();
    private final MemoryRepository store = new MemoryRepository();
    private final List<Announcement> events = new ArrayList<>();
    private final AnnouncementsHandler handler = new AnnouncementsHandler(
            store, events::add, Clock.fixed(NOW, ZoneOffset.UTC), Map.of(
                    "RUN_TOKEN", "test-run", "AWS_LAMBDA_FUNCTION_NAME", "test-announcements",
                    "AWS_LAMBDA_FUNCTION_VERSION", "3"));

    @Test
    void eventFailureReturnsServerErrorAndOnlyCreateIsCompensated() {
        var handler = new AnnouncementsHandler(store, ignored -> {
            throw new IllegalStateException("event delivery failed");
        }, Clock.fixed(NOW, ZoneOffset.UTC), Map.of());
        var created = handler.handleRequest(Map.of("httpMethod", "POST", "path", PATH,
                "headers", Map.of("Content-Type", "application/json"),
                "body", "{\"title\":\"Release\",\"body\":\"Available now\"}"));
        assertEquals(500, status(created));
        assertTrue(store.list(false).isEmpty());
        store.create("Release", "Available now", false, NOW);
        var published = handler.handleRequest(Map.of("httpMethod", "POST", "path", PATH + "/1/publish"));
        assertEquals(500, status(published));
        assertTrue(store.find(1).orElseThrow().published());
        assertEquals(1, store.list(false).size());
    }

    @Test
    void httpV2CreateReadAndPublish() throws Exception {
        var created = send("POST", PATH, Map.of("content-type", "application/json"),
                "{\"title\":\"Release\",\"body\":\"Available now\",\"published\":\"false\"}");
        assertEquals(201, status(created));
        assertEquals(JSON.readTree("""
                {"id":1,"title":"Release","body":"Available now","published":false,
                 "createdAt":"2026-11-30T12:34:56.123456Z"}
                """), body(created));
        assertEquals(body(created), body(send("GET", PATH + "/1", Map.of(), "")));
        assertEquals("[]", send("GET", PATH, Map.of(), "").get("body"));
        var published = send("POST", PATH + "/1/publish", Map.of(), "");
        assertEquals(200, status(published));
        assertTrue(body(published).path("published").asBoolean());
        assertEquals(body(published), body(send("GET", PATH, Map.of(), "")).get(0));
        assertEquals(List.of(false, true), events.stream().map(Announcement::published).toList());
    }

    @Test
    void restV1PreservesQueryParametersAndCaseInsensitiveHeaders() throws Exception {
        store.create("Draft", "Pending", false, NOW);
        var event = Map.<String, Object>of("httpMethod", "GET", "path", PATH,
                "headers", Map.of("aCcEpT", "application/json"),
                "multiValueQueryStringParameters", Map.of("publishedOnly", List.of("false", "true")));
        assertEquals("Draft", body(handler.handleRequest(event)).path(0).path("title").asText());
        assertEquals("Draft", body(send("GET", PATH + "?publishedOnly=%66alse", Map.of(), ""))
                .path(0).path("title").asText());
    }

    @Test
    void restV1DecodesBase64BinaryBodyWithItsCharset() throws Exception {
        String bytes = Base64.getEncoder().encodeToString(
                "{\"title\":\"café\",\"body\":\"test\"}".getBytes(StandardCharsets.ISO_8859_1));
        var event = Map.<String, Object>of("httpMethod", "POST", "path", PATH,
                "headers", Map.of("Content-Type", "application/json;charset=ISO-8859-1"),
                "isBase64Encoded", true, "body", bytes);
        assertEquals("café", body(handler.handleRequest(event)).path("title").asText());
    }

    @Test
    void restV1BinaryJsonDoesNotChangeOrdinaryUtf8Responses() throws Exception {
        String bytes = Base64.getEncoder().encodeToString(
                "{\"title\":\"café\",\"body\":\"test\"}".getBytes(StandardCharsets.UTF_8));
        var event = Map.<String, Object>of("httpMethod", "POST", "path", PATH,
                "headers", Map.of("Content-Type", "application/json", "Accept", "application/json"),
                "isBase64Encoded", true, "body", bytes);
        var response = handler.handleRequest(event);
        assertEquals(201, status(response));
        assertEquals(false, response.get("isBase64Encoded"));
        assertEquals("café", body(response).path("title").asText());
    }

    @Test
    void invalidCreateCannotWriteOrEmitAnEvent() {
        var json = Map.of("Content-Type", "application/json");
        for (String input : List.of("", "bad", "null", "{}", "[]",
                "{\"title\":\" \",\"body\":\"valid\"}", "{\"title\":\"t\",\"body\":\"b\",\"published\":\"no\"}",
                "{\"title\":\"" + "x".repeat(201) + "\",\"body\":\"valid\"}")) {
            assertEquals(400, status(send("POST", PATH, json, input)), input);
        }
        assertEquals(415, status(send("POST", PATH, Map.of("Content-Type", "text/plain"), "bad")));
        assertEquals("application/json, application/*+json",
                ((Map<?, ?>) send("POST", PATH, Map.of("Content-Type", "text/plain"), "bad").get("headers")).get("Accept"));
        assertTrue(store.data.isEmpty());
        assertTrue(events.isEmpty());
    }

    @Test
    void reportsMissingAndInvalidItemsAndUnsupportedMethods() throws Exception {
        var missing = send("GET", PATH + "/22", Map.of(), "");
        assertEquals(404, status(missing));
        assertFalse(((Map<?, ?>) missing.get("headers")).containsKey("Vary"));
        assertEquals("announcement 22 not found", body(missing).path("message").asText());
        assertEquals(400, status(send("GET", PATH + "/abc", Map.of(), "")));
        assertEquals(400, status(send("GET", PATH + "?publishedOnly=maybe", Map.of(), "")));
        var put = send("PUT", PATH, Map.of(), "");
        assertEquals(405, status(put));
        assertTrue(((Map<?, ?>) put.get("headers")).get("Allow").toString().contains("POST"));
        assertEquals("POST, GET", ((Map<?, ?>) put.get("headers")).get("Allow"));
        var delete = send("DELETE", PATH + "/1", Map.of(), "");
        assertEquals(405, status(delete));
        assertEquals("GET", ((Map<?, ?>) delete.get("headers")).get("Allow"));
    }

    @Test
    void commonHealthAndActuatorRoutes() throws Exception {
        var health = send("GET", "/health", Map.of(), "");
        assertEquals(200, status(health));
        assertEquals("UP", body(health).path("status").asText());
        assertEquals("legacy-portal", body(health).path("service").asText());
        assertEquals("OtterWorks Portal (on-prem) - contact portal-support@otterworks.example",
                body(health).path("banner").asText());
        assertEquals("readiness", body(send("GET", "/actuator/health", Map.of(), ""))
                .path("groups").path(1).asText());
        assertEquals("UP", body(send("GET", "/actuator/health/readiness", Map.of(), "")).path("status").asText());
        assertEquals("{}", send("GET", "/actuator/info", Map.of(), "").get("body"));
    }

    @Test
    void healthAndActuatorMatchJavaBodyOrder() {
        assertEquals("{\"status\":\"UP\",\"service\":\"legacy-portal\","
                + "\"banner\":\"OtterWorks Portal (on-prem) - contact portal-support@otterworks.example\"}",
                send("GET", "/health", Map.of(), "").get("body"));
        assertEquals("{\"status\":\"UP\",\"groups\":[\"liveness\",\"readiness\"]}",
                send("GET", "/actuator/health", Map.of(), "").get("body"));
    }

    @Test
    void announcementErrorsMatchJavaBodyOrder() {
        var missing = "{\"error\":\"Not Found\",\"message\":\"announcement 999 not found\"}";
        assertEquals(missing, send("GET", PATH + "/999", Map.of(), "").get("body"));
        assertEquals(missing, send("POST", PATH + "/999/publish", Map.of(), "").get("body"));
        assertEquals("{\"error\":\"Bad Request\",\"message\":\"For input string: \\\"abc\\\"\"}",
                send("GET", PATH + "/abc", Map.of(), "").get("body"));
        assertEquals("{\"error\":\"Bad Request\",\"message\":\"Invalid boolean value [abc]\"}",
                send("GET", PATH + "?publishedOnly=abc", Map.of(), "").get("body"));
    }

    @Test
    void commonIdentityUsesLambdaMetadata() throws Exception {
        var identity = send("GET", "/__lp_local/identity", Map.of(), "");
        assertEquals(200, status(identity));
        assertEquals(JSON.readTree("""
                {"runToken":"test-run","context":"announcements","function":"test-announcements","version":"3"}
                """), body(identity));
    }

    @Test
    void commonUnknownPathPreservesSpringErrorEnvelope() throws Exception {
        var unknown = send("GET", "/HEALTH?ignored=value", Map.of(), "");
        assertEquals(404, status(unknown));
        assertEquals(JSON.readTree("""
                {"status":404,"error":"Not Found","path":"/HEALTH","timestamp":"2026-11-30T12:34:56.123+00:00"}
                """), body(unknown));
        assertEquals("{\"timestamp\":\"2026-11-30T12:34:56.123+00:00\","
                + "\"status\":404,\"error\":\"Not Found\",\"path\":\"/HEALTH\"}", unknown.get("body"));
        var unknownPost = send("POST", "/does-not-exist/nested", Map.of(), "");
        assertEquals(404, status(unknownPost));
        for (var response : List.of(unknown, unknownPost)) {
            assertEquals("Origin, Access-Control-Request-Method, Access-Control-Request-Headers",
                    ((Map<?, ?>) response.get("headers")).get("Vary"));
        }
    }

    @Test
    void commonNegotiatesJsonAndSupportsHead() {
        assertEquals(406, status(send("GET", "/health", Map.of("Accept", "application/xml"), "")));
        assertEquals(200, status(send("GET", "/health", Map.of("Accept", "text/html,*/*;q=0.8"), "")));
        var head = send("HEAD", "/health", Map.of(), "");
        assertEquals(200, status(head));
        assertEquals("", head.get("body"));
        assertFalse((boolean) head.get("isBase64Encoded"));
    }

    private Map<String, Object> send(String method, String target, Map<String, String> headers, String body) {
        String[] path = target.split("\\?", 2);
        Map<String, Object> event = new HashMap<>(Map.of("version", "2.0", "rawPath", path[0],
                "headers", headers, "body", body, "requestContext", Map.of("http", Map.of("method", method))));
        if (path.length == 2) event.put("rawQueryString", path[1]);
        return handler.handleRequest(event);
    }

    private static int status(Map<String, Object> response) {
        return (int) response.get("statusCode");
    }

    private static JsonNode body(Map<String, Object> response) throws Exception {
        return JSON.readTree((String) response.get("body"));
    }

    private static class MemoryRepository implements AnnouncementRepository {
        final Map<Long, Announcement> data = new LinkedHashMap<>();

        public Optional<Announcement> find(long id) {
            return Optional.ofNullable(data.get(id));
        }

        public List<Announcement> list(boolean publishedOnly) {
            return data.values().stream().filter(row -> !publishedOnly || row.published()).toList();
        }

        Announcement create(String title, String body, boolean published, Instant createdAt) {
            return create(title, body, published, createdAt, ignored -> {});
        }

        public Announcement create(String title, String body, boolean published, Instant createdAt, Consumer<Announcement> events) {
            var row = new Announcement(data.size() + 1L, title, body, published, createdAt);
            events.accept(row);
            data.put(row.id(), row);
            return row;
        }

        public Announcement publish(Announcement row, Consumer<Announcement> events) {
            var updated = new Announcement(row.id(), row.title(), row.body(), true, row.createdAt());
            data.put(row.id(), updated);
            events.accept(updated);
            return updated;
        }
    }
}

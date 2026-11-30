package com.otterworks.legacyportal.lambda;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.lang.reflect.Proxy;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;
import software.amazon.awssdk.services.rdsdata.RdsDataClient;
import software.amazon.awssdk.services.rdsdata.model.BadRequestException;
import software.amazon.awssdk.services.rdsdata.model.ExecuteStatementRequest;
import software.amazon.awssdk.services.rdsdata.model.ExecuteStatementResponse;
import software.amazon.awssdk.services.rdsdata.model.Field;

class DataApiAnnouncementRepositoryTest {
    @Test
    void retriesOversizedPagesAtTheSameOffsetAndReturnsEveryRow() {
        List<List<Long>> pages = new ArrayList<>();
        String body = "é".repeat(4000);
        var repository = repository(request -> {
            var limit = request.parameters().get(0).value().longValue();
            var offset = request.parameters().get(1).value().longValue();
            pages.add(List.of(limit, offset));
            assertTrue(request.sql().contains("ORDER BY created_at DESC, ctid"));
            if (limit > 100) {
                throw BadRequestException.builder().message("Database response exceeded size limit").build();
            }
            var records = IntStream.range(offset.intValue(), (int) Math.min(offset + limit, 301))
                    .mapToObj(id -> List.of(Field.builder().longValue((long) id).build(),
                            Field.builder().stringValue("title").build(), Field.builder().stringValue(body).build(),
                            Field.builder().booleanValue(true).build(),
                            Field.builder().stringValue("2026-11-30 00:00:00").build()))
                    .toList();
            return ExecuteStatementResponse.builder().records(records).build();
        });
        var rows = repository.list(true);
        assertEquals(IntStream.range(0, 301).mapToLong(i -> i).boxed().toList(),
                rows.stream().map(Announcement::id).toList());
        assertEquals(body, rows.get(300).body());
        assertEquals(List.of(List.of(500L, 0L), List.of(250L, 0L), List.of(125L, 0L), List.of(62L, 0L),
                List.of(62L, 62L), List.of(62L, 124L), List.of(62L, 186L), List.of(62L, 248L)), pages);
    }

    @Test
    void doesNotRetryUnrelatedDataApiErrors() {
        var failure = BadRequestException.builder().message("Unrelated SQL error").build();
        var repository = repository(request -> { throw failure; });
        assertSame(failure, assertThrows(BadRequestException.class, () -> repository.list(false)));
    }

    @Test
    void createReturnsClockPrecisionAndSubsequentReadReturnsPostgresPrecision() throws Exception {
        var now = Instant.parse("2026-11-30T12:34:56.123456500Z");
        var fields = new ArrayList<>(announcementFields(false));
        fields.set(4, Field.builder().stringValue("2026-11-30 12:34:56.123457").build());
        var repository = repository(request -> {
            if (request.sql().startsWith("INSERT ")) {
                assertEquals("2026-11-30T12:34:56.123457", request.parameters().stream()
                        .filter(parameter -> parameter.name().equals("created_at")).findFirst().orElseThrow()
                        .value().stringValue());
            }
            return ExecuteStatementResponse.builder().records(List.of(fields)).build();
        });
        var handler = new AnnouncementsHandler(repository, ignored -> {}, Clock.fixed(now, ZoneOffset.UTC), Map.of());
        var created = handler.handleRequest(Map.of("httpMethod", "POST", "path", "/api/announcements",
                "headers", Map.of("Content-Type", "application/json"),
                "body", "{\"title\":\"Release\",\"body\":\"Available now\"}"));
        var read = handler.handleRequest(Map.of("httpMethod", "GET", "path", "/api/announcements/1"));
        var json = new ObjectMapper();
        assertEquals(201, created.get("statusCode"));
        assertEquals(now.toString(), json.readTree((String) created.get("body")).path("createdAt").asText());
        assertEquals(200, read.get("statusCode"));
        assertEquals("2026-11-30T12:34:56.123457Z", json.readTree((String) read.get("body")).path("createdAt").asText());
    }

    @Test
    void deletesCommittedCreateAfterFailedDeliveryAndCommitsRetry() {
        List<String> calls = new ArrayList<>();
        List<List<Field>> committed = new ArrayList<>();
        var fields = announcementFields(false);
        var repository = repository(request -> {
            assertEquals("database", request.database());
            assertNull(request.transactionId());
            String sql = request.sql();
            if (sql.startsWith("INSERT INTO announcements.announcement ")) {
                calls.add("insert");
                committed.add(fields);
                return ExecuteStatementResponse.builder().records(List.of(fields)).build();
            }
            if (sql.equals("DELETE FROM announcements.announcement WHERE id = :id")) {
                calls.add("delete");
                assertEquals(1L, request.parameters().get(0).value().longValue());
                committed.clear();
            } else {
                throw new AssertionError(sql);
            }
            return ExecuteStatementResponse.builder().numberOfRecordsUpdated(1L).build();
        });
        var handler = new AnnouncementsHandler(repository, announcement -> {
            assertEquals(1L, announcement.id());
            assertEquals(false, announcement.published());
            assertEquals(List.of(fields), committed);
            boolean firstAttempt = !calls.contains("event");
            calls.add("event");
            if (firstAttempt) throw new IllegalStateException("event unavailable");
        }, Clock.fixed(Instant.parse("2026-11-30T12:34:56Z"), ZoneOffset.UTC), Map.of());
        var request = Map.<String, Object>of("httpMethod", "POST", "path",
                "/api/announcements",
                "headers", Map.of("Content-Type", "application/json"),
                "body", "{\"title\":\"Release\",\"body\":\"Available now\"}");
        assertEquals(500, handler.handleRequest(request).get("statusCode"));
        assertTrue(committed.isEmpty());
        assertEquals(201, handler.handleRequest(request).get("statusCode"));
        assertEquals(List.of(fields), committed);
        assertEquals(List.of("insert", "event", "delete", "insert", "event"), calls);
    }

    @Test
    void keepsFailedPublishCommittedAndRedeliversOnRetry() {
        verifyPublishDelivery(false);
    }

    @Test
    void failedPublishDoesNotUndoOverlappingSuccessfulPublish() {
        verifyPublishDelivery(true);
    }

    private static void verifyPublishDelivery(boolean overlap) {
        List<String> calls = new ArrayList<>();
        var committed = new ArrayList<>(List.of(announcementFields(false)));
        var publishedFields = announcementFields(true);
        var repository = repository(request -> {
            assertEquals("database", request.database());
            assertNull(request.transactionId());
            if (request.sql().startsWith("SELECT ")) {
                calls.add("find");
                return ExecuteStatementResponse.builder().records(committed).build();
            }
            assertTrue(request.sql().startsWith("UPDATE announcements.announcement SET title = "));
            assertEquals(true, request.parameters().stream().filter(p -> p.name().equals("published"))
                    .findFirst().orElseThrow().value().booleanValue());
            calls.add("publish");
            committed.set(0, publishedFields);
            return ExecuteStatementResponse.builder().numberOfRecordsUpdated(1L).build();
        });
        var request = Map.<String, Object>of("httpMethod", "POST", "path", "/api/announcements/1/publish");
        var clock = Clock.fixed(Instant.parse("2026-11-30T12:34:56Z"), ZoneOffset.UTC);
        List<Announcement> delivered = new ArrayList<>();
        var successful = new AnnouncementsHandler(repository, announcement -> {
            calls.add("delivered");
            delivered.add(announcement);
        }, clock, Map.of());
        var failing = new AnnouncementsHandler(repository, announcement -> {
            assertEquals(List.of(publishedFields), committed);
            assertEquals(true, announcement.published());
            calls.add("failed event");
            if (overlap) assertEquals(200, successful.handleRequest(request).get("statusCode"));
            throw new IllegalStateException("event unavailable");
        }, clock, Map.of());

        assertEquals(500, failing.handleRequest(request).get("statusCode"));
        assertEquals(List.of(publishedFields), committed);
        if (!overlap) assertEquals(200, successful.handleRequest(request).get("statusCode"));
        assertEquals(List.of(new Announcement(1, "Release", "Available now", true, clock.instant())), delivered);
        assertEquals(List.of("find", "publish", "failed event", "find", "delivered"), calls);
    }

    private static List<Field> announcementFields(boolean published) {
        return List.of(Field.builder().longValue(1L).build(), Field.builder().stringValue("Release").build(),
                Field.builder().stringValue("Available now").build(), Field.builder().booleanValue(published).build(),
                Field.builder().stringValue("2026-11-30 12:34:56").build());
    }

    private static DataApiAnnouncementRepository repository(Function<ExecuteStatementRequest, ExecuteStatementResponse> execute) {
        var client = (RdsDataClient) Proxy.newProxyInstance(RdsDataClient.class.getClassLoader(),
                new Class<?>[]{RdsDataClient.class}, (proxy, method, args) -> {
                    assertEquals("executeStatement", method.getName());
                    return execute.apply((ExecuteStatementRequest) args[0]);
                });
        return new DataApiAnnouncementRepository(client, "cluster", "secret", "database", "announcements");
    }
}

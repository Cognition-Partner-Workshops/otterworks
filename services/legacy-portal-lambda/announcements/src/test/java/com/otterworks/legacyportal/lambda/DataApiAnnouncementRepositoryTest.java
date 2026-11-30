package com.otterworks.legacyportal.lambda;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
    void deletesCommittedCreateAfterFailedDeliveryAndCommitsRetry() {
        verifyCompensation(false);
    }

    @Test
    void restoresOriginalPublishedStateAfterFailedDeliveryAndCommitsRetry() {
        verifyCompensation(true);
    }

    private static void verifyCompensation(boolean publish) {
        List<String> calls = new ArrayList<>();
        List<List<Field>> committed = new ArrayList<>();
        var fields = List.of(Field.builder().longValue(1L).build(),
                Field.builder().stringValue("Release").build(), Field.builder().stringValue("Available now").build(),
                Field.builder().booleanValue(false).build(), Field.builder().stringValue("2026-11-30 12:34:56").build());
        var publishedFields = new ArrayList<>(fields);
        publishedFields.set(3, Field.builder().booleanValue(true).build());
        if (publish) committed.add(fields);
        var repository = repository(request -> {
            assertEquals("database", request.database());
            assertNull(request.transactionId());
            String sql = request.sql();
            if (publish && sql.startsWith("SELECT ")) {
                calls.add("find");
                return ExecuteStatementResponse.builder().records(committed).build();
            }
            if (!publish && sql.startsWith("INSERT INTO announcements.announcement ")) {
                calls.add("insert");
                committed.add(fields);
                return ExecuteStatementResponse.builder().records(List.of(fields)).build();
            }
            if (publish && sql.startsWith("UPDATE announcements.announcement SET title = ")) {
                calls.add("publish");
                committed.set(0, publishedFields);
            } else if (publish && sql.equals("UPDATE announcements.announcement SET published = :published WHERE id = :id")) {
                calls.add("restore");
                assertEquals(false, request.parameters().get(0).value().booleanValue());
                assertEquals(1L, request.parameters().get(1).value().longValue());
                committed.set(0, fields);
            } else if (!publish && sql.equals("DELETE FROM announcements.announcement WHERE id = :id")) {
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
            assertEquals(publish, announcement.published());
            assertEquals(List.of(publish ? publishedFields : fields), committed);
            boolean firstAttempt = !calls.contains("event");
            calls.add("event");
            if (firstAttempt) throw new IllegalStateException("event unavailable");
        }, Clock.fixed(Instant.parse("2026-11-30T12:34:56Z"), ZoneOffset.UTC), Map.of());
        var request = Map.<String, Object>of("httpMethod", "POST", "path",
                "/api/announcements" + (publish ? "/1/publish" : ""),
                "headers", Map.of("Content-Type", "application/json"),
                "body", "{\"title\":\"Release\",\"body\":\"Available now\"}");
        assertEquals(500, handler.handleRequest(request).get("statusCode"));
        assertEquals(publish ? List.of(fields) : List.of(), committed);
        assertEquals(publish ? 200 : 201, handler.handleRequest(request).get("statusCode"));
        assertEquals(List.of(publish ? publishedFields : fields), committed);
        assertEquals(publish ? List.of("find", "publish", "event", "restore", "find", "publish", "event")
                : List.of("insert", "event", "delete", "insert", "event"), calls);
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

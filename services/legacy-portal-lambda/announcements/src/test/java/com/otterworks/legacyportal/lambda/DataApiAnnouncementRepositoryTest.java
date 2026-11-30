package com.otterworks.legacyportal.lambda;

import static org.junit.jupiter.api.Assertions.assertEquals;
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
import software.amazon.awssdk.services.rdsdata.model.BeginTransactionRequest;
import software.amazon.awssdk.services.rdsdata.model.BeginTransactionResponse;
import software.amazon.awssdk.services.rdsdata.model.CommitTransactionRequest;
import software.amazon.awssdk.services.rdsdata.model.CommitTransactionResponse;
import software.amazon.awssdk.services.rdsdata.model.ExecuteStatementRequest;
import software.amazon.awssdk.services.rdsdata.model.ExecuteStatementResponse;
import software.amazon.awssdk.services.rdsdata.model.Field;
import software.amazon.awssdk.services.rdsdata.model.RollbackTransactionRequest;
import software.amazon.awssdk.services.rdsdata.model.RollbackTransactionResponse;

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
    void rollsBackFailedEventAndCommitsSuccessfulRetry() {
        List<String> calls = new ArrayList<>();
        List<List<Field>> pending = new ArrayList<>();
        List<List<Field>> committed = new ArrayList<>();
        var fields = List.of(Field.builder().longValue(1L).build(),
                Field.builder().stringValue("Release").build(), Field.builder().stringValue("Available now").build(),
                Field.builder().booleanValue(false).build(), Field.builder().stringValue("2026-11-30 12:34:56").build());
        var client = (RdsDataClient) Proxy.newProxyInstance(RdsDataClient.class.getClassLoader(),
                new Class<?>[]{RdsDataClient.class}, (proxy, method, args) -> {
                    String name = method.getName();
                    calls.add(name);
                    return switch (name) {
                        case "beginTransaction" -> {
                            assertEquals("database", ((BeginTransactionRequest) args[0]).database());
                            yield BeginTransactionResponse.builder().transactionId("transaction").build();
                        }
                        case "executeStatement" -> {
                            var request = (ExecuteStatementRequest) args[0];
                            assertEquals("transaction", request.transactionId());
                            assertTrue(request.sql().startsWith("INSERT INTO announcements.announcement"));
                            pending.add(fields);
                            yield ExecuteStatementResponse.builder().records(List.of(fields)).build();
                        }
                        case "rollbackTransaction" -> {
                            assertEquals("transaction", ((RollbackTransactionRequest) args[0]).transactionId());
                            pending.clear();
                            yield RollbackTransactionResponse.builder().build();
                        }
                        case "commitTransaction" -> {
                            assertEquals("transaction", ((CommitTransactionRequest) args[0]).transactionId());
                            committed.addAll(pending);
                            pending.clear();
                            yield CommitTransactionResponse.builder().build();
                        }
                        default -> throw new AssertionError(name);
                    };
                });
        var repository = new DataApiAnnouncementRepository(client, "cluster", "secret", "database", "announcements");
        var handler = new AnnouncementsHandler(repository, announcement -> {
            assertEquals(1L, announcement.id());
            assertEquals(1, pending.size());
            assertTrue(committed.isEmpty());
            calls.add("event");
            if (!calls.contains("rollbackTransaction")) throw new IllegalStateException("event unavailable");
        }, Clock.fixed(Instant.parse("2026-11-30T12:34:56Z"), ZoneOffset.UTC), Map.of());
        var request = Map.<String, Object>of("httpMethod", "POST", "path", "/api/announcements",
                "headers", Map.of("Content-Type", "application/json"),
                "body", "{\"title\":\"Release\",\"body\":\"Available now\"}");
        assertEquals(500, handler.handleRequest(request).get("statusCode"));
        assertTrue(pending.isEmpty());
        assertTrue(committed.isEmpty());
        assertEquals(201, handler.handleRequest(request).get("statusCode"));
        assertEquals(List.of(fields), committed);
        assertEquals(List.of("beginTransaction", "executeStatement", "event", "rollbackTransaction",
                "beginTransaction", "executeStatement", "event", "commitTransaction"), calls);
    }

    private static DataApiAnnouncementRepository repository(Function<ExecuteStatementRequest, ExecuteStatementResponse> execute) {
        var client = (RdsDataClient) Proxy.newProxyInstance(RdsDataClient.class.getClassLoader(),
                new Class<?>[]{RdsDataClient.class}, (proxy, method, args) -> execute.apply((ExecuteStatementRequest) args[0]));
        return new DataApiAnnouncementRepository(client, "cluster", "secret", "database", "announcements");
    }
}

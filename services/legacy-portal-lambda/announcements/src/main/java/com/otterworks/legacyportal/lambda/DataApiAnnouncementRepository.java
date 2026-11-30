package com.otterworks.legacyportal.lambda;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.function.Consumer;
import software.amazon.awssdk.services.rdsdata.RdsDataClient;
import software.amazon.awssdk.services.rdsdata.model.ExecuteStatementRequest;
import software.amazon.awssdk.services.rdsdata.model.ExecuteStatementResponse;
import software.amazon.awssdk.services.rdsdata.model.Field;
import software.amazon.awssdk.services.rdsdata.model.RdsDataException;
import software.amazon.awssdk.services.rdsdata.model.SqlParameter;

final class DataApiAnnouncementRepository implements AnnouncementRepository {
    private static final System.Logger LOG = System.getLogger(DataApiAnnouncementRepository.class.getName());
    private static final int PAGE_SIZE = 500;
    private final RdsDataClient client;
    private final String cluster;
    private final String secret;
    private final String database;
    private final String table;

    DataApiAnnouncementRepository(RdsDataClient client, String cluster, String secret, String database, String schema) {
        if (!schema.matches("[a-z_][a-z_0-9]*")) {
            throw new IllegalArgumentException("Invalid database schema name");
        }
        this.client = client;
        this.cluster = cluster;
        this.secret = secret;
        this.database = database;
        this.table = schema + ".announcement";
    }

    @Override
    public Optional<Announcement> find(long id) {
        return execute("SELECT id, title, body, published, created_at FROM " + table + " WHERE id = :id",
                List.of(number("id", id))).records().stream().findFirst().map(DataApiAnnouncementRepository::row);
    }

    @Override
    public List<Announcement> list(boolean publishedOnly) {
        List<Announcement> rows = new ArrayList<>();
        int pageSize = PAGE_SIZE;
        // The PostgreSQL reference findAll uses a heap scan; id ordering changes after a publish.
        String sql = "SELECT id, title, body, published, created_at FROM " + table + (publishedOnly
                ? " WHERE published = true ORDER BY created_at DESC, ctid LIMIT :limit OFFSET :offset"
                : " ORDER BY ctid LIMIT :limit OFFSET :offset");
        while (true) {
            ExecuteStatementResponse response;
            try {
                response = execute(sql, List.of(number("limit", pageSize), number("offset", rows.size())));
            } catch (RdsDataException error) {
                if (pageSize == 1 || !exceedsResponseLimit(error)) throw error;
                pageSize /= 2;
                continue;
            }
            response.records().stream().map(DataApiAnnouncementRepository::row).forEach(rows::add);
            if (response.records().size() < pageSize) return rows;
        }
    }

    private static boolean exceedsResponseLimit(RdsDataException error) {
        String message = String.valueOf(error.getMessage()).toLowerCase(Locale.ROOT);
        return message.contains("database response exceeded size limit")
                || message.contains("result of the sql statement is too large")
                || message.contains("packet for query is too large");
    }

    @Override
    public Announcement create(String title, String body, boolean published, Instant createdAt, Consumer<Announcement> events) {
        var announcement = row(execute("INSERT INTO " + table + " (title, body, published, created_at)"
                + " VALUES (:title, :body, :published, CAST(:created_at AS timestamp))"
                + " RETURNING id, title, body, published, created_at",
                List.of(string("title", title), string("body", body), bool("published", published),
                        string("created_at", LocalDateTime.ofInstant(createdAt, ZoneOffset.UTC).toString())))
                .records().get(0));
        return deliver(announcement, events, () -> execute("DELETE FROM " + table + " WHERE id = :id",
                List.of(number("id", announcement.id()))));
    }

    @Override
    public Announcement publish(Announcement a, Consumer<Announcement> events) {
        if (a.published()) return deliver(a, events, () -> {});
        update("UPDATE " + table
                    + " SET title = :title, body = :body, published = :published, created_at = CAST(:created_at AS timestamp)"
                    + " WHERE id = :id",
                List.of(number("id", a.id()), string("title", a.title()), string("body", a.body()),
                        bool("published", true),
                        string("created_at", LocalDateTime.ofInstant(Instant.parse(a.createdAt()), ZoneOffset.UTC).toString())));
        var updated = new Announcement(a.id(), a.title(), a.body(), true, a.createdAt());
        return deliver(updated, events, () -> update("UPDATE " + table + " SET published = :published WHERE id = :id",
                List.of(bool("published", a.published()), number("id", a.id()))));
    }

    private void update(String sql, List<SqlParameter> parameters) {
        if (execute(sql, parameters).numberOfRecordsUpdated() != 1) {
            throw new IllegalStateException("Announcement was not updated");
        }
    }

    private Announcement deliver(Announcement announcement, Consumer<Announcement> events, Runnable compensate) {
        try {
            events.accept(announcement);
            return announcement;
        } catch (RuntimeException error) {
            try {
                compensate.run();
            } catch (RuntimeException compensationError) {
                LOG.log(System.Logger.Level.ERROR, "Announcement compensation failed for id {0}: {1}",
                        announcement.id(), compensationError.getClass().getSimpleName());
            }
            throw error;
        }
    }

    private ExecuteStatementResponse execute(String sql, List<SqlParameter> parameters) {
        return client.executeStatement(ExecuteStatementRequest.builder().resourceArn(cluster).secretArn(secret)
                .database(database).sql(sql).parameters(parameters).build());
    }

    private static Announcement row(List<Field> values) {
        return new Announcement(values.get(0).longValue(), values.get(1).stringValue(), values.get(2).stringValue(),
                values.get(3).booleanValue(), LocalDateTime.parse(values.get(4).stringValue().replace(' ', 'T'))
                        .toInstant(ZoneOffset.UTC));
    }

    private static SqlParameter string(String name, String value) {
        return SqlParameter.builder().name(name).value(Field.builder().stringValue(value).build()).build();
    }

    private static SqlParameter number(String name, long value) {
        return SqlParameter.builder().name(name).value(Field.builder().longValue(value).build()).build();
    }

    private static SqlParameter bool(String name, boolean value) {
        return SqlParameter.builder().name(name).value(Field.builder().booleanValue(value).build()).build();
    }
}

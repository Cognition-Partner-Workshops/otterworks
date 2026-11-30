package com.otterworks.legacyportal.reporting;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;

final class ExportDao {
    private final JdbcTemplate jdbc;

    ExportDao(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    List<StoredExport> list(String report, int limit) {
        return jdbc.query("select id, report_code, date_from, date_until, generated_at, row_count "
                        + "from portal_reporting.daily_export where report_code = ? "
                        + "order by generated_at desc, id desc limit ?", this::summary, report, limit);
    }

    private StoredExport summary(ResultSet row, int number) throws SQLException {
        return new StoredExport(row.getLong("id"), row.getString("report_code"),
                new ReportRange(row.getObject("date_from", LocalDate.class),
                        row.getObject("date_until", LocalDate.class)),
                row.getObject("generated_at", LocalDateTime.class), row.getInt("row_count"));
    }

    String content(String report, long id) {
        return jdbc.query("select content from portal_reporting.daily_export where report_code = ? and id = ?",
                (row, number) -> row.getString(1), report, id)
                .stream().findFirst().orElseThrow(NoSuchReportException::new);
    }

    boolean exists(String report, ReportRange range) {
        Integer count = jdbc.queryForObject("select count(*) from portal_reporting.daily_export "
                        + "where report_code = ? and date_from = ? and date_until = ?",
                Integer.class, report, range.from(), range.until());
        return count != null && count > 0;
    }

    void record(String report, ReportRange range, LocalDateTime time, int rows, String content) {
        jdbc.update("insert into portal_reporting.daily_export "
                        + "(report_code, date_from, date_until, generated_at, row_count, content) "
                        + "values (?, ?, ?, ?, ?, ?)",
                report, range.from(), range.until(), time, rows, content);
    }

    int purgeBefore(LocalDateTime cutoff) {
        return jdbc.update("delete from portal_reporting.daily_export where generated_at < ?", cutoff);
    }
}

package com.otterworks.legacyportal.reporting;

import java.sql.Types;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;

final class ReportQuery {
    static final int EXPORT_LIMIT = 5000;
    private final NamedParameterJdbcTemplate jdbc;

    ReportQuery(NamedParameterJdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    List<Map<String, Object>> execute(ReportDefinition report, ReportRange range, Map<String, String> filters,
                                      int limit) {
        if (limit < 1 || limit > EXPORT_LIMIT + 1) {
            throw new IllegalArgumentException("Row limit is outside the supported range");
        }
        if (!report.filters().containsAll(filters.keySet())) {
            throw new IllegalArgumentException("Unsupported report filter");
        }
        MapSqlParameterSource params = new MapSqlParameterSource()
                .addValue("fromDate", range.from(), Types.DATE)
                .addValue("untilDate", range.until(), Types.DATE)
                .addValue("rowLimit", limit, Types.INTEGER);
        for (String key : report.filters()) {
            String value = filters.getOrDefault(key, "").strip();
            if (value.length() > 48 || (!value.isEmpty() && !value.matches("[A-Za-z0-9_. -]+"))) {
                throw new IllegalArgumentException("Invalid " + key + " filter");
            }
            params.addValue(key, value, Types.VARCHAR);
        }
        return jdbc.query(report.sql(), params, (row, number) -> {
            Map<String, Object> result = new LinkedHashMap<>();
            for (ReportColumn column : report.columns()) {
                result.put(column.key(), column.read(row));
            }
            return Collections.unmodifiableMap(result);
        });
    }
}

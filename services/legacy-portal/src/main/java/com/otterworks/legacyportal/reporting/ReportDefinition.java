package com.otterworks.legacyportal.reporting;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

final class ReportDefinition {
    private final String code;
    private final String title;
    private final String description;
    private final List<ReportColumn> columns;
    private final List<String> filters;
    private final boolean nightly;
    private final String sql;

    ReportDefinition(String code, String title, String description, List<ReportColumn> columns,
                     List<String> filters, boolean nightly, String sql) {
        if (!code.matches("[a-z0-9-]+") || columns.isEmpty() || sql.isBlank()) {
            throw new IllegalArgumentException("Invalid report definition: " + code);
        }
        Set<String> keys = new HashSet<>();
        for (ReportColumn column : columns) {
            if (!keys.add(column.key())) {
                throw new IllegalArgumentException("Duplicate report column: " + column.key());
            }
        }
        this.code = code;
        this.title = title;
        this.description = description;
        this.columns = List.copyOf(columns);
        this.filters = List.copyOf(filters);
        this.nightly = nightly;
        this.sql = sql;
    }

    String code() { return code; }
    String title() { return title; }
    String description() { return description; }
    List<ReportColumn> columns() { return columns; }
    List<String> filters() { return filters; }
    boolean nightly() { return nightly; }
    String sql() { return sql; }
}

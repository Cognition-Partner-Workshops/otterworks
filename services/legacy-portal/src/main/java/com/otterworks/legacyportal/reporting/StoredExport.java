package com.otterworks.legacyportal.reporting;

import java.time.LocalDateTime;

final class StoredExport {
    private final long id;
    private final String report;
    private final ReportRange range;
    private final LocalDateTime generatedAt;
    private final int rowCount;

    StoredExport(long id, String report, ReportRange range, LocalDateTime generatedAt, int rowCount) {
        this.id = id;
        this.report = report;
        this.range = range;
        this.generatedAt = generatedAt;
        this.rowCount = rowCount;
    }

    long id() { return id; }
    String report() { return report; }
    ReportRange range() { return range; }
    LocalDateTime generatedAt() { return generatedAt; }
    int rowCount() { return rowCount; }
}

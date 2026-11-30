package com.otterworks.legacyportal.reporting;

import java.time.Clock;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import org.springframework.dao.DuplicateKeyException;

final class ReportExportService {
    private final ReportQuery query;
    private final ReportCsv csv;
    private final ExportDao exports;
    private final Clock clock;

    ReportExportService(ReportQuery query, ReportCsv csv, ExportDao exports, Clock clock) {
        this.query = query;
        this.csv = csv;
        this.exports = exports;
        this.clock = clock;
    }

    String download(ReportDefinition report, ReportRange range, Map<String, String> filters) {
        return csv.encode(report, completeRows(report, range, filters));
    }

    boolean saveDaily(ReportDefinition report, ReportRange range) {
        if (exports.exists(report.code(), range)) {
            return false;
        }
        List<Map<String, Object>> rows = completeRows(report, range, Map.of());
        try {
            exports.record(report.code(), range, LocalDateTime.now(clock), rows.size(), csv.encode(report, rows));
            return true;
        } catch (DuplicateKeyException alreadySaved) {
            return false;
        }
    }

    private List<Map<String, Object>> completeRows(ReportDefinition report, ReportRange range,
                                                   Map<String, String> filters) {
        List<Map<String, Object>> rows = query.execute(report, range, filters, ReportQuery.EXPORT_LIMIT + 1);
        if (rows.size() > ReportQuery.EXPORT_LIMIT) {
            throw new IllegalArgumentException("Narrow the dates or apply a filter before exporting");
        }
        return rows;
    }
}

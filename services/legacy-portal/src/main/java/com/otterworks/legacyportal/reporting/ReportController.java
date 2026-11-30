package com.otterworks.legacyportal.reporting;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/desk-reports")
@ConditionalOnProperty(prefix = "portal.desk-reporting", name = "enabled", havingValue = "true")
class ReportController {
    private static final MediaType CSV = new MediaType("text", "csv", StandardCharsets.UTF_8);
    private final ReportCatalog catalog;
    private final ReportQuery query;
    private final ExportDao dao;
    private final ReportExportService exports;

    ReportController(ReportCatalog catalog, ReportQuery query, ExportDao dao, ReportExportService exports) {
        this.catalog = catalog;
        this.query = query;
        this.dao = dao;
        this.exports = exports;
    }

    @GetMapping
    List<Map<String, Object>> catalog() {
        return catalog.all().stream().map(this::metadata).collect(Collectors.toList());
    }

    @GetMapping("/{report}/rows")
    Map<String, Object> rows(
            @PathVariable String report,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate until,
            @RequestParam(defaultValue = "100") int limit, @RequestParam Map<String, String> params) {
        ReportDefinition definition = catalog.get(report);
        if (limit < 1 || limit > 250) {
            throw new IllegalArgumentException("Preview must contain at most 250 rows");
        }
        List<Map<String, Object>> rows = query.execute(definition, new ReportRange(from, until),
                filters(params), limit + 1);
        boolean truncated = rows.size() > limit;
        return Map.of("report", metadata(definition), "more", truncated,
                "rows", truncated ? rows.subList(0, limit) : rows);
    }

    @GetMapping("/{report}/download.csv")
    ResponseEntity<String> download(
            @PathVariable String report,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate until,
            @RequestParam Map<String, String> params) {
        String csv = exports.download(catalog.get(report), new ReportRange(from, until), filters(params));
        return csv(report + "-" + from + ".csv", csv);
    }

    @GetMapping("/{report}/exports")
    List<Map<String, Object>> saved(@PathVariable String report) {
        catalog.get(report);
        return dao.list(report, 60).stream().map(row -> Map.<String, Object>of(
                "id", row.id(), "from", row.range().from(), "until", row.range().until(),
                "generatedAt", row.generatedAt(), "rowCount", row.rowCount())).collect(Collectors.toList());
    }

    @GetMapping("/{report}/exports/{id}.csv")
    ResponseEntity<String> savedDownload(@PathVariable String report, @PathVariable long id) {
        catalog.get(report);
        return csv(report + "-" + id + ".csv", dao.content(report, id));
    }

    @ExceptionHandler(IllegalArgumentException.class)
    ResponseEntity<Map<String, String>> invalid(IllegalArgumentException error) {
        return ResponseEntity.badRequest().body(Map.of("error", error.getMessage()));
    }

    private Map<String, Object> metadata(ReportDefinition report) {
        return Map.of("code", report.code(), "title", report.title(), "description", report.description(),
                "filters", report.filters(), "nightly", report.nightly(),
                "columns", report.columns().stream().map(c -> Map.of(
                        "key", c.key(), "label", c.label(), "type", c.type().name())).collect(Collectors.toList()));
    }

    private Map<String, String> filters(Map<String, String> params) {
        Map<String, String> filters = new LinkedHashMap<>(params);
        filters.keySet().removeAll(List.of("from", "until", "limit"));
        return filters;
    }

    private ResponseEntity<String> csv(String filename, String content) {
        return ResponseEntity.ok().contentType(CSV)
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment().filename(filename).build().toString())
                .header(HttpHeaders.CACHE_CONTROL, "no-store").body(content);
    }
}

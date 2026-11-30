package com.otterworks.legacyportal.reporting;

import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import org.springframework.core.io.Resource;
import org.springframework.core.io.support.ResourcePatternResolver;
import org.springframework.util.StreamUtils;

final class ReportCatalog {
    private final Map<String, ReportDefinition> definitions;

    ReportCatalog(ResourcePatternResolver resources) throws IOException {
        Map<String, ReportDefinition> found = new LinkedHashMap<>();
        Resource[] descriptors = resources.getResources("classpath*:desk-reporting/reports/*/report.properties");
        Arrays.sort(descriptors, (a, b) -> a.getDescription().compareTo(b.getDescription()));
        for (Resource descriptor : descriptors) {
            ReportDefinition report = load(descriptor);
            if (found.putIfAbsent(report.code(), report) != null) {
                throw new IllegalStateException("Duplicate report: " + report.code());
            }
        }
        if (found.isEmpty()) {
            throw new IllegalStateException("No desk report definitions found");
        }
        definitions = Collections.unmodifiableMap(found);
    }

    private ReportDefinition load(Resource descriptor) throws IOException {
        Properties properties = new Properties();
        try (InputStreamReader reader = new InputStreamReader(descriptor.getInputStream(), StandardCharsets.UTF_8)) {
            properties.load(reader);
        }
        List<ReportColumn> columns = new ArrayList<>();
        for (String name : required(properties, "columns").split(",")) {
            String key = name.strip();
            String label = required(properties, "column." + key + ".label");
            String type = required(properties, "column." + key + ".type");
            columns.add(new ReportColumn(key, label, ReportColumn.Type.valueOf(type)));
        }
        String filterNames = properties.getProperty("filters", "").strip();
        List<String> filters = filterNames.isEmpty() ? List.of() : Arrays.asList(filterNames.split(","));
        String query;
        try (var input = descriptor.createRelative("query.sql").getInputStream()) {
            query = StreamUtils.copyToString(input, StandardCharsets.UTF_8);
        }
        return new ReportDefinition(
                required(properties, "code"), required(properties, "title"), required(properties, "description"),
                columns, filters, Boolean.parseBoolean(properties.getProperty("nightly", "false")), query);
    }

    private static String required(Properties properties, String name) {
        String value = properties.getProperty(name, "").strip();
        if (value.isEmpty()) {
            throw new IllegalArgumentException("Missing report property: " + name);
        }
        return value;
    }

    Collection<ReportDefinition> all() {
        return definitions.values();
    }

    ReportDefinition get(String code) {
        ReportDefinition report = definitions.get(code);
        if (report == null) {
            throw new NoSuchReportException();
        }
        return report;
    }
}

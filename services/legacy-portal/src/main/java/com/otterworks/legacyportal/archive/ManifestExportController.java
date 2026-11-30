package com.otterworks.legacyportal.archive;

import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ManifestExportController {
    private final JdbcTemplate jdbc;

    public ManifestExportController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/archive/export-manifest")
    public List<Map<String, Object>> manifest() {
        return jdbc.queryForList("select id, object_key from portal_operations.export_manifest order by id limit 100");
    }
}

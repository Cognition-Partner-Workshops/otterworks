package com.otterworks.legacyportal.archive;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class ExportManifestStore {
    private final JdbcTemplate jdbc;

    public ExportManifestStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public int register(long id, String objectKey) {
        return jdbc.update("insert into portal_operations.export_manifest (id, object_key) values (?, ?)", id, objectKey);
    }
}

package com.otterworks.legacyportal.reporting;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;

final class ReportColumn {
    enum Type {
        TEXT, COUNT, MONEY, RATIO, DATE
    }

    private final String key;
    private final String label;
    private final Type type;

    ReportColumn(String key, String label, Type type) {
        if (!key.matches("[a-z][a-z0-9_]*") || label.isBlank()) {
            throw new IllegalArgumentException("Invalid report column: " + key);
        }
        this.key = key;
        this.label = label;
        this.type = type;
    }

    String key() {
        return key;
    }

    String label() {
        return label;
    }

    Type type() {
        return type;
    }

    Object read(ResultSet row) throws SQLException {
        switch (type) {
            case TEXT:
                return row.getString(key);
            case DATE:
                return row.getObject(key, LocalDate.class);
            case COUNT:
            case MONEY:
                return row.getObject(key, Long.class);
            case RATIO:
                return row.getObject(key, BigDecimal.class);
            default:
                throw new IllegalStateException("No reader for " + type);
        }
    }
}

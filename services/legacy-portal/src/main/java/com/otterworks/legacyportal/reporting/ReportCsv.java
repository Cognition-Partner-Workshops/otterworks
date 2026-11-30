package com.otterworks.legacyportal.reporting;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

final class ReportCsv {
    String encode(ReportDefinition report, List<Map<String, Object>> rows) {
        StringBuilder output = new StringBuilder();
        appendRow(output, report.columns().stream().map(ReportColumn::label).toArray(String[]::new));
        for (Map<String, Object> row : rows) {
            String[] cells = new String[report.columns().size()];
            for (int i = 0; i < cells.length; i++) {
                ReportColumn column = report.columns().get(i);
                cells[i] = format(column.type(), row.get(column.key()));
            }
            appendRow(output, cells);
        }
        return output.toString();
    }

    private String format(ReportColumn.Type type, Object value) {
        if (value == null) {
            return "";
        }
        if (type == ReportColumn.Type.MONEY) {
            return BigDecimal.valueOf((Long) value, 2).toPlainString();
        }
        String text = value.toString();
        if (type == ReportColumn.Type.TEXT && !text.isEmpty()) {
            String trimmed = text.stripLeading();
            if (!trimmed.isEmpty() && "=+-@".indexOf(trimmed.charAt(0)) >= 0) {
                return "'" + text;
            }
        }
        return text;
    }

    private void appendRow(StringBuilder output, String[] values) {
        for (int i = 0; i < values.length; i++) {
            if (i > 0) {
                output.append(',');
            }
            String value = values[i];
            if (value.indexOf(',') >= 0 || value.indexOf('"') >= 0 || value.indexOf('\r') >= 0
                    || value.indexOf('\n') >= 0) {
                output.append('"').append(value.replace("\"", "\"\"")).append('"');
            } else {
                output.append(value);
            }
        }
        output.append("\r\n");
    }
}

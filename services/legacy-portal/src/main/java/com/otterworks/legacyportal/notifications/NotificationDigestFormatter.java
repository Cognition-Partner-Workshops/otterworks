package com.otterworks.legacyportal.notifications;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.List;

final class NotificationDigestFormatter {
    byte[] format(LocalDate day, List<Line> notices) {
        StringBuilder text = new StringBuilder("Notification digest for ").append(day).append("\r\n\r\n");
        for (Line notice : notices) {
            text.append('[').append(notice.status).append("] #")
                    .append(notice.id).append("  ").append(oneLine(notice.subject)).append("\r\n");
        }
        text.append("\r\n").append(notices.size()).append(notices.size() == 1 ? " entry" : " entries").append("\r\n");
        return text.toString().getBytes(StandardCharsets.UTF_8);
    }

    private String oneLine(String value) {
        String normalized = value.replaceAll("[\\r\\n\\t]+", " ").strip();
        int length = normalized.codePointCount(0, normalized.length());
        return length > 100 ? normalized.substring(0, normalized.offsetByCodePoints(0, 97)) + "…" : normalized;
    }

    static final class Line {
        final long id;
        final String status;
        final String subject;

        Line(long id, String status, String subject) {
            this.id = id;
            this.status = status;
            this.subject = subject;
        }
    }
}

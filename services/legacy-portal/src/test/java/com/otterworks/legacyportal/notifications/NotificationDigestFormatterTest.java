package com.otterworks.legacyportal.notifications;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class NotificationDigestFormatterTest {
    private static final LocalDate DAY = LocalDate.of(2026, 10, 15);

    @Test
    void returnsReadableSingleLineEntries() {
        List<NotificationDigestFormatter.Line> lines = List.of(
                new NotificationDigestFormatter.Line(45L, "pending", "Delivery shifted\r\nto Tuesday"),
                new NotificationDigestFormatter.Line(46L, "sent", "  Truck loaded\t— Bay 12 "));
        String result = new String(new NotificationDigestFormatter().format(DAY, lines), StandardCharsets.UTF_8);
        assertThat(result).isEqualTo("Notification digest for 2026-10-15\r\n\r\n"
                + "[pending] #45  Delivery shifted to Tuesday\r\n"
                + "[sent] #46  Truck loaded — Bay 12\r\n\r\n2 entries\r\n");
    }

    @Test
    void truncatesOnCodePointBoundaries() {
        String subject = "📦".repeat(110);
        String result = new String(new NotificationDigestFormatter().format(
                DAY, List.of(new NotificationDigestFormatter.Line(45L, "sent", subject))), StandardCharsets.UTF_8);
        assertThat(result).contains("📦".repeat(97) + "…\r\n").endsWith("1 entry\r\n");
    }
}

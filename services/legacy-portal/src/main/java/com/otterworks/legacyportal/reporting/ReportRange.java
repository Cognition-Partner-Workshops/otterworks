package com.otterworks.legacyportal.reporting;

import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.Objects;

final class ReportRange {
    private final LocalDate from;
    private final LocalDate until;

    ReportRange(LocalDate from, LocalDate until) {
        this.from = Objects.requireNonNull(from);
        this.until = Objects.requireNonNull(until);
        long days = ChronoUnit.DAYS.between(from, until);
        if (days < 1 || days > 92) {
            throw new IllegalArgumentException("Choose between 1 and 92 calendar days");
        }
    }

    LocalDate from() {
        return from;
    }

    LocalDate until() {
        return until;
    }

    boolean includes(LocalDate date) {
        return !date.isBefore(from) && date.isBefore(until);
    }
}

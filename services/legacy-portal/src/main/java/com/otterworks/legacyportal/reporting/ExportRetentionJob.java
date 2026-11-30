package com.otterworks.legacyportal.reporting;

import java.time.Clock;
import java.time.LocalDateTime;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;

final class ExportRetentionJob {
    private static final Logger LOG = LoggerFactory.getLogger(ExportRetentionJob.class);
    private final ExportDao exports;
    private final ReportSettings settings;
    private final Clock clock;

    ExportRetentionJob(ExportDao exports, ReportSettings settings, Clock clock) {
        this.exports = exports;
        this.settings = settings;
        this.clock = clock;
    }

    @Scheduled(cron = "${portal.desk-reporting.cleanup-cron}", zone = "UTC")
    void run() {
        LocalDateTime cutoff = LocalDateTime.now(clock).minus(settings.retention());
        int removed = exports.purgeBefore(cutoff);
        LOG.info("Removed {} desk exports generated before {}", removed, cutoff);
    }
}

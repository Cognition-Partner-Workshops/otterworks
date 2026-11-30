package com.otterworks.legacyportal.reporting;

import java.time.Clock;
import java.time.LocalDate;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;

final class NightlyReportJob {
    private static final Logger LOG = LoggerFactory.getLogger(NightlyReportJob.class);
    private final ReportCatalog catalog;
    private final ReportExportService exports;
    private final Clock clock;

    NightlyReportJob(ReportCatalog catalog, ReportExportService exports, Clock clock) {
        this.catalog = catalog;
        this.exports = exports;
        this.clock = clock;
    }

    @Scheduled(cron = "${portal.desk-reporting.nightly-cron}", zone = "UTC")
    void run() {
        LocalDate today = LocalDate.now(clock);
        ReportRange range = new ReportRange(today.minusDays(1), today);
        for (ReportDefinition report : catalog.all()) {
            if (!report.nightly()) {
                continue;
            }
            try {
                if (exports.saveDaily(report, range)) {
                    LOG.info("Desk report {} saved for {}", report.code(), range.from());
                }
            } catch (RuntimeException failure) {
                LOG.warn("Desk report {} failed for {}", report.code(), range.from(), failure);
            }
        }
    }
}

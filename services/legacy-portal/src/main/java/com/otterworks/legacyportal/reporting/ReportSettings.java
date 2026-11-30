package com.otterworks.legacyportal.reporting;

import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("portal.desk-reporting")
public class ReportSettings {
    private int retentionDays = 45;
    private String nightlyCron = "0 20 2 * * *";
    private String cleanupCron = "0 5 4 * * *";

    public int getRetentionDays() {
        return retentionDays;
    }

    public void setRetentionDays(int days) {
        if (days < 1 || days > 366) {
            throw new IllegalArgumentException("Export retention must be between 1 and 366 days");
        }
        this.retentionDays = days;
    }

    Duration retention() {
        return Duration.ofDays(retentionDays);
    }

    public String getNightlyCron() { return nightlyCron; }
    public void setNightlyCron(String cron) { nightlyCron = cron; }
    public String getCleanupCron() { return cleanupCron; }
    public void setCleanupCron(String cron) { cleanupCron = cron; }
}

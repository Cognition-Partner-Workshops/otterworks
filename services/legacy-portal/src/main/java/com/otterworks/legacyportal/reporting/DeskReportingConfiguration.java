package com.otterworks.legacyportal.reporting;

import java.io.IOException;
import java.time.Clock;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.support.ResourcePatternResolver;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;

@Configuration
@EnableScheduling
@EnableConfigurationProperties(ReportSettings.class)
@ConditionalOnProperty(prefix = "portal.desk-reporting", name = "enabled", havingValue = "true")
class DeskReportingConfiguration {
    @Bean
    ReportCatalog reportCatalog(ResourcePatternResolver resources) throws IOException {
        return new ReportCatalog(resources);
    }

    @Bean
    ReportQuery reportQuery(NamedParameterJdbcTemplate jdbc) {
        return new ReportQuery(jdbc);
    }

    @Bean
    ExportDao exportDao(JdbcTemplate jdbc) {
        return new ExportDao(jdbc);
    }

    @Bean
    ReportExportService reportExportService(ReportQuery query, ExportDao exports) {
        return new ReportExportService(query, new ReportCsv(), exports, Clock.systemUTC());
    }

    @Bean
    @ConditionalOnProperty(prefix = "portal.desk-reporting", name = "nightly-enabled", havingValue = "true")
    NightlyReportJob nightlyReportJob(ReportCatalog catalog, ReportExportService exports) {
        return new NightlyReportJob(catalog, exports, Clock.systemUTC());
    }

    @Bean
    @ConditionalOnProperty(prefix = "portal.desk-reporting", name = "cleanup-enabled", havingValue = "true")
    ExportRetentionJob exportRetentionJob(ExportDao dao, ReportSettings settings) {
        return new ExportRetentionJob(dao, settings, Clock.systemUTC());
    }
}

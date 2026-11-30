package com.otterworks.legacyportal.reporting;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

@SpringBootTest(properties = "portal.desk-reporting.enabled=true")
@AutoConfigureMockMvc
@Transactional
class ReportDeskIntegrationTest {
    private static final String API = "/api/desk-reports";
    private static final ReportRange RANGE = new ReportRange(LocalDate.of(2026, 8, 1), LocalDate.of(2026, 8, 4));

    @Autowired private JdbcTemplate jdbc;
    @Autowired private MockMvc mvc;
    @Autowired private ReportCatalog catalog;
    @Autowired private ReportQuery query;
    @Autowired private ReportExportService service;
    @Autowired private ExportDao exports;

    @BeforeEach
    void deliveriesAndReturns() {
        jdbc.update("insert into portal_reporting.delivery values "
                + "(101, 'acct-north', 'NORTH', date '2026-08-01', date '2026-08-01', 'Overland', null, 12, 6000), "
                + "(102, 'acct-north', 'NORTH', date '2026-08-02', date '2026-08-04', 'Overland', 'WEATHER', 5, 3000), "
                + "(103, 'acct-west', 'WEST', date '2026-08-02', null, 'Quick Freight', 'IN_REVIEW', 9, 2000), "
                + "(104, 'acct-west', 'WEST', date '2026-08-04', null, 'Quick Freight', null, 7, 1800)");
        jdbc.update("insert into portal_reporting.return_case values "
                + "(201, 101, date '2026-08-02', date '2026-08-03', 'DAMAGED', 'RESTOCKED', 2, 400), "
                + "(202, 103, date '2026-08-03', null, 'DAMAGED', 'REVIEW', 1, 180)");
    }

    @Test
    void everyReportRunsAndReturnsTypedColumns() {
        assertThat(catalog.all()).hasSize(9);
        for (ReportDefinition report : catalog.all()) {
            List<Map<String, Object>> rows = query.execute(report, RANGE, Map.of(), 100);
            assertThat(rows).as(report.code()).isNotEmpty();
            assertThat(rows.get(0)).containsOnlyKeys(report.columns().stream()
                    .map(ReportColumn::key).toArray(String[]::new));
        }
        Map<String, Object> depot = query.execute(
                catalog.get("depot-performance"), RANGE, Map.of("depot", "NORTH"), 100).get(0);
        assertThat(depot).containsEntry("shipments", 2L).containsEntry("on_time", 1L)
                .containsEntry("late", 1L).containsEntry("units", 17L);
        Map<String, Object> open = query.execute(catalog.get("open-shipments"), RANGE, Map.of(), 100).get(0);
        assertThat(open).containsEntry("shipment_id", 103L).containsEntry("promise_date", RANGE.from().plusDays(1));
        Map<String, Object> returns = query.execute(catalog.get("return-reasons"), RANGE, Map.of(), 100).get(0);
        assertThat(returns).containsEntry("cases", 2L).containsEntry("issued_credit", 580L);
    }

    @Test
    void previewsPartialResultsAndRejectsInvalidCriteria() throws Exception {
        mvc.perform(get(API + "/exception-detail/rows").param("from", "2026-08-01")
                        .param("until", "2026-08-04").param("limit", "1"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.more").value(true))
                .andExpect(jsonPath("$.rows.length()").value(1));
        mvc.perform(get(API + "/exception-detail/rows").param("from", "2026-08-01")
                        .param("until", "2026-08-01"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.error").isNotEmpty());
        mvc.perform(get(API + "/exception-detail/rows").param("from", "2026-08-01")
                        .param("until", "2026-08-04").param("reason", "DAMAGED"))
                .andExpect(status().isBadRequest());
        mvc.perform(get(API + "/not-listed/rows").param("from", "2026-08-01")
                        .param("until", "2026-08-04"))
                .andExpect(status().isNotFound());
    }

    @Test
    void downloadsLiveAndArchivedCsv() throws Exception {
        ReportDefinition report = catalog.get("return-reasons");
        assertThat(service.saveDaily(report, RANGE)).isTrue();
        assertThat(service.saveDaily(report, RANGE)).isFalse();
        StoredExport stored = exports.list(report.code(), 1).get(0);
        String expected = "Return reason,Cases,Returned units,Credit (USD),Open cases\r\nDAMAGED,2,3,5.80,1\r\n";
        mvc.perform(get(API + "/return-reasons/download.csv").param("from", "2026-08-01")
                        .param("until", "2026-08-04"))
                .andExpect(status().isOk())
                .andExpect(header().string(HttpHeaders.CONTENT_DISPOSITION,
                        "attachment; filename=\"return-reasons-2026-08-01.csv\""))
                .andExpect(content().string(expected));
        mvc.perform(get(API + "/return-reasons/exports/{id}.csv", stored.id()))
                .andExpect(status().isOk()).andExpect(content().string(expected));
        mvc.perform(get(API + "/daily-dispatch/exports/{id}.csv", stored.id()))
                .andExpect(status().isNotFound());
        mvc.perform(get("/desk-reporting")).andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith("text/html"));
    }

    @Test
    void nightlyJobsSaveThePreviousUtcDayOnceAndPurgeOnlyExpiredExports() {
        Clock dayAfter = Clock.fixed(Instant.parse("2026-08-03T02:20:00Z"), ZoneOffset.UTC);
        NightlyReportJob job = new NightlyReportJob(catalog, service, dayAfter);
        job.run();
        job.run();
        int nightlyReports = (int) catalog.all().stream().filter(ReportDefinition::nightly).count();
        assertThat(jdbc.queryForObject("select count(*) from portal_reporting.daily_export", Integer.class))
                .isEqualTo(nightlyReports);
        assertThat(exports.list("exception-detail", 10)).isEmpty();
        StoredExport saved = exports.list("depot-performance", 10).get(0);
        assertThat(saved.range().from()).isEqualTo(LocalDate.of(2026, 8, 2));
        assertThat(saved.range().until()).isEqualTo(LocalDate.of(2026, 8, 3));
        exports.record("exception-detail", RANGE, LocalDateTime.of(2026, 7, 20, 0, 0), 0, "archived");
        ReportSettings settings = new ReportSettings();
        settings.setRetentionDays(10);
        new ExportRetentionJob(exports, settings, dayAfter).run();
        assertThat(exports.list("exception-detail", 10)).isEmpty();
        assertThat(exports.list("depot-performance", 10)).extracting(StoredExport::id).containsExactly(saved.id());
    }
}

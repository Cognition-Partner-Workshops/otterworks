package com.otterworks.report.controller;

import com.otterworks.report.JwtTestTokens;
import com.otterworks.report.archive.ArchiveController;
import com.otterworks.report.archive.ArchiveDocument;
import com.otterworks.report.archive.ArchiveDocument.ArchiveVersion;
import com.otterworks.report.archive.ArchiveStore;
import com.otterworks.report.archive.ArchiveStoreRegistry;
import com.otterworks.report.config.SecurityConfig;
import com.otterworks.report.reconciliation.ReconciliationController;
import com.otterworks.report.reconciliation.ReconciliationReport;
import com.otterworks.report.reconciliation.ReconciliationReport.RunSummary;
import com.otterworks.report.reconciliation.ReconciliationRepository;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.junit4.SpringRunner;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

import java.util.Collections;
import java.util.Optional;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@RunWith(SpringRunner.class)
@WebMvcTest({ArchiveController.class, ReconciliationController.class})
@Import(SecurityConfig.class)
@TestPropertySource(properties = "otterworks.jwt.secret=" + JwtTestTokens.SECRET)
public class MigrationReadAuthorizationTest {

    private static final String ARCHIVE_NAME = "legacy-owner";
    private static final String[] ARCHIVE_PATHS = {
            "/api/archive/documents/doc-1",
            "/api/v1/archive/documents/doc-1",
            "/api/v1/reports/archive/documents/doc-1"
    };
    private static final String[] RECONCILIATION_PATHS = {
            "/api/reports/reconciliation", "/api/v1/reports/reconciliation"
    };

    @Autowired
    private MockMvc mvc;

    @MockBean
    private ArchiveStoreRegistry registry;

    @MockBean
    private ReconciliationRepository repository;

    @Test
    public void allArchiveAliasesRequireAnAdminEvenForMatchingLegacyOwnerName() throws Exception {
        ArchiveStore store = mock(ArchiveStore.class);
        when(registry.store()).thenReturn(store);
        when(store.findDocument("doc-1")).thenAnswer(call -> {
            ArchiveVersion version = new ArchiveVersion();
            version.ownerName = ARCHIVE_NAME;
            version.raw.ownerName = ARCHIVE_NAME;
            return Optional.of(new ArchiveDocument("doc-1", "db2", Collections.singletonList(version)));
        });
        for (String path : ARCHIVE_PATHS) {
            assertDenied(path);
            assertDenied(path + "?raw=true");
            assertDenied(path + "/hash");
        }
        verifyNoInteractions(registry);

        for (String path : ARCHIVE_PATHS) {
            getAsAdmin(path).andExpect(jsonPath("$.versions[0].owner_name").value(ARCHIVE_NAME))
                    .andExpect(jsonPath("$.versions[0].raw").doesNotExist());
            getAsAdmin(path + "?raw=true").andExpect(jsonPath("$.versions[0].raw.owner_name").value(ARCHIVE_NAME));
            getAsAdmin(path + "/hash").andExpect(jsonPath("$.document_hash").isNotEmpty());
        }
    }

    @Test
    public void bothReconciliationAliasesRequireAnAdminForListAndEveryResultFormat() throws Exception {
        RunSummary summary = new RunSummary();
        summary.runId = "run-1";
        ReconciliationReport report = new ReconciliationReport();
        report.runId = "run-1";
        when(repository.isAvailable()).thenReturn(true);
        when(repository.listRuns()).thenReturn(Collections.singletonList(summary));
        when(repository.findRun("run-1")).thenReturn(Optional.of(report));
        for (String path : RECONCILIATION_PATHS) {
            for (String suffix : new String[]{"", "/run-1", "/latest", "/run-1.csv", "/run-1.html"}) {
                assertDenied(path + suffix);
            }
        }
        verifyNoInteractions(repository);

        for (String path : RECONCILIATION_PATHS) {
            getAsAdmin(path).andExpect(jsonPath("$[0].run_id").value("run-1"));
            getAsAdmin(path + "/run-1").andExpect(jsonPath("$.run_id").value("run-1"));
            getAsAdmin(path + "/latest").andExpect(jsonPath("$.run_id").value("run-1"));
            getAsAdmin(path + "/run-1.csv").andExpect(content().contentTypeCompatibleWith("text/csv"));
            getAsAdmin(path + "/run-1.html").andExpect(content().contentTypeCompatibleWith("text/html"));
        }
    }

    private void assertDenied(String path) throws Exception {
        mvc.perform(get(path)).andExpect(status().isUnauthorized());
        for (String user : new String[]{ARCHIVE_NAME, "other-user"}) {
            mvc.perform(get(path).header("Authorization", JwtTestTokens.bearer(user)))
                    .andExpect(status().isForbidden());
        }
    }

    private ResultActions getAsAdmin(String path) throws Exception {
        String token = JwtTestTokens.token("operator", Collections.singletonList("admin"), JwtTestTokens.SECRET, "access");
        return mvc.perform(get(path).header("Authorization", "Bearer " + token)).andExpect(status().isOk());
    }
}

package com.otterworks.report.controller;

import com.otterworks.report.model.ReportCategory;
import com.otterworks.report.model.ReportRequest;
import com.otterworks.report.model.ReportType;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.test.context.ActiveProfiles;

import static org.junit.jupiter.api.Assertions.assertEquals;

/**
 * Full-servlet regression test verifying Spring Security 6 permits internal
 * {@code DispatcherType.ERROR} (/error) dispatches so validation errors return
 * 400 Bad Request instead of 403 Forbidden.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@ActiveProfiles("test")
public class ReportErrorDispatchIntegrationTest {

    @Autowired
    private TestRestTemplate restTemplate;

    @Test
    public void invalidCreateReportReturns400Not403OverRealServletContainer() {
        ReportRequest invalid = new ReportRequest();
        invalid.setCategory(ReportCategory.USAGE_ANALYTICS);
        invalid.setReportType(ReportType.CSV);
        invalid.setRequestedBy("parity-user");

        ResponseEntity<String> response = restTemplate.postForEntity(
                "/api/v1/reports", invalid, String.class);

        assertEquals(HttpStatus.BAD_REQUEST, response.getStatusCode());
    }

    @Test
    public void malformedJsonReturns400Not403OverRealServletContainer() {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        HttpEntity<String> entity = new HttpEntity<>("{not-valid-json", headers);

        ResponseEntity<String> response = restTemplate.postForEntity(
                "/api/v1/reports", entity, String.class);

        assertEquals(HttpStatus.BAD_REQUEST, response.getStatusCode());
    }
}

package com.otterworks.legacyportal.reporting;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.ClassPathResource;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ConditionalOnProperty(prefix = "portal.desk-reporting", name = "enabled", havingValue = "true")
class ReportDeskPage {
    @GetMapping(value = "/desk-reporting", produces = MediaType.TEXT_HTML_VALUE)
    Resource page() {
        return new ClassPathResource("desk-reporting/index.html");
    }
}

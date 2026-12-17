package com.otterworks.report.config;

import org.springframework.boot.context.event.ApplicationEnvironmentPreparedEvent;
import org.springframework.context.ApplicationListener;
import org.springframework.core.env.ConfigurableEnvironment;
import org.springframework.core.env.Environment;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.Profiles;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Fails startup immediately when required database configuration is missing or blank,
 * preventing silent fallbacks to localhost or default credentials.
 */
public class RequiredConfigValidator implements ApplicationListener<ApplicationEnvironmentPreparedEvent> {

    static final List<String> REQUIRED_KEYS = Collections.unmodifiableList(
            Arrays.asList("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD"));

    private static final String ARCHIVE_ONLY_PROPERTY_SOURCE = "archiveOnlyDatasourceDefaults";

    @Override
    public void onApplicationEvent(ApplicationEnvironmentPreparedEvent event) {
        ConfigurableEnvironment environment = event.getEnvironment();
        if (isArchiveOnlyMode(environment) && isBlank(environment.getProperty("DB_HOST"))) {
            Map<String, Object> defaults = new HashMap<String, Object>();
            defaults.put("spring.datasource.url", "jdbc:postgresql://archive-only.invalid:5432/disabled");
            defaults.put("spring.datasource.username", "disabled");
            defaults.put("spring.datasource.password", "disabled");
            environment.getPropertySources().addFirst(
                    new MapPropertySource(ARCHIVE_ONLY_PROPERTY_SOURCE, defaults));
            return;
        }
        validate(environment);
    }

    public static void validate(Environment environment) {
        if (environment.acceptsProfiles(Profiles.of("test")) || isArchiveOnlyMode(environment)) {
            return;
        }
        for (String key : REQUIRED_KEYS) {
            requireNonBlank(environment, key);
        }
    }

    static boolean isArchiveOnlyMode(Environment environment) {
        String archiveStore = environment.getProperty("ARCHIVE_STORE");
        String failTimeout = environment.getProperty("spring.datasource.hikari.initialization-fail-timeout");
        if (isBlank(failTimeout)) {
            failTimeout = environment.getProperty("SPRING_DATASOURCE_HIKARI_INITIALIZATION_FAIL_TIMEOUT");
        }
        return archiveStore != null
                && "azuresql".equalsIgnoreCase(archiveStore.trim())
                && failTimeout != null
                && "-1".equals(failTimeout.trim());
    }

    private static void requireNonBlank(Environment environment, String key) {
        if (isBlank(environment.getProperty(key))) {
            throw new IllegalStateException(key + " must be set");
        }
    }

    private static boolean isBlank(String value) {
        return value == null || value.trim().isEmpty();
    }
}

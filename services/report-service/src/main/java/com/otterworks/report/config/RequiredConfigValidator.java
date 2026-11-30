package com.otterworks.report.config;

import org.springframework.boot.context.event.ApplicationEnvironmentPreparedEvent;
import org.springframework.context.ApplicationListener;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * Fails startup immediately when required database configuration is missing or blank,
 * preventing silent fallbacks to localhost or default credentials.
 */
public class RequiredConfigValidator implements ApplicationListener<ApplicationEnvironmentPreparedEvent> {

    static final List<String> REQUIRED_KEYS = Collections.unmodifiableList(
            Arrays.asList("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD"));

    @Override
    public void onApplicationEvent(ApplicationEnvironmentPreparedEvent event) {
        validate(event.getEnvironment());
    }

    public static void validate(Environment environment) {
        if (environment.acceptsProfiles(Profiles.of("test"))) {
            return;
        }
        for (String key : REQUIRED_KEYS) {
            requireNonBlank(environment, key);
        }
    }

    private static void requireNonBlank(Environment environment, String key) {
        String value = environment.getProperty(key);
        if (value == null || value.trim().isEmpty()) {
            throw new IllegalStateException(key + " must be set");
        }
    }
}

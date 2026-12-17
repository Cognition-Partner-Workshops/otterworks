package com.otterworks.report.config;

import com.otterworks.report.ReportApplication;
import org.junit.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.WebApplicationType;
import org.springframework.mock.env.MockEnvironment;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.fail;

/**
 * Unit tests for {@link RequiredConfigValidator}.
 */
public class RequiredConfigValidatorTest {

    @Test
    public void missingOrBlankDbHostFailsWithKeyName() {
        assertKeyRequired("DB_HOST");
    }

    @Test
    public void missingOrBlankDbNameFailsWithKeyName() {
        assertKeyRequired("DB_NAME");
    }

    @Test
    public void missingOrBlankDbUserFailsWithKeyName() {
        assertKeyRequired("DB_USER");
    }

    @Test
    public void missingOrBlankDbPasswordFailsWithKeyName() {
        assertKeyRequired("DB_PASSWORD");
    }

    @Test
    public void validConfigurationPasses() {
        RequiredConfigValidator.validate(validEnvironment());
    }

    @Test
    public void testProfileSkipsDatabaseEnvValidation() {
        MockEnvironment env = new MockEnvironment();
        env.setActiveProfiles("test");
        RequiredConfigValidator.validate(env);
    }

    @Test
    public void azureArchiveOnlyModeSkipsPostgresValidation() {
        MockEnvironment env = new MockEnvironment()
                .withProperty("ARCHIVE_STORE", "azuresql")
                .withProperty("SPRING_DATASOURCE_HIKARI_INITIALIZATION_FAIL_TIMEOUT", "-1");
        RequiredConfigValidator.validate(env);
    }

    @Test
    public void springApplicationFailsFastWhenDbHostIsMissing() {
        SpringApplication app = new SpringApplication(ReportApplication.class);
        app.setWebApplicationType(WebApplicationType.NONE);
        try {
            app.run("--DB_HOST=", "--DB_NAME=otterworks", "--DB_USER=otterworks_admin", "--DB_PASSWORD=secret");
            fail("Expected startup failure when DB_HOST is blank");
        } catch (IllegalStateException ex) {
            assertEquals("DB_HOST must be set", ex.getMessage());
        }
    }

    private static MockEnvironment validEnvironment() {
        return new MockEnvironment()
                .withProperty("DB_HOST", "postgres.internal")
                .withProperty("DB_NAME", "otterworks")
                .withProperty("DB_USER", "otterworks_admin")
                .withProperty("DB_PASSWORD", "secret");
    }

    private static void assertKeyRequired(String missingKey) {
        String[] invalidValues = new String[]{null, "", "   "};
        for (String invalidValue : invalidValues) {
            MockEnvironment env = new MockEnvironment();
            for (String key : RequiredConfigValidator.REQUIRED_KEYS) {
                if (key.equals(missingKey)) {
                    if (invalidValue != null) {
                        env.withProperty(key, invalidValue);
                    }
                } else {
                    env.withProperty(key, "value-" + key);
                }
            }
            try {
                RequiredConfigValidator.validate(env);
                fail("Expected IllegalStateException when " + missingKey + " is " + invalidValue);
            } catch (IllegalStateException ex) {
                assertEquals(missingKey + " must be set", ex.getMessage());
            }
        }
    }
}

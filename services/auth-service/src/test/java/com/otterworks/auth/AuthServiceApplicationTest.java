package com.otterworks.auth;

import static org.assertj.core.api.Assertions.assertThatIllegalStateException;

import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.mock.env.MockEnvironment;

class AuthServiceApplicationTest {

  @ParameterizedTest
  @NullAndEmptySource
  @ValueSource(strings = {" \t "})
  void datasourceUrlMustBeSet(String url) {
    assertThatIllegalStateException()
        .isThrownBy(() -> AuthServiceApplication.requireDatasourceUrl(environmentWithUrl(url)))
        .withMessage("SPRING_DATASOURCE_URL must be set");
  }

  @Test
  void acceptsDatasourceUrlFromEnvironment() {
    AuthServiceApplication.requireDatasourceUrl(
        environmentWithUrl("jdbc:postgresql://postgres:5432/otterworks"));
  }

  private MockEnvironment environmentWithUrl(String url) {
    MockEnvironment environment = new MockEnvironment();
    environment
        .getPropertySources()
        .addFirst(
            new SystemEnvironmentPropertySource(
                "env", url == null ? Map.of() : Map.of("SPRING_DATASOURCE_URL", url)));
    return environment;
  }
}

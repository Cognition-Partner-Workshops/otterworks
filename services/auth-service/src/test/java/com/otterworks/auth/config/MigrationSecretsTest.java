package com.otterworks.auth.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.Resource;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;

class MigrationSecretsTest {

  private static final Pattern BCRYPT_HASH =
      Pattern.compile("\\$2[abxy]?\\$\\d{2}\\$[./A-Za-z0-9]{53}");
  private static final Pattern PASSWORD_NOTE = Pattern.compile("(?i)password\\s*[:=]\\s*\\S");

  @Test
  void migrations_shouldNotCarryPasswordHashesOrPasswords() throws IOException {
    Resource[] migrations =
        new PathMatchingResourcePatternResolver().getResources("classpath:db/migration/*.sql");
    assertThat(migrations).isNotEmpty();

    for (Resource migration : migrations) {
      String sql = migration.getContentAsString(StandardCharsets.UTF_8);
      assertThat(BCRYPT_HASH.matcher(sql).find())
          .as("%s contains a bcrypt hash", migration.getFilename())
          .isFalse();
      assertThat(PASSWORD_NOTE.matcher(sql).find())
          .as("%s states a password", migration.getFilename())
          .isFalse();
    }
  }
}

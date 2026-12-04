package com.otterworks.auth.config;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import org.flywaydb.core.Flyway;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.flyway.FlywayMigrationStrategy;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class FlywayConfig {

  /**
   * V1 was edited once, to take a committed password hash out of it. Databases that applied the
   * original recorded this checksum and would otherwise fail validation on boot.
   */
  static final int V1_CHECKSUM_WITH_SEEDED_HASH = -1077113232;

  static final int V1_CHECKSUM = 1799862345;

  private static final Logger log = LoggerFactory.getLogger(FlywayConfig.class);

  @Bean
  public FlywayMigrationStrategy flywayMigrationStrategy() {
    return flyway -> {
      acceptEditedV1(flyway);
      flyway.migrate();
    };
  }

  static void acceptEditedV1(Flyway flyway) {
    String historyTable = flyway.getConfiguration().getTable();
    try (Connection connection = flyway.getConfiguration().getDataSource().getConnection()) {
      if (!tableExists(connection, historyTable)) {
        return;
      }
      String sql =
          "UPDATE \"" + historyTable + "\" SET checksum = ? WHERE version = '1' AND checksum = ?";
      try (PreparedStatement update = connection.prepareStatement(sql)) {
        update.setInt(1, V1_CHECKSUM);
        update.setInt(2, V1_CHECKSUM_WITH_SEEDED_HASH);
        if (update.executeUpdate() > 0) {
          log.info("Recorded the current checksum of V1__create_users_table.sql");
        }
      }
      if (!connection.getAutoCommit()) {
        connection.commit();
      }
    } catch (SQLException e) {
      throw new IllegalStateException("Could not update the Flyway history for V1", e);
    }
  }

  private static boolean tableExists(Connection connection, String table) throws SQLException {
    try (ResultSet tables =
        connection.getMetaData().getTables(null, connection.getSchema(), table, null)) {
      return tables.next();
    }
  }
}

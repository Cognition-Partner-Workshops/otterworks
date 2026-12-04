package com.otterworks.auth.config;

import com.otterworks.auth.entity.User;
import com.otterworks.auth.repository.RefreshTokenRepository;
import com.otterworks.auth.repository.UserRepository;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Sets the admin account's password from the environment at boot. Without a supplied password the
 * account keeps the unusable hash the migrations leave it with, so nobody can log in as admin.
 */
@Component
public class AdminBootstrap implements ApplicationRunner {

  static final int MIN_PASSWORD_LENGTH = 8;

  private static final Logger log = LoggerFactory.getLogger(AdminBootstrap.class);

  private final UserRepository userRepository;
  private final RefreshTokenRepository refreshTokenRepository;
  private final PasswordEncoder passwordEncoder;
  private final TransactionTemplate transaction;
  private final String adminEmail;
  private final String adminPassword;

  public AdminBootstrap(
      UserRepository userRepository,
      RefreshTokenRepository refreshTokenRepository,
      PasswordEncoder passwordEncoder,
      PlatformTransactionManager transactionManager,
      @Value("${auth.bootstrap-admin.email:admin@otterworks.dev}") String adminEmail,
      @Value("${auth.bootstrap-admin.password:}") String adminPassword) {
    this.userRepository = userRepository;
    this.refreshTokenRepository = refreshTokenRepository;
    this.passwordEncoder = passwordEncoder;
    this.transaction = new TransactionTemplate(transactionManager);
    this.adminEmail = adminEmail;
    this.adminPassword = adminPassword;
  }

  @Override
  public void run(ApplicationArguments args) {
    if (adminPassword == null || adminPassword.isBlank()) {
      log.info("No bootstrap admin password supplied; admin login stays disabled");
      return;
    }
    if (adminPassword.length() < MIN_PASSWORD_LENGTH) {
      throw new IllegalStateException(
          "Bootstrap admin password must be at least " + MIN_PASSWORD_LENGTH + " characters");
    }

    transaction.executeWithoutResult(status -> setAdminPassword());
  }

  private void setAdminPassword() {
    User admin = userRepository.findByEmail(adminEmail).orElseGet(this::newAdmin);
    admin.getRoles().addAll(Set.of(User.Role.ADMIN, User.Role.USER));
    boolean passwordChanged = !matchesStoredHash(admin);
    if (passwordChanged) {
      admin.setPasswordHash(passwordEncoder.encode(adminPassword));
    }
    admin = userRepository.save(admin);
    if (passwordChanged) {
      refreshTokenRepository.revokeAllByUserId(admin.getId());
      log.info("Bootstrap admin password set for {}", adminEmail);
    }
  }

  private User newAdmin() {
    User admin = new User();
    admin.setEmail(adminEmail);
    admin.setDisplayName("Admin User");
    admin.setEmailVerified(true);
    return admin;
  }

  private boolean matchesStoredHash(User admin) {
    String storedHash = admin.getPasswordHash();
    return storedHash != null
        && storedHash.startsWith("$2")
        && passwordEncoder.matches(adminPassword, storedHash);
  }
}

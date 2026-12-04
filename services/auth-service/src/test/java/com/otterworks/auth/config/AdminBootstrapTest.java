package com.otterworks.auth.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.otterworks.auth.dto.LoginRequest;
import com.otterworks.auth.entity.User;
import com.otterworks.auth.repository.RefreshTokenRepository;
import com.otterworks.auth.repository.UserRepository;
import com.otterworks.auth.service.AuthService;
import java.util.HashSet;
import java.util.Set;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.transaction.PlatformTransactionManager;

@SpringBootTest
@ActiveProfiles("test")
class AdminBootstrapTest {

  private static final String ADMIN_EMAIL = "admin@otterworks.dev";
  private static final String UNUSABLE_HASH = "!";
  private static final String SUPPLIED_PASSWORD = "supplied-at-deploy-time";

  @Autowired private UserRepository userRepository;
  @Autowired private RefreshTokenRepository refreshTokenRepository;
  @Autowired private PasswordEncoder passwordEncoder;
  @Autowired private AuthService authService;
  @Autowired private PlatformTransactionManager transactionManager;

  @BeforeEach
  void setUp() {
    refreshTokenRepository.deleteAll();
    userRepository.deleteAll();
  }

  @Test
  void withoutSuppliedPassword_seededAdminCannotLogIn() {
    seedAdminAsMigrationsDo();

    bootstrap("").run(null);

    assertThat(userRepository.findByEmail(ADMIN_EMAIL).orElseThrow().getPasswordHash())
        .isEqualTo(UNUSABLE_HASH);
    for (String guess :
        new String[] {UNUSABLE_HASH, "", "not-the-supplied-password", SUPPLIED_PASSWORD}) {
      assertThatThrownBy(() -> authService.login(loginRequest(guess)))
          .isInstanceOf(IllegalArgumentException.class)
          .hasMessage("Invalid credentials");
    }
  }

  @Test
  void withSuppliedPassword_seededAdminLogsInWithIt() {
    seedAdminAsMigrationsDo();

    bootstrap(SUPPLIED_PASSWORD).run(null);

    User admin = userRepository.findByEmail(ADMIN_EMAIL).orElseThrow();
    assertThat(admin.getRoles()).contains(User.Role.ADMIN, User.Role.USER);
    assertThat(authService.login(loginRequest(SUPPLIED_PASSWORD)).getAccessToken()).isNotEmpty();
    assertThatThrownBy(() -> authService.login(loginRequest("not-the-supplied-password")))
        .isInstanceOf(IllegalArgumentException.class);
  }

  @Test
  void withSuppliedPassword_createsAdminWhenMissing() {
    bootstrap(SUPPLIED_PASSWORD).run(null);

    User admin = userRepository.findByEmail(ADMIN_EMAIL).orElseThrow();
    assertThat(admin.getRoles()).containsExactlyInAnyOrder(User.Role.ADMIN, User.Role.USER);
    assertThat(passwordEncoder.matches(SUPPLIED_PASSWORD, admin.getPasswordHash())).isTrue();
  }

  @Test
  void rerunWithSamePassword_keepsStoredHash() {
    bootstrap(SUPPLIED_PASSWORD).run(null);
    String firstHash = userRepository.findByEmail(ADMIN_EMAIL).orElseThrow().getPasswordHash();

    bootstrap(SUPPLIED_PASSWORD).run(null);

    assertThat(userRepository.findByEmail(ADMIN_EMAIL).orElseThrow().getPasswordHash())
        .isEqualTo(firstHash);
  }

  @Test
  void shortPassword_isRejected() {
    assertThatThrownBy(() -> bootstrap("short").run(null))
        .isInstanceOf(IllegalStateException.class);
    assertThat(userRepository.existsByEmail(ADMIN_EMAIL)).isFalse();
  }

  private AdminBootstrap bootstrap(String password) {
    return new AdminBootstrap(
        userRepository,
        refreshTokenRepository,
        passwordEncoder,
        transactionManager,
        ADMIN_EMAIL,
        password);
  }

  private void seedAdminAsMigrationsDo() {
    User admin = new User();
    admin.setEmail(ADMIN_EMAIL);
    admin.setPasswordHash(UNUSABLE_HASH);
    admin.setDisplayName("Admin User");
    admin.setRoles(new HashSet<>(Set.of(User.Role.ADMIN, User.Role.USER)));
    userRepository.save(admin);
  }

  private LoginRequest loginRequest(String password) {
    LoginRequest request = new LoginRequest();
    request.setEmail(ADMIN_EMAIL);
    request.setPassword(password);
    return request;
  }
}

package com.otterworks.auth.security;

import static org.assertj.core.api.Assertions.*;

import com.otterworks.auth.entity.User;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;

class JwtAuthFilterTest {

  private static final String SECRET =
      "test-jwt-secret-otterworks-must-be-at-least-32-bytes-long-for-hmac";

  private JwtTokenProvider jwtTokenProvider;
  private JwtAuthFilter filter;

  @BeforeEach
  void setUp() {
    SecurityContextHolder.clearContext();
    jwtTokenProvider = new JwtTokenProvider(SECRET, 3600, 2592000);
    filter = new JwtAuthFilter(jwtTokenProvider);
  }

  @AfterEach
  void tearDown() {
    SecurityContextHolder.clearContext();
  }

  @Test
  void validAccessToken_shouldAuthenticateWithSubjectAndRoles() throws Exception {
    User user = createUser(Set.of(User.Role.USER, User.Role.ADMIN));
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Bearer " + jwtTokenProvider.generateAccessToken(user), chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNotNull();
    assertThat(auth.isAuthenticated()).isTrue();
    assertThat(auth.getPrincipal()).isEqualTo(user.getId().toString());
    assertThat(auth.getAuthorities())
        .extracting(GrantedAuthority::getAuthority)
        .containsExactlyInAnyOrder("ROLE_USER", "ROLE_ADMIN");
  }

  @Test
  void refreshToken_shouldNotAuthenticateButContinueChain() throws Exception {
    User user = createUser(Set.of(User.Role.ADMIN));
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Bearer " + jwtTokenProvider.generateRefreshToken(user), chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNull();
  }

  @Test
  void missingHeader_shouldContinueUnauthenticated() throws Exception {
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter(null, chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNull();
  }

  @Test
  void nonBearerScheme_shouldBeIgnored() throws Exception {
    User user = createUser(Set.of(User.Role.USER));
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Basic " + jwtTokenProvider.generateAccessToken(user), chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNull();
  }

  @Test
  void malformedToken_shouldContinueUnauthenticated() throws Exception {
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Bearer not.a.jwt", chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNull();
  }

  @Test
  void tokenSignedWithDifferentKey_shouldNotAuthenticate() throws Exception {
    User user = createUser(Set.of(User.Role.ADMIN));
    JwtTokenProvider otherProvider =
        new JwtTokenProvider(UUID.randomUUID() + "-" + UUID.randomUUID(), 3600, 2592000);
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Bearer " + otherProvider.generateAccessToken(user), chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNull();
  }

  @Test
  void expiredToken_shouldNotAuthenticate() throws Exception {
    Instant past = Instant.now().minusSeconds(7200);
    String token =
        Jwts.builder()
            .subject(UUID.randomUUID().toString())
            .claim("type", "access")
            .claim("roles", java.util.List.of("USER"))
            .issuedAt(Date.from(past))
            .expiration(Date.from(past.plusSeconds(60)))
            .signWith(Keys.hmacShaKeyFor(SECRET.getBytes(StandardCharsets.UTF_8)))
            .compact();
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Bearer " + token, chain);

    assertThat(chain.getRequest()).isNotNull();
    assertThat(auth).isNull();
  }

  @Test
  void tokenWithoutRoles_shouldAuthenticateWithNoAuthorities() throws Exception {
    String userId = UUID.randomUUID().toString();
    String token =
        Jwts.builder()
            .subject(userId)
            .claim("type", "access")
            .issuedAt(new Date())
            .expiration(Date.from(Instant.now().plusSeconds(600)))
            .signWith(Keys.hmacShaKeyFor(SECRET.getBytes(StandardCharsets.UTF_8)))
            .compact();
    MockFilterChain chain = new MockFilterChain();

    Authentication auth = runFilter("Bearer " + token, chain);

    assertThat(auth).isNotNull();
    assertThat(auth.getPrincipal()).isEqualTo(userId);
    assertThat(auth.getAuthorities()).isEmpty();
  }

  private Authentication runFilter(String authorizationHeader, MockFilterChain chain)
      throws Exception {
    MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/v1/auth/profile");
    if (authorizationHeader != null) {
      request.addHeader("Authorization", authorizationHeader);
    }
    filter.doFilter(request, new MockHttpServletResponse(), chain);
    return SecurityContextHolder.getContext().getAuthentication();
  }

  private User createUser(Set<User.Role> roles) {
    User user = new User();
    user.setId(UUID.randomUUID());
    user.setEmail("filter@otterworks.dev");
    user.setDisplayName("Filter User");
    user.setRoles(roles);
    return user;
  }
}

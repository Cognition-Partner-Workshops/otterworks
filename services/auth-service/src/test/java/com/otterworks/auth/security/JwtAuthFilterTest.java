package com.otterworks.auth.security;

import static org.assertj.core.api.Assertions.*;

import com.otterworks.auth.entity.User;
import java.security.SecureRandom;
import java.util.HexFormat;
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

  private JwtTokenProvider jwtTokenProvider;
  private JwtAuthFilter filter;
  private User user;

  @BeforeEach
  void setUp() {
    jwtTokenProvider = new JwtTokenProvider(randomSecret(), 3600, 2592000);
    filter = new JwtAuthFilter(jwtTokenProvider);

    user = new User();
    user.setId(UUID.randomUUID());
    user.setEmail("filter@otterworks.dev");
    user.setDisplayName("Filter User");
    user.setRoles(Set.of(User.Role.USER, User.Role.ADMIN));
    SecurityContextHolder.clearContext();
  }

  @AfterEach
  void tearDown() {
    SecurityContextHolder.clearContext();
  }

  @Test
  void validAccessToken_authenticatesWithUserIdAndPrefixedRoles() throws Exception {
    CapturingFilterChain chain = runFilter("Bearer " + jwtTokenProvider.generateAccessToken(user));

    Authentication auth = chain.getAuthentication();
    assertThat(auth).isNotNull();
    assertThat(auth.getPrincipal()).isEqualTo(user.getId().toString());
    assertThat(auth.getAuthorities())
        .extracting(GrantedAuthority::getAuthority)
        .containsExactlyInAnyOrder("ROLE_USER", "ROLE_ADMIN");
    assertThat(chain.getRequest()).isNotNull();
  }

  @Test
  void refreshToken_isNotAcceptedAsAuthentication() throws Exception {
    CapturingFilterChain chain = runFilter("Bearer " + jwtTokenProvider.generateRefreshToken(user));

    assertThat(chain.getAuthentication()).isNull();
    assertThat(chain.getRequest()).as("request still proceeds down the chain").isNotNull();
  }

  @Test
  void tokenSignedWithDifferentKey_isIgnored() throws Exception {
    JwtTokenProvider otherProvider = new JwtTokenProvider(randomSecret(), 3600, 2592000);
    CapturingFilterChain chain = runFilter("Bearer " + otherProvider.generateAccessToken(user));

    assertThat(chain.getAuthentication()).isNull();
    assertThat(chain.getRequest()).isNotNull();
  }

  @Test
  void expiredToken_isIgnored() throws Exception {
    JwtTokenProvider expiringProvider = new JwtTokenProvider(randomSecret(), -60, 2592000);
    filter = new JwtAuthFilter(expiringProvider);
    CapturingFilterChain chain = runFilter("Bearer " + expiringProvider.generateAccessToken(user));

    assertThat(chain.getAuthentication()).isNull();
  }

  @Test
  void malformedToken_isIgnored() throws Exception {
    CapturingFilterChain chain = runFilter("Bearer not-a-jwt");

    assertThat(chain.getAuthentication()).isNull();
    assertThat(chain.getRequest()).isNotNull();
  }

  @Test
  void nonBearerAuthorizationHeader_isIgnored() throws Exception {
    CapturingFilterChain chain = runFilter("Basic " + jwtTokenProvider.generateAccessToken(user));

    assertThat(chain.getAuthentication()).isNull();
  }

  @Test
  void missingAuthorizationHeader_passesThroughUnauthenticated() throws Exception {
    CapturingFilterChain chain = runFilter(null);

    assertThat(chain.getAuthentication()).isNull();
    assertThat(chain.getRequest()).isNotNull();
  }

  private CapturingFilterChain runFilter(String authorizationHeader) throws Exception {
    MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/v1/auth/me");
    if (authorizationHeader != null) {
      request.addHeader("Authorization", authorizationHeader);
    }
    CapturingFilterChain chain = new CapturingFilterChain();
    filter.doFilter(request, new MockHttpServletResponse(), chain);
    return chain;
  }

  private static String randomSecret() {
    byte[] bytes = new byte[48];
    new SecureRandom().nextBytes(bytes);
    return HexFormat.of().formatHex(bytes);
  }

  /** Records the authentication visible to downstream filters at the time the chain runs. */
  private static class CapturingFilterChain extends MockFilterChain {
    private Authentication authentication;

    @Override
    public void doFilter(
        jakarta.servlet.ServletRequest request, jakarta.servlet.ServletResponse response)
        throws java.io.IOException, jakarta.servlet.ServletException {
      authentication = SecurityContextHolder.getContext().getAuthentication();
      super.doFilter(request, response);
    }

    Authentication getAuthentication() {
      return authentication;
    }
  }
}

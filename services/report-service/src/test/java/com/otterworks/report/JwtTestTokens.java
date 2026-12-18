package com.otterworks.report;

import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;

import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.Date;
import java.util.List;

public final class JwtTestTokens {

    public static final String SECRET = "report-service-test-jwt-secret-0123456789abcdef";

    private JwtTestTokens() {
    }

    public static String bearer(String userId) {
        return "Bearer " + token(userId, Collections.singletonList("user"), SECRET, "access");
    }

    public static String token(String subject, List<String> roles, String secret, String type) {
        Date now = new Date();
        return Jwts.builder()
                .subject(subject)
                .claim("roles", roles)
                .claim("type", type)
                .issuedAt(now)
                .expiration(new Date(now.getTime() + 60_000L))
                .signWith(Keys.hmacShaKeyFor(secret.getBytes(StandardCharsets.UTF_8)))
                .compact();
    }
}

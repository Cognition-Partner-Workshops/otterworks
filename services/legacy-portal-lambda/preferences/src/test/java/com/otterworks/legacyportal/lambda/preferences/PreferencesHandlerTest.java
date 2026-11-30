package com.otterworks.legacyportal.lambda.preferences;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class PreferencesHandlerTest {
    private final ObjectMapper mapper = new ObjectMapper();
    private final PreferencesHandler handler = new PreferencesHandler(new PreferenceRouter(
            new PreferenceRepository() {
                public Optional<UserPreference> findById(String userId) {
                    return Optional.empty();
                }

                public UserPreference save(UserPreference preference) {
                    return preference;
                }
            }));

    @Test
    void restEventUsesStageRelativePathAndDoesNotDecodeItAgain() throws Exception {
        Map<String, Object> response = handler.handleRequest(Map.of(
                "httpMethod", "GET",
                "path", "/api/preferences/user %2B+",
                "requestContext", Map.of("path", "/parity/api/preferences/user %2B+"),
                "multiValueQueryStringParameters", Map.of("ignored", List.of("a+b", "c"))), null);

        assertEquals(200, response.get("statusCode"));
        assertEquals(Map.of("Content-Type", "application/json"), response.get("headers"));
        assertEquals("user %2B+", mapper.readTree((String) response.get("body")).get("userId").asText());
    }

    @Test
    void restEventReadsMultiValueHeadersAndPreservesProxyErrors() throws Exception {
        Map<String, Object> response = handler.handleRequest(Map.of(
                "httpMethod", "PUT",
                "path", "/api/preferences/alice",
                "headers", Map.of("Content-Type", "text/plain"),
                "multiValueHeaders", Map.of("content-type", List.of("application/json")),
                "body", "{\"theme\":\"dark\",\"locale\":\"en-US\"}"), null);
        assertEquals(200, response.get("statusCode"));
        assertEquals("dark", mapper.readTree((String) response.get("body")).get("theme").asText());

        response = handler.handleRequest(Map.of("httpMethod", "GET", "path", "/API/preferences/alice"), null);
        assertEquals(404, response.get("statusCode"));
        assertEquals("/API/preferences/alice",
                mapper.readTree((String) response.get("body")).get("path").asText());
    }

    @Test
    void httpApiV2KeepsRawPathDecoding() throws Exception {
        Map<String, Object> response = handler.handleRequest(Map.of(
                "version", "2.0",
                "rawPath", "/api/preferences/user%20%2B+",
                "requestContext", Map.of("http", Map.of("method", "GET"))), null);
        assertEquals(200, response.get("statusCode"));
        assertEquals("user ++", mapper.readTree((String) response.get("body")).get("userId").asText());
        assertEquals(false, response.get("isBase64Encoded"));
    }
}

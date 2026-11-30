package com.otterworks.legacyportal.lambda.preferences;

import com.amazonaws.services.lambda.runtime.Context;
import com.amazonaws.services.lambda.runtime.RequestHandler;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public final class PreferencesHandler
        implements RequestHandler<Map<String, Object>, Map<String, Object>> {

    private static final ObjectMapper MAPPER = new ObjectMapper()
            .disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES);
    private final PreferenceRouter router;

    public PreferencesHandler() {
        this(new PreferenceRouter(
                DataApiPreferenceRepository.fromEnvironment(),
                "1".equals(System.getenv("FAIL_READS"))));
    }

    PreferencesHandler(PreferenceRouter router) {
        this.router = router;
    }

    @Override
    public Map<String, Object> handleRequest(Map<String, Object> event, Context context) {
        ProxyEvent request = MAPPER.convertValue(event == null ? Map.of() : event, ProxyEvent.class);
        boolean httpApi = "2.0".equals(request.version());
        Http http = request.requestContext() == null ? null : request.requestContext().http();
        PreferenceRouter.Response response = router.route(
                httpApi ? (http == null ? null : http.method()) : request.httpMethod(),
                httpApi ? request.rawPath() : request.path(),
                headers(request),
                request.body(),
                request.isBase64Encoded(),
                httpApi);
        return Map.of("statusCode", response.statusCode(), "headers", response.headers(),
                "body", response.body(), "isBase64Encoded", false);
    }

    private static Map<String, String> headers(ProxyEvent request) {
        Map<String, String> headers = new LinkedHashMap<>();
        if (request.headers() != null) {
            request.headers().forEach((name, value) ->
                    headers.put(name.toLowerCase(Locale.ROOT), value));
        }
        if (request.multiValueHeaders() != null) {
            request.multiValueHeaders().forEach((name, values) ->
                    headers.put(name.toLowerCase(Locale.ROOT), String.join(",", values)));
        }
        return headers;
    }

    private record ProxyEvent(String version, String rawPath, RequestContext requestContext,
            String path, String httpMethod, Map<String, String> headers,
            Map<String, List<String>> multiValueHeaders, String body, boolean isBase64Encoded) {}

    private record RequestContext(Http http) {}

    private record Http(String method) {}
}

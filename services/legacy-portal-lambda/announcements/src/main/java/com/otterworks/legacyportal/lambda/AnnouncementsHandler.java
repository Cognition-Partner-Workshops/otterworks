package com.otterworks.legacyportal.lambda;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.Clock;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.function.Consumer;
import java.util.function.Supplier;
import java.util.regex.Pattern;
import software.amazon.awssdk.http.urlconnection.UrlConnectionHttpClient;
import software.amazon.awssdk.services.eventbridge.EventBridgeClient;
import software.amazon.awssdk.services.eventbridge.model.PutEventsRequestEntry;
import software.amazon.awssdk.services.rdsdata.RdsDataClient;

public final class AnnouncementsHandler {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final System.Logger LOG = System.getLogger(AnnouncementsHandler.class.getName());
    private static final String ROOT = "/api/announcements";
    private static final Pattern ITEM = Pattern.compile(ROOT + "/([^/]+)(/publish)?/?");
    private static final String MEDIA_TYPE = "application/json";
    private static final DateTimeFormatter ERROR_TIME = DateTimeFormatter
            .ofPattern("uuuu-MM-dd'T'HH:mm:ss.SSSxxx").withZone(ZoneOffset.UTC);
    private static final String DEFAULT_BANNER =
            "OtterWorks Portal (on-prem) - contact portal-support@otterworks.example";
    private final AnnouncementRepository repository;
    private final Consumer<Announcement> events;
    private final Clock clock;
    private final Map<String, String> env;

    public AnnouncementsHandler() {
        this(repository(System.getenv()), publisher(System.getenv()), Clock.systemUTC(), System.getenv());
    }

    AnnouncementsHandler(AnnouncementRepository repository, Consumer<Announcement> events,
            Clock clock, Map<String, String> env) {
        this.repository = repository;
        this.events = events;
        this.clock = clock;
        this.env = env;
    }

    public Map<String, Object> handleRequest(Map<String, Object> event) {
        ProxyRequest request = new ProxyRequest(JSON.valueToTree(event));
        Response response = dispatch(request);
        return Map.of("statusCode", response.status(), "headers", response.headers(),
                "body", request.method().equals("HEAD") || response.body() == null ? "" : encode(response.body()),
                "isBase64Encoded", false);
    }

    private Response dispatch(ProxyRequest request) {
        String path = request.path();
        String method = request.method();
        boolean read = method.equals("GET") || method.equals("HEAD");
        boolean create = path.equals(ROOT) || path.equals(ROOT + "/");
        var match = ITEM.matcher(path);
        if (create || match.matches()) {
            boolean publish = !create && match.group(2) != null;
            if (method.equals("OPTIONS")) {
                String allowed = create ? "GET,HEAD,POST,OPTIONS" : publish ? "POST,OPTIONS" : "GET,HEAD,OPTIONS";
                return new Response(200, Map.of("Allow", allowed), null);
            }
            if (!(read && !publish || method.equals("POST") && (create || publish))) {
                return methodNotAllowed(path, create ? "POST, GET" : publish ? "POST" : "GET");
            }
            if (read && "1".equals(env.get("FAIL_READS"))) return error(500, "Internal Server Error", path);
            if (!request.acceptsJson()) return new Response(406, Map.of(), null);
            if (create) return read ? list(request) : create(request);
            return item(path, match.group(1), publish);
        }

        Object body = switch (path) {
            case "/health", "/health/" -> health();
            case "/actuator/health" -> actuatorHealth();
            case "/actuator/health/liveness", "/actuator/health/readiness" -> Map.of("status", "UP");
            case "/actuator/info" -> Map.of();
            case "/__lp_local/identity" -> Map.of("runToken", env.getOrDefault("RUN_TOKEN", ""),
                    "context", "announcements", "function", env.getOrDefault("AWS_LAMBDA_FUNCTION_NAME", ""),
                    "version", env.getOrDefault("AWS_LAMBDA_FUNCTION_VERSION", ""));
            default -> null;
        };
        if (body == null) return new Response(404,
                Map.of("Content-Type", MEDIA_TYPE, "Vary", "Origin, Access-Control-Request-Method, Access-Control-Request-Headers"),
                defaultError(404, "Not Found", path));
        if (method.equals("OPTIONS")) return new Response(200, Map.of("Allow", "GET,HEAD,OPTIONS"), null);
        if (!read) return methodNotAllowed(path, "GET,HEAD,OPTIONS");
        return request.acceptsJson() ? json(200, body) : new Response(406, Map.of(), null);
    }

    private Map<String, String> health() {
        Map<String, String> body = new LinkedHashMap<>();
        body.put("status", "UP");
        body.put("service", "legacy-portal");
        body.put("banner", env.getOrDefault("PORTAL_BANNER", DEFAULT_BANNER));
        return body;
    }

    private static Map<String, Object> actuatorHealth() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("status", "UP");
        body.put("groups", new String[]{"liveness", "readiness"});
        return body;
    }

    private Response list(ProxyRequest request) {
        String value = request.query("publishedOnly").strip();
        return switch (value.toLowerCase(Locale.ROOT)) {
            case "", "true", "on", "yes", "1" -> json(200, repository.list(true));
            case "false", "off", "no", "0" -> json(200, repository.list(false));
            default -> messageError(400, "Bad Request", "Invalid boolean value [" + value + "]");
        };
    }

    private Response create(ProxyRequest request) {
        try {
            String content = request.body();
            if (!content.isEmpty() && !request.jsonContentType()) {
                return new Response(415, Map.of("Content-Type", MEDIA_TYPE, "Accept", "application/json, application/*+json"),
                        defaultError(415, "Unsupported Media Type", request.path()));
            }
            JsonNode body = JSON.readTree(content);
            if (body == null || !body.isObject()) return error(400, "Bad Request", request.path());
            String title = text(body.path("title"));
            String message = text(body.path("body"));
            boolean published = published(body.path("published"));
            if (title.isBlank() || title.length() > 200 || message.isBlank() || message.length() > 4000) {
                return error(400, "Bad Request", request.path());
            }
            var createdAt = clock.instant();
            return write(201, request.path(), () -> {
                var saved = repository.create(title, message, published, createdAt, events);
                return new Announcement(saved.id(), saved.title(), saved.body(), saved.published(), createdAt);
            });
        } catch (JsonProcessingException | IllegalArgumentException e) {
            return error(400, "Bad Request", request.path());
        }
    }

    private Response item(String path, String rawId, boolean publish) {
        long id;
        try {
            String value = rawId.replaceAll("\\s", "");
            id = value.startsWith("0x") || value.startsWith("0X") || value.startsWith("#")
                    || value.startsWith("-0x") || value.startsWith("-0X") || value.startsWith("-#")
                    ? Long.decode(value) : Long.parseLong(value);
        } catch (NumberFormatException e) {
            return messageError(400, "Bad Request", e.getMessage());
        }
        var found = repository.find(id);
        if (found.isEmpty()) return messageError(404, "Not Found", "announcement " + id + " not found");
        if (!publish) return json(200, found.get());
        return write(200, path, () -> repository.publish(found.get(), events));
    }

    private Response write(int status, String path, Supplier<Announcement> operation) {
        try {
            return json(status, operation.get());
        } catch (RuntimeException error) {
            LOG.log(System.Logger.Level.WARNING, "Announcement write failed: {0}",
                    error.getClass().getSimpleName());
            return error(500, "Internal Server Error", path);
        }
    }

    private static String text(JsonNode field) {
        if (field.isMissingNode() || field.isNull()) return "";
        if (!field.isValueNode()) throw new IllegalArgumentException();
        return field.asText();
    }

    private static boolean published(JsonNode field) {
        if (field.isBoolean()) return field.booleanValue();
        if (field.isIntegralNumber()) return field.bigIntegerValue().signum() != 0;
        if (field.isNull() || field.isMissingNode()) return false;
        if (field.isTextual()) {
            return switch (field.textValue().strip()) {
                case "true", "True", "TRUE" -> true;
                case "", "null", "false", "False", "FALSE" -> false;
                default -> throw new IllegalArgumentException();
            };
        }
        throw new IllegalArgumentException();
    }

    private Response methodNotAllowed(String path, String allowed) {
        return new Response(405, Map.of("Content-Type", MEDIA_TYPE, "Allow", allowed),
                defaultError(405, "Method Not Allowed", path));
    }

    private Response error(int status, String reason, String path) {
        return json(status, defaultError(status, reason, path));
    }

    private static Response messageError(int status, String reason, String message) {
        Map<String, String> body = new LinkedHashMap<>();
        body.put("error", reason);
        body.put("message", message);
        return json(status, body);
    }

    private Map<String, Object> defaultError(int status, String reason, String path) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("timestamp", ERROR_TIME.format(clock.instant()));
        body.put("status", status);
        body.put("error", reason);
        body.put("path", path);
        return body;
    }

    private static Response json(int status, Object body) {
        return new Response(status, Map.of("Content-Type", MEDIA_TYPE), body);
    }

    private static String encode(Object value) {
        try {
            return JSON.writeValueAsString(value);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    private static AnnouncementRepository repository(Map<String, String> env) {
        return new DataApiAnnouncementRepository(
                RdsDataClient.builder().httpClientBuilder(UrlConnectionHttpClient.builder()).build(),
                env.get("CLUSTER_ARN"), env.get("SECRET_ARN"), env.get("DB_NAME"),
                env.getOrDefault("DB_SCHEMA", "announcements"));
    }

    private static Consumer<Announcement> publisher(Map<String, String> env) {
        String bus = env.getOrDefault("EVENT_BUS_NAME", "");
        if (bus.isBlank()) return ignored -> {};
        EventBridgeClient client = EventBridgeClient.builder().httpClientBuilder(UrlConnectionHttpClient.builder()).build();
        return announcement -> {
            var result = client.putEvents(request -> request.entries(PutEventsRequestEntry.builder()
                    .eventBusName(bus).source("otterworks.legacy-portal").detailType("announcement.published")
                    .detail(encode(announcement)).build()));
            if (result.failedEntryCount() != 0) throw new IllegalStateException("Announcement event delivery failed");
        };
    }

    private record Response(int status, Map<String, String> headers, Object body) {}
}

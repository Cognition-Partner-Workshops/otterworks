package com.otterworks.legacyportal.feedback;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.ObjectReader;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/feedback")
public class FeedbackController {

    private static final String TOKEN = "[!#$%&'*+.^_`|~0-9A-Za-z-]+";
    private static final String QUOTED = "\"(?:[\\t !#-\\[\\]-~\\x80-\\xFF]|\\\\[\\t -~\\x80-\\xFF])*+\"";
    private static final String OWS = "[ \\t]*";
    private static final Pattern PARAMETER = Pattern.compile(
            OWS + ";(?:" + OWS + "(" + TOKEN + ")" + OWS + "=" + OWS + "(" + TOKEN + "|" + QUOTED + "))?");
    private static final Pattern RANGE = Pattern.compile(
            OWS + "(?:(" + TOKEN + "(?:/" + TOKEN + ")?)((?:" + PARAMETER.pattern() + ")*+))?"
                    + OWS + "(?:,|\\z)");
    private static final Pattern QUALITY = Pattern.compile("(?:0(?:\\.[0-9]{0,3})?|1(?:\\.0{0,3})?)");

    private final FeedbackService service;
    private final FeedbackIntake intake;
    private final ObjectReader submissionReader;

    public FeedbackController(FeedbackService service, FeedbackIntake intake, ObjectMapper mapper) {
        this.service = service;
        this.intake = intake;
        this.submissionReader = mapper.readerFor(JsonNode.class)
                .with(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    }

    @PostMapping(consumes = {"application/json", "application/*+json"})
    public ResponseEntity<SubmissionResponse> submit(@RequestBody(required = false) byte[] body,
                                                     HttpServletRequest requestHeaders) {
        if (body == null && !hasJsonContentType(requestHeaders.getContentType())) {
            throw new ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE);
        }
        if (!acceptsJson(requestHeaders)) {
            return notAcceptable();
        }
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        JsonNode request;
        try {
            request = submissionReader.readValue(StandardCharsets.UTF_8.newDecoder()
                    .decode(ByteBuffer.wrap(body)).toString());
        } catch (IOException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        JsonNode rating = request.path("rating");
        if (!rating.isIntegralNumber() || !rating.canConvertToInt()
                || rating.intValue() < FeedbackService.MIN_RATING
                || rating.intValue() > FeedbackService.MAX_RATING) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return ResponseEntity.accepted().contentType(MediaType.APPLICATION_JSON).body(new SubmissionResponse(intake.accept(
                requiredText(request.path("userId"), 100), rating.intValue(),
                requiredText(request.path("message"), 2000))));
    }

    private static <T> ResponseEntity<T> notAcceptable() {
        return ResponseEntity.status(HttpStatus.NOT_ACCEPTABLE).contentType(MediaType.APPLICATION_JSON).build();
    }

    private static boolean hasJsonContentType(String contentType) {
        if (contentType == null) {
            return false;
        }
        try {
            MediaType mediaType = MediaType.parseMediaType(contentType);
            return "application".equalsIgnoreCase(mediaType.getType())
                    && ("json".equalsIgnoreCase(mediaType.getSubtype())
                    || "json".equalsIgnoreCase(mediaType.getSubtypeSuffix()));
        } catch (IllegalArgumentException ex) {
            return false;
        }
    }

    private static boolean acceptsJson(HttpServletRequest request) {
        String header = String.join(",", Collections.list(request.getHeaders(HttpHeaders.ACCEPT)));
        Matcher ranges = RANGE.matcher(header);
        boolean empty = true;
        int best = -1;
        double quality = 0;
        for (int offset = 0; offset < header.length(); offset = ranges.end()) {
            if (!ranges.region(offset, header.length()).lookingAt()) {
                return false;
            }
            if (ranges.group(1) == null) {
                continue;
            }
            empty = false;
            String media = ranges.group(1).toLowerCase(Locale.ROOT);
            if (!media.equals("*") && (!media.contains("/") || media.startsWith("*/") && !media.equals("*/*"))) {
                return false;
            }
            boolean profile = false;
            double weight = 1;
            Matcher parameters = PARAMETER.matcher(ranges.group(2));
            while (parameters.find()) {
                if ("q".equalsIgnoreCase(parameters.group(1))) {
                    String value = parameters.group(2);
                    if (!QUALITY.matcher(value).matches()) {
                        return false;
                    }
                    weight = Double.parseDouble(value);
                } else if (parameters.group(1) != null) {
                    profile = true;
                }
            }
            int specificity = media.equals("application/json") ? 2 : media.equals("application/*") ? 1
                    : media.equals("*/*") || media.equals("*") ? 0 : -1;
            if (profile || specificity < 0) {
                continue;
            }
            if (specificity > best) {
                best = specificity;
                quality = weight;
            } else if (specificity == best) {
                quality = Math.max(quality, weight);
            }
        }
        return empty || quality > 0;
    }

    private String requiredText(JsonNode field, int maxLength) {
        String text = field.textValue();
        if (text == null || text.trim().isEmpty() || text.length() > maxLength
                || text.indexOf('\0') >= 0
                || !StandardCharsets.UTF_8.newEncoder().canEncode(text)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return text;
    }

    @GetMapping
    public ResponseEntity<List<FeedbackResponse>> listForUser(@RequestParam(required = false) String userId,
                                                               HttpServletRequest request,
                                                               HttpServletResponse response) {
        response.addHeader(HttpHeaders.VARY, HttpHeaders.ACCEPT);
        if (!acceptsJson(request)) {
            return notAcceptable();
        }
        if (userId == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return ResponseEntity.ok().contentType(MediaType.APPLICATION_JSON).body(service.listForUser(userId).stream()
                .map(FeedbackResponse::from)
                .collect(Collectors.toList()));
    }

    @GetMapping("/average-rating")
    public ResponseEntity<AverageRatingResponse> averageRating(HttpServletRequest request,
                                                               HttpServletResponse response) {
        response.addHeader(HttpHeaders.VARY, HttpHeaders.ACCEPT);
        if (!acceptsJson(request)) {
            return notAcceptable();
        }
        return ResponseEntity.ok().contentType(MediaType.APPLICATION_JSON)
                .body(new AverageRatingResponse(service.averageRating()));
    }

    public static class SubmissionResponse {
        private final String submissionId;

        SubmissionResponse(String submissionId) {
            this.submissionId = submissionId;
        }

        public String getSubmissionId() {
            return submissionId;
        }
    }

    public static class FeedbackResponse {

        private final Long id;
        private final String userId;
        private final int rating;
        private final String message;
        private final Instant createdAt;

        private FeedbackResponse(
                Long id, String userId, int rating, String message, Instant createdAt) {
            this.id = id;
            this.userId = userId;
            this.rating = rating;
            this.message = message;
            this.createdAt = createdAt;
        }

        static FeedbackResponse from(Feedback f) {
            return new FeedbackResponse(
                    f.getId(), f.getUserId(), f.getRating(), f.getMessage(), f.getCreatedAt());
        }

        public Long getId() {
            return id;
        }

        public String getUserId() {
            return userId;
        }

        public int getRating() {
            return rating;
        }

        public String getMessage() {
            return message;
        }

        public Instant getCreatedAt() {
            return createdAt;
        }
    }

    public static class AverageRatingResponse {

        private final double averageRating;

        AverageRatingResponse(double averageRating) {
            this.averageRating = averageRating;
        }

        public double getAverageRating() {
            return averageRating;
        }
    }
}

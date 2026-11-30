package com.otterworks.legacyportal.feedback;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.ObjectReader;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/feedback")
public class FeedbackController {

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
    @ResponseStatus(HttpStatus.ACCEPTED)
    public SubmissionResponse submit(@RequestBody byte[] body) {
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
        return new SubmissionResponse(intake.accept(
                requiredText(request.path("userId"), 100), rating.intValue(),
                requiredText(request.path("message"), 2000)));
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
    public List<FeedbackResponse> listForUser(@RequestParam String userId) {
        return service.listForUser(userId).stream()
                .map(FeedbackResponse::from)
                .collect(Collectors.toList());
    }

    @GetMapping("/average-rating")
    public AverageRatingResponse averageRating() {
        return new AverageRatingResponse(service.averageRating());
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

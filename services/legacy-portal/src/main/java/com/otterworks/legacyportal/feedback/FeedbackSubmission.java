package com.otterworks.legacyportal.feedback;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.UUID;
import javax.persistence.Column;
import javax.persistence.Entity;
import javax.persistence.Id;
import javax.persistence.Table;

@Entity
@Table(name = "submission_outbox", schema = "feedback")
class FeedbackSubmission {

    @Id
    @Column(length = 36)
    private String id;

    @Column(nullable = false, length = 100)
    private String userId;

    @Column(nullable = false)
    private int rating;

    @Column(nullable = false, length = 2000)
    private String message;

    @Column(nullable = false)
    private Instant acceptedAt;

    protected FeedbackSubmission() {
    }

    FeedbackSubmission(String userId, int rating, String message) {
        this.id = UUID.randomUUID().toString();
        this.userId = userId;
        this.rating = rating;
        this.message = message;
        this.acceptedAt = Instant.now().truncatedTo(ChronoUnit.MICROS);
    }

    String id() {
        return id;
    }

    Feedback toFeedback() {
        return new Feedback(userId, rating, message, acceptedAt, id);
    }
}

package com.otterworks.legacyportal.feedback;

import java.util.List;
import javax.persistence.EntityManager;
import javax.persistence.LockModeType;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class FeedbackIntake {

    private final EntityManager entities;

    FeedbackIntake(EntityManager entities) {
        this.entities = entities;
    }

    @Transactional
    public String accept(String userId, int rating, String message) {
        FeedbackSubmission submission = new FeedbackSubmission(userId, rating, message);
        entities.persist(submission);
        return submission.id();
    }

    @Transactional
    public void drain() {
        List<FeedbackSubmission> batch = entities.createQuery(
                        "select s from FeedbackSubmission s order by s.acceptedAt, s.id",
                        FeedbackSubmission.class)
                .setMaxResults(25)
                .setLockMode(LockModeType.PESSIMISTIC_WRITE)
                .getResultList();
        for (FeedbackSubmission submission : batch) {
            entities.persist(submission.toFeedback());
            entities.remove(submission);
        }
    }
}

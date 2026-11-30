package com.otterworks.legacyportal.feedback;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;

@Configuration(proxyBeanMethods = false)
@EnableScheduling
@ConditionalOnProperty(name = "portal.feedback.worker.enabled", matchIfMissing = true)
class FeedbackOutboxWorker {

    private final FeedbackIntake intake;

    FeedbackOutboxWorker(FeedbackIntake intake) {
        this.intake = intake;
    }

    @Scheduled(fixedDelayString = "${portal.feedback.worker.poll-ms:100}")
    void drain() {
        intake.drain();
    }
}

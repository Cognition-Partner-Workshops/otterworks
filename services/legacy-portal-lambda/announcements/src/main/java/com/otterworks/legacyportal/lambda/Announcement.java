package com.otterworks.legacyportal.lambda;

import java.time.Instant;

record Announcement(long id, String title, String body, boolean published, String createdAt) {
    Announcement(long id, String title, String body, boolean published, Instant createdAt) {
        this(id, title, body, published, createdAt.toString());
    }
}

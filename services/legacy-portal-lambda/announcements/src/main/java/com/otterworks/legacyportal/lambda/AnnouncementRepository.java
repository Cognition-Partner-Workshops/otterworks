package com.otterworks.legacyportal.lambda;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

interface AnnouncementRepository {
    Optional<Announcement> find(long id);
    List<Announcement> list(boolean publishedOnly);
    Announcement create(String title, String body, boolean published, Instant createdAt);
    Announcement publish(Announcement announcement);
}

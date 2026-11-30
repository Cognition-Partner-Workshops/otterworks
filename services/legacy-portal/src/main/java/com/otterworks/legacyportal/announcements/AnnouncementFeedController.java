package com.otterworks.legacyportal.announcements;

import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class AnnouncementFeedController {
    private final AnnouncementRepository announcements;

    public AnnouncementFeedController(AnnouncementRepository announcements) {
        this.announcements = announcements;
    }

    @GetMapping("/api/v1/announcement-feed")
    public List<Announcement> feed() {
        return announcements.findByPublishedTrueOrderByCreatedAtDesc();
    }
}

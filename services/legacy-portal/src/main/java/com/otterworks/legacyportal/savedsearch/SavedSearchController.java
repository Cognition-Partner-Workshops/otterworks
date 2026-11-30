package com.otterworks.legacyportal.savedsearch;

import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class SavedSearchController {
    private final JdbcTemplate jdbc;

    public SavedSearchController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/api/saved-searches")
    public List<Map<String, Object>> savedSearches(@RequestParam String userId) {
        return jdbc.queryForList(
                "select s.id as \"id\", s.label as \"label\", s.phrase as \"phrase\", a.title as \"announcementTitle\" "
                        + "from portal_operations.saved_search s "
                        + "join announcements.announcement a on a.id = s.announcement_id "
                        + "where s.user_id = ? and a.published = true order by s.id limit 50", userId);
    }
}

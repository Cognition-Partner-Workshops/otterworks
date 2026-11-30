package com.otterworks.legacyportal.photos;

import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ProfilePhotoController {
    private final JdbcTemplate jdbc;
    private final boolean localize;

    public ProfilePhotoController(JdbcTemplate jdbc, @Value("${portal.profile-photo.localized:true}") boolean localize) {
        this.jdbc = jdbc;
        this.localize = localize;
    }

    @GetMapping("/api/profile-photos")
    public List<Map<String, Object>> photos(@RequestParam String userId) {
        return jdbc.queryForList(
                "select ph.id as \"id\", ph.asset_key as \"assetKey\", "
                        + "case when ? then p.locale else 'en-US' end as \"locale\" "
                        + "from portal_operations.profile_photo ph "
                        + "join user_preferences.user_preference p on p.user_id = ph.user_id "
                        + "where ph.user_id = ? order by ph.id desc limit 12", localize, userId);
    }
}

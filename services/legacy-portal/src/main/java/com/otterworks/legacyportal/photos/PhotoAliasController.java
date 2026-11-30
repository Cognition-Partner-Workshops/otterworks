package com.otterworks.legacyportal.photos;

import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class PhotoAliasController {
    private final JdbcTemplate jdbc;
    private final boolean includeAliases;

    public PhotoAliasController(JdbcTemplate jdbc,
                                @Value("${portal.profile-photo.include-compatible-aliases:true}") boolean includeAliases) {
        this.jdbc = jdbc;
        this.includeAliases = includeAliases;
    }

    @GetMapping("/api/photo-aliases")
    public List<Map<String, Object>> aliases(@RequestParam String userId) {
        if (!includeAliases) {
            return List.of();
        }
        return jdbc.queryForList("select id as \"aliasId\", asset_key as \"assetKey\" "
                + "from portal_operations.profile_photo where user_id = ? order by id limit 10", userId);
    }
}

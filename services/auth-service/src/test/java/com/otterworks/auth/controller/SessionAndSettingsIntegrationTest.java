package com.otterworks.auth.controller;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.otterworks.auth.repository.RefreshTokenRepository;
import com.otterworks.auth.repository.UserRepository;
import com.otterworks.auth.repository.UserSettingsRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class SessionAndSettingsIntegrationTest {

  @Autowired private MockMvc mockMvc;
  @Autowired private ObjectMapper objectMapper;
  @Autowired private UserRepository userRepository;
  @Autowired private RefreshTokenRepository refreshTokenRepository;
  @Autowired private UserSettingsRepository userSettingsRepository;

  @BeforeEach
  void setUp() {
    userSettingsRepository.deleteAll();
    refreshTokenRepository.deleteAll();
    userRepository.deleteAll();
  }

  // -- Token handling --

  @Test
  void refreshToken_shouldNotBeAcceptedAsAccessToken() throws Exception {
    JsonNode tokens = register("refresh-as-access@otterworks.dev", "Refresh Access");

    mockMvc
        .perform(
            get("/api/v1/auth/profile").header("Authorization", bearer(tokens, "refreshToken")))
        .andExpect(status().isForbidden());
  }

  @Test
  void tamperedAccessToken_shouldBeRejected() throws Exception {
    JsonNode tokens = register("tampered@otterworks.dev", "Tampered User");
    String accessToken = tokens.get("accessToken").asText();
    String tampered = accessToken.substring(0, accessToken.length() - 2) + "xx";

    mockMvc
        .perform(get("/api/v1/auth/profile").header("Authorization", "Bearer " + tampered))
        .andExpect(status().isForbidden());
  }

  @Test
  void refresh_shouldRejectAccessToken() throws Exception {
    JsonNode tokens = register("access-as-refresh@otterworks.dev", "Access Refresh");

    mockMvc
        .perform(
            post("/api/v1/auth/refresh").header("Authorization", bearer(tokens, "accessToken")))
        .andExpect(status().isBadRequest());
  }

  @Test
  void refresh_shouldRotateAndRevokePreviousRefreshToken() throws Exception {
    JsonNode tokens = register("rotate@otterworks.dev", "Rotate User");
    String original = bearer(tokens, "refreshToken");

    mockMvc
        .perform(post("/api/v1/auth/refresh").header("Authorization", original))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.refreshToken").isNotEmpty());

    mockMvc
        .perform(post("/api/v1/auth/refresh").header("Authorization", original))
        .andExpect(status().isBadRequest());
  }

  @Test
  void logout_shouldRevokeRefreshTokens() throws Exception {
    JsonNode tokens = register("logout@otterworks.dev", "Logout User");

    mockMvc
        .perform(post("/api/v1/auth/logout").header("Authorization", bearer(tokens, "accessToken")))
        .andExpect(status().isNoContent());

    mockMvc
        .perform(
            post("/api/v1/auth/refresh").header("Authorization", bearer(tokens, "refreshToken")))
        .andExpect(status().isBadRequest());
  }

  @Test
  void logout_shouldRequireAuthentication() throws Exception {
    mockMvc.perform(post("/api/v1/auth/logout")).andExpect(status().isForbidden());
  }

  // -- User lookup --

  @Test
  void lookupByEmail_shouldReturnPublicFieldsOnly() throws Exception {
    register("target@otterworks.dev", "Target User");
    JsonNode caller = register("caller@otterworks.dev", "Caller User");

    mockMvc
        .perform(
            get("/api/v1/auth/users/lookup")
                .param("email", "target@otterworks.dev")
                .header("Authorization", bearer(caller, "accessToken")))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.id").isNotEmpty())
        .andExpect(jsonPath("$.email").value("target@otterworks.dev"))
        .andExpect(jsonPath("$.displayName").value("Target User"))
        .andExpect(jsonPath("$.passwordHash").doesNotExist())
        .andExpect(jsonPath("$.roles").doesNotExist());
  }

  @Test
  void lookupById_shouldReturnUser() throws Exception {
    JsonNode target = register("by-id@otterworks.dev", "By Id User");
    String targetId = target.get("user").get("id").asText();
    JsonNode caller = register("by-id-caller@otterworks.dev", "Caller");

    mockMvc
        .perform(
            get("/api/v1/auth/users/by-id/" + targetId)
                .header("Authorization", bearer(caller, "accessToken")))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.id").value(targetId))
        .andExpect(jsonPath("$.email").value("by-id@otterworks.dev"));
  }

  @Test
  void lookup_shouldRequireAuthentication() throws Exception {
    mockMvc
        .perform(get("/api/v1/auth/users/lookup").param("email", "anyone@otterworks.dev"))
        .andExpect(status().isForbidden());
  }

  @Test
  void lookupByEmail_shouldRejectUnknownUser() throws Exception {
    JsonNode caller = register("unknown-caller@otterworks.dev", "Caller");

    mockMvc
        .perform(
            get("/api/v1/auth/users/lookup")
                .param("email", "missing@otterworks.dev")
                .header("Authorization", bearer(caller, "accessToken")))
        .andExpect(status().isBadRequest());
  }

  // -- Settings --

  @Test
  void getSettings_shouldReturnDefaultsForNewUser() throws Exception {
    JsonNode tokens = register("settings-default@otterworks.dev", "Settings User");

    mockMvc
        .perform(get("/api/v1/settings").header("Authorization", bearer(tokens, "accessToken")))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.notificationEmail").value(true))
        .andExpect(jsonPath("$.notificationInApp").value(true))
        .andExpect(jsonPath("$.notificationDesktop").value(false))
        .andExpect(jsonPath("$.theme").value("system"))
        .andExpect(jsonPath("$.language").value("en"));
  }

  @Test
  void updateSettings_shouldApplyOnlyProvidedFieldsAndPersist() throws Exception {
    JsonNode tokens = register("settings-update@otterworks.dev", "Settings Update");
    String auth = bearer(tokens, "accessToken");

    mockMvc
        .perform(
            patch("/api/v1/settings")
                .header("Authorization", auth)
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"theme\": \"dark\", \"notificationDesktop\": true}"))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.theme").value("dark"))
        .andExpect(jsonPath("$.notificationDesktop").value(true))
        .andExpect(jsonPath("$.notificationEmail").value(true))
        .andExpect(jsonPath("$.language").value("en"));

    mockMvc
        .perform(get("/api/v1/settings").header("Authorization", auth))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.theme").value("dark"))
        .andExpect(jsonPath("$.notificationDesktop").value(true));
  }

  @Test
  void settings_shouldRequireAuthentication() throws Exception {
    mockMvc.perform(get("/api/v1/settings")).andExpect(status().isForbidden());
    mockMvc
        .perform(patch("/api/v1/settings").contentType(MediaType.APPLICATION_JSON).content("{}"))
        .andExpect(status().isForbidden());
  }

  private JsonNode register(String email, String displayName) throws Exception {
    String body =
        String.format(
            "{\"email\": \"%s\", \"password\": \"password123\", \"displayName\": \"%s\"}",
            email, displayName);
    MvcResult result =
        mockMvc
            .perform(
                post("/api/v1/auth/register").contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isCreated())
            .andReturn();
    return objectMapper.readTree(result.getResponse().getContentAsString());
  }

  private static String bearer(JsonNode tokens, String field) {
    return "Bearer " + tokens.get(field).asText();
  }
}

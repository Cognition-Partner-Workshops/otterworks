package com.otterworks.auth.service;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import com.otterworks.auth.dto.UpdateSettingsRequest;
import com.otterworks.auth.dto.UserSettingsDTO;
import com.otterworks.auth.entity.User;
import com.otterworks.auth.entity.UserSettings;
import com.otterworks.auth.repository.UserRepository;
import com.otterworks.auth.repository.UserSettingsRepository;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class UserSettingsServiceTest {

  @Mock private UserSettingsRepository settingsRepository;
  @Mock private UserRepository userRepository;

  @InjectMocks private UserSettingsService settingsService;

  private UUID userId;
  private User user;

  @BeforeEach
  void setUp() {
    userId = UUID.randomUUID();
    user = new User();
    user.setId(userId);
    user.setEmail("settings@otterworks.dev");
  }

  @Test
  void getSettings_returnsExistingSettings() {
    UserSettings existing = new UserSettings();
    existing.setTheme("dark");
    existing.setLanguage("fr");
    when(settingsRepository.findById(userId)).thenReturn(Optional.of(existing));

    UserSettingsDTO dto = settingsService.getSettings(userId);

    assertThat(dto.getTheme()).isEqualTo("dark");
    assertThat(dto.getLanguage()).isEqualTo("fr");
    verify(settingsRepository, never()).save(any());
  }

  @Test
  void getSettings_createsDefaultsOnFirstAccess() {
    when(settingsRepository.findById(userId)).thenReturn(Optional.empty());
    when(userRepository.findById(userId)).thenReturn(Optional.of(user));
    when(settingsRepository.save(any(UserSettings.class))).thenAnswer(inv -> inv.getArgument(0));

    UserSettingsDTO dto = settingsService.getSettings(userId);

    assertThat(dto.isNotificationEmail()).isTrue();
    assertThat(dto.isNotificationInApp()).isTrue();
    assertThat(dto.isNotificationDesktop()).isFalse();
    assertThat(dto.getTheme()).isEqualTo("system");
    assertThat(dto.getLanguage()).isEqualTo("en");

    ArgumentCaptor<UserSettings> saved = ArgumentCaptor.forClass(UserSettings.class);
    verify(settingsRepository).save(saved.capture());
    assertThat(saved.getValue().getUser()).isSameAs(user);
  }

  @Test
  void getSettings_unknownUserThrowsAndCreatesNothing() {
    when(settingsRepository.findById(userId)).thenReturn(Optional.empty());
    when(userRepository.findById(userId)).thenReturn(Optional.empty());

    assertThatThrownBy(() -> settingsService.getSettings(userId))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("User not found");
    verify(settingsRepository, never()).save(any());
  }

  @Test
  void updateSettings_appliesOnlyNonNullFields() {
    UserSettings existing = new UserSettings();
    when(settingsRepository.findById(userId)).thenReturn(Optional.of(existing));
    when(settingsRepository.save(any(UserSettings.class))).thenAnswer(inv -> inv.getArgument(0));

    UpdateSettingsRequest request = new UpdateSettingsRequest();
    request.setNotificationEmail(false);
    request.setNotificationDesktop(true);
    request.setTheme("dark");

    UserSettingsDTO dto = settingsService.updateSettings(userId, request);

    assertThat(dto.isNotificationEmail()).isFalse();
    assertThat(dto.isNotificationInApp()).as("unchanged").isTrue();
    assertThat(dto.isNotificationDesktop()).isTrue();
    assertThat(dto.getTheme()).isEqualTo("dark");
    assertThat(dto.getLanguage()).as("unchanged").isEqualTo("en");
  }

  @Test
  void updateSettings_createsDefaultsBeforeApplyingChanges() {
    when(settingsRepository.findById(userId)).thenReturn(Optional.empty());
    when(userRepository.findById(userId)).thenReturn(Optional.of(user));
    when(settingsRepository.save(any(UserSettings.class))).thenAnswer(inv -> inv.getArgument(0));

    UpdateSettingsRequest request = new UpdateSettingsRequest();
    request.setLanguage("de");

    UserSettingsDTO dto = settingsService.updateSettings(userId, request);

    assertThat(dto.getLanguage()).isEqualTo("de");
    assertThat(dto.getTheme()).isEqualTo("system");
    verify(settingsRepository, times(2)).save(any(UserSettings.class));
  }
}

package com.otterworks.auth.service;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import com.otterworks.auth.dto.UpdateProfileRequest;
import com.otterworks.auth.dto.UserDTO;
import com.otterworks.auth.entity.User;
import com.otterworks.auth.repository.UserRepository;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;

@ExtendWith(MockitoExtension.class)
class UserServiceTest {

  @Mock private UserRepository userRepository;

  @InjectMocks private UserService userService;

  private User testUser;

  @BeforeEach
  void setUp() {
    testUser = new User();
    testUser.setId(UUID.randomUUID());
    testUser.setEmail("profile@otterworks.dev");
    testUser.setDisplayName("Original Name");
    testUser.setAvatarUrl("https://cdn.otterworks.dev/a.png");
    testUser.setPasswordHash("$2a$12$secret-hash");
    testUser.setRoles(Set.of(User.Role.USER));
  }

  @Test
  void getProfile_returnsDtoWithoutPasswordHash() {
    when(userRepository.findById(testUser.getId())).thenReturn(Optional.of(testUser));

    UserDTO dto = userService.getProfile(testUser.getId());

    assertThat(dto.getId()).isEqualTo(testUser.getId().toString());
    assertThat(dto.getEmail()).isEqualTo("profile@otterworks.dev");
    assertThat(dto.getRoles()).containsExactly("USER");
    assertThat(dto.toString()).doesNotContain("secret-hash");
  }

  @Test
  void getProfile_unknownUserThrows() {
    UUID missing = UUID.randomUUID();
    when(userRepository.findById(missing)).thenReturn(Optional.empty());

    assertThatThrownBy(() -> userService.getProfile(missing))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessage("User not found");
  }

  @Test
  void updateProfile_appliesOnlyProvidedFields() {
    when(userRepository.findById(testUser.getId())).thenReturn(Optional.of(testUser));
    when(userRepository.save(any(User.class))).thenAnswer(inv -> inv.getArgument(0));

    UpdateProfileRequest request = new UpdateProfileRequest();
    request.setDisplayName("New Name");

    UserDTO dto = userService.updateProfile(testUser.getId(), request);

    assertThat(dto.getDisplayName()).isEqualTo("New Name");
    assertThat(dto.getAvatarUrl()).isEqualTo("https://cdn.otterworks.dev/a.png");
    assertThat(testUser.getEmail()).isEqualTo("profile@otterworks.dev");
    verify(userRepository).save(testUser);
  }

  @Test
  void updateProfile_updatesAvatarUrl() {
    when(userRepository.findById(testUser.getId())).thenReturn(Optional.of(testUser));
    when(userRepository.save(any(User.class))).thenAnswer(inv -> inv.getArgument(0));

    UpdateProfileRequest request = new UpdateProfileRequest();
    request.setAvatarUrl("https://cdn.otterworks.dev/b.png");

    UserDTO dto = userService.updateProfile(testUser.getId(), request);

    assertThat(dto.getAvatarUrl()).isEqualTo("https://cdn.otterworks.dev/b.png");
    assertThat(dto.getDisplayName()).isEqualTo("Original Name");
  }

  @Test
  void updateProfile_unknownUserDoesNotSave() {
    UUID missing = UUID.randomUUID();
    when(userRepository.findById(missing)).thenReturn(Optional.empty());

    assertThatThrownBy(() -> userService.updateProfile(missing, new UpdateProfileRequest()))
        .isInstanceOf(IllegalArgumentException.class);
    verify(userRepository, never()).save(any());
  }

  @Test
  void listUsers_mapsPageOfEntities() {
    Pageable pageable = PageRequest.of(0, 10);
    when(userRepository.findAll(pageable))
        .thenReturn(new PageImpl<>(List.of(testUser), pageable, 1));

    Page<UserDTO> page = userService.listUsers(pageable);

    assertThat(page.getTotalElements()).isEqualTo(1);
    assertThat(page.getContent())
        .extracting(UserDTO::getEmail)
        .containsExactly("profile@otterworks.dev");
  }

  @Test
  void findByEmail_returnsUserOrThrows() {
    when(userRepository.findByEmail("profile@otterworks.dev")).thenReturn(Optional.of(testUser));
    when(userRepository.findByEmail("nobody@otterworks.dev")).thenReturn(Optional.empty());

    assertThat(userService.findByEmail("profile@otterworks.dev").getId())
        .isEqualTo(testUser.getId().toString());
    assertThatThrownBy(() -> userService.findByEmail("nobody@otterworks.dev"))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("nobody@otterworks.dev");
  }
}

import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("@capacitor/core", () => ({ Capacitor: { isNativePlatform: () => false } }));

import { apiClient } from "./api-client";
import { notificationsApi } from "./api";

// Methods and shapes must match services/notification-service (shared/openapi/notification-service.yaml).
describe("notificationsApi", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("marks one notification read with PUT /notifications/{id}/read", async () => {
    const put = vi.spyOn(apiClient, "put").mockResolvedValue({ data: undefined });
    await notificationsApi.markRead("n-1");
    expect(put).toHaveBeenCalledWith("/notifications/n-1/read");
  });

  it("marks all notifications read with PUT /notifications/read-all", async () => {
    const put = vi.spyOn(apiClient, "put").mockResolvedValue({ data: { markedCount: 3 } });
    await notificationsApi.markAllRead();
    expect(put).toHaveBeenCalledWith("/notifications/read-all");
  });

  it("reads unreadCount from the unread-count response", async () => {
    vi.spyOn(apiClient, "get").mockResolvedValue({ data: { userId: "u-1", unreadCount: 7 } });
    await expect(notificationsApi.getUnreadCount()).resolves.toBe(7);
  });
});

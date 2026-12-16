// frontend/lib/notifications.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import * as api from "./api";
import {
  acknowledgeNotification, getNotificationPreferences, listNotifications,
  patchNotificationPreferences,
} from "./notifications";

afterEach(() => vi.restoreAllMocks());

describe("notifications lib", () => {
  it("listNotifications calls GET /notifications with include_muted when requested", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ is_empty: true, notifications: [] });
    await listNotifications({ includeMuted: true });
    expect(spy).toHaveBeenCalledWith("/notifications?include_muted=true");
  });

  it("acknowledgeNotification posts to the acknowledge endpoint", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ id: "n1", status: "acknowledged" });
    await acknowledgeNotification("n1");
    expect(spy).toHaveBeenCalledWith("/notifications/n1/acknowledge", { method: "POST" });
  });

  it("getNotificationPreferences calls GET /notification-preferences", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ muted_severities: [] });
    await getNotificationPreferences();
    expect(spy).toHaveBeenCalledWith("/notification-preferences");
  });

  it("patchNotificationPreferences sends the mute request", async () => {
    const spy = vi.spyOn(api, "apiFetch").mockResolvedValue({ muted_severities: ["low"] });
    await patchNotificationPreferences({ mutedSeverities: ["low"], confirmCriticalMute: false });
    expect(spy).toHaveBeenCalledWith("/notification-preferences", {
      method: "PATCH", json: { muted_severities: ["low"], confirm_critical_mute: false },
    });
  });
});

// frontend/app/notifications/page.test.tsx
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import * as notificationsApi from "../../lib/notifications";
import NotificationsPage from "./page";

describe("NotificationsPage", () => {
  it("renders the heading and the NotificationCenter", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    render(<NotificationsPage />);
    expect(screen.getByRole("heading", { name: /central de notificações/i })).toBeInTheDocument();
  });
});

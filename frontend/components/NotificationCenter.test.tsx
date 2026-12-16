// frontend/components/NotificationCenter.test.tsx
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import * as notificationsApi from "../lib/notifications";
import { NotificationCenter } from "./NotificationCenter";

afterEach(() => vi.restoreAllMocks());

const CRITICAL = {
  id: "n1", organization_id: "o1", user_id: "u1", type: "integration_down",
  severity: "critical", title: "Integração caiu", body: "...", related_entity_type: null,
  related_entity_id: null, channel: "in_app", status: "sent", acknowledged_at: null,
};

describe("NotificationCenter", () => {
  it("shows an empty state with zero notifications", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    render(<NotificationCenter />);
    expect(await screen.findByText(/nenhuma notificação/i)).toBeInTheDocument();
  });

  it("acknowledging a notification refreshes the list", async () => {
    vi.spyOn(notificationsApi, "listNotifications")
      .mockResolvedValueOnce({ is_empty: false, notifications: [CRITICAL] })
      .mockResolvedValueOnce({ is_empty: false, notifications: [{ ...CRITICAL, status: "acknowledged" }] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    const ackSpy = vi.spyOn(notificationsApi, "acknowledgeNotification").mockResolvedValue({
      ...CRITICAL, status: "acknowledged",
    });
    render(<NotificationCenter />);
    await waitFor(() => expect(screen.getByText("Integração caiu")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Confirmar recebimento" }));
    await waitFor(() => expect(ackSpy).toHaveBeenCalledWith("n1"));
    await waitFor(() => expect(screen.getByText("acknowledged")).toBeInTheDocument());
  });

  it("muting critical without checking the confirm box shows a validation error, never silently fails", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    vi.spyOn(notificationsApi, "patchNotificationPreferences").mockRejectedValue(
      new Error("API request to /notification-preferences failed with 422: muting 'critical' requires confirm_critical_mute=true"));
    render(<NotificationCenter />);
    await waitFor(() => expect(screen.getByLabelText("critical")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText("critical"));
    fireEvent.click(screen.getByRole("button", { name: "Salvar preferências" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/confirm_critical_mute/i);
  });

  it("muting critical with the confirm box checked succeeds", async () => {
    vi.spyOn(notificationsApi, "listNotifications").mockResolvedValue({ is_empty: true, notifications: [] });
    vi.spyOn(notificationsApi, "getNotificationPreferences").mockResolvedValue({ muted_severities: [] });
    const patchSpy = vi.spyOn(notificationsApi, "patchNotificationPreferences").mockResolvedValue({
      muted_severities: ["critical"],
    });
    render(<NotificationCenter />);
    await waitFor(() => expect(screen.getByLabelText("critical")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText("critical"));
    fireEvent.click(screen.getByLabelText(/confirmo que entendo/i));
    fireEvent.click(screen.getByRole("button", { name: "Salvar preferências" }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith({
      mutedSeverities: ["critical"], confirmCriticalMute: true,
    }));
  });
});

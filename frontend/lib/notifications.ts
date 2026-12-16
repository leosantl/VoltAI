// frontend/lib/notifications.ts
import { apiFetch } from "./api";

export interface Notification {
  id: string; organization_id: string; user_id: string; type: string; severity: string;
  title: string; body: string; related_entity_type: string | null;
  related_entity_id: string | null; channel: string; status: string;
  acknowledged_at: string | null;
}

export interface NotificationListResult {
  is_empty: boolean;
  notifications: Notification[];
}

export function listNotifications(opts: { includeMuted?: boolean } = {}): Promise<NotificationListResult> {
  const query = opts.includeMuted ? "?include_muted=true" : "";
  return apiFetch<NotificationListResult>(`/notifications${query}`);
}

export function acknowledgeNotification(id: string): Promise<Notification> {
  return apiFetch<Notification>(`/notifications/${id}/acknowledge`, { method: "POST" });
}

export interface NotificationPreferences {
  muted_severities: string[];
}

export function getNotificationPreferences(): Promise<NotificationPreferences> {
  return apiFetch<NotificationPreferences>("/notification-preferences");
}

export function patchNotificationPreferences(
  opts: { mutedSeverities: string[]; confirmCriticalMute: boolean },
): Promise<NotificationPreferences> {
  return apiFetch<NotificationPreferences>("/notification-preferences", {
    method: "PATCH",
    json: { muted_severities: opts.mutedSeverities, confirm_critical_mute: opts.confirmCriticalMute },
  });
}

// frontend/components/NotificationCenter.tsx
"use client";
import { useEffect, useState } from "react";
import {
  acknowledgeNotification, getNotificationPreferences, listNotifications,
  Notification, patchNotificationPreferences,
} from "../lib/notifications";

const SEVERITIES = ["low", "warning", "critical"];

export function NotificationCenter() {
  const [notifications, setNotifications] = useState<Notification[] | null>(null);
  const [muted, setMuted] = useState<string[]>([]);
  const [confirmCritical, setConfirmCritical] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    const [list, prefs] = await Promise.all([listNotifications(), getNotificationPreferences()]);
    setNotifications(list.notifications);
    setMuted(prefs.muted_severities);
  }

  useEffect(() => { refresh(); }, []);

  async function handleAcknowledge(id: string) {
    await acknowledgeNotification(id);
    await refresh();
  }

  function toggleSeverity(severity: string) {
    setMuted((prev) => prev.includes(severity) ? prev.filter((s) => s !== severity) : [...prev, severity]);
  }

  async function handleSavePreferences() {
    setError(null);
    try {
      await patchNotificationPreferences({ mutedSeverities: muted, confirmCriticalMute: confirmCritical });
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (notifications === null) return <p>Carregando...</p>;

  return (
    <div>
      <h2>Preferências de notificação</h2>
      {error && <p role="alert">{error}</p>}
      {SEVERITIES.map((severity) => (
        <label key={severity}>
          <input type="checkbox" aria-label={severity} checked={muted.includes(severity)}
                 onChange={() => toggleSeverity(severity)} />
          {severity}
        </label>
      ))}
      <label>
        <input type="checkbox" aria-label="confirmo que entendo o risco de silenciar críticas"
               checked={confirmCritical} onChange={(e) => setConfirmCritical(e.target.checked)} />
        Confirmo que entendo o risco de silenciar notificações críticas
      </label>
      <button type="button" onClick={handleSavePreferences}>Salvar preferências</button>

      <h2>Notificações</h2>
      {notifications.length === 0 ? (
        <p>Nenhuma notificação.</p>
      ) : (
        <ul>
          {notifications.map((n) => (
            <li key={n.id}>
              <strong>{n.title}</strong> ({n.severity}) — <span>{n.status}</span>
              {n.status === "escalated" && <span> — escalonada</span>}
              {n.status !== "acknowledged" && (
                <button type="button" onClick={() => handleAcknowledge(n.id)}>
                  Confirmar recebimento
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

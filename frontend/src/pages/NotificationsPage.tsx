import { FormEvent, useCallback, useEffect, useState } from "react";
import { Bell, Plus, Send, Trash2 } from "lucide-react";
import { ApiError, notificationsApi } from "../api/client";
import { EmptyState, ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import type { NotificationChannel, NotificationEvent, NotificationProvider } from "../types/api";
import { formatLocalTime } from "../utils/format";

export function NotificationsPage() {
  const [channels, setChannels] = useState<NotificationChannel[]>([]);
  const [events, setEvents] = useState<NotificationEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [provider, setProvider] = useState<NotificationProvider>("console");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [smtpHost, setSmtpHost] = useState("");
  const [smtpPort, setSmtpPort] = useState(587);
  const [smtpUsername, setSmtpUsername] = useState("");
  const [smtpPassword, setSmtpPassword] = useState("");
  const [saving, setSaving] = useState(false);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [ch, ev] = await Promise.all([
        notificationsApi.listChannels(),
        notificationsApi.listEvents(1, 20),
      ]);
      setChannels(ch);
      setEvents(ev.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load notifications.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!name.trim()) {
      setError("Channel name is required.");
      return;
    }

    setSaving(true);
    try {
      await notificationsApi.createChannel({
        name: name.trim(),
        provider,
        is_enabled: true,
        webhook_url: provider === "slack" || provider === "discord" ? webhookUrl.trim() : undefined,
        recipient_email: provider === "smtp" ? recipientEmail.trim() : undefined,
        smtp_host: provider === "smtp" && smtpHost.trim() ? smtpHost.trim() : undefined,
        smtp_port: provider === "smtp" ? Number(smtpPort) : undefined,
        smtp_username: provider === "smtp" && smtpUsername.trim() ? smtpUsername.trim() : undefined,
        smtp_password: provider === "smtp" && smtpPassword ? smtpPassword : undefined,
      });
      setName("");
      setWebhookUrl("");
      setRecipientEmail("");
      setSmtpPassword("");
      setNotice("Notification channel saved. Secrets are encrypted and masked.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create notification channel.");
    } finally {
      setSaving(false);
    }
  }

  async function handleTest(ch: NotificationChannel) {
    setError(null);
    setNotice(null);
    try {
      await notificationsApi.testChannel(ch.id);
      setNotice(`Test notification queued for ${ch.name}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to queue test notification.");
    }
  }

  async function handleToggle(ch: NotificationChannel) {
    setError(null);
    try {
      await notificationsApi.toggleChannel(ch.id, !ch.is_enabled);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to toggle channel.");
    }
  }

  async function handleDelete(ch: NotificationChannel) {
    setError(null);
    try {
      await notificationsApi.deleteChannel(ch.id);
      setNotice(`Deleted ${ch.name}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete channel.");
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Notifications</h1>
          <p className="subtitle">
            Configure alert channels. Webhook URLs and SMTP passwords are encrypted at rest and never displayed again after saving.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      {notice && <div className="alert-info">{notice}</div>}

      <div className="card" style={{ marginBottom: "1.5rem" }}>
        <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Add Notification Channel</h2>
        <form onSubmit={(e) => void handleCreate(e)}>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="chan-name">Channel name</label>
              <input
                id="chan-name"
                className="input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ops Alerts"
                required
              />
            </div>
            <div className="field">
              <label htmlFor="chan-provider">Provider</label>
              <select
                id="chan-provider"
                className="input"
                value={provider}
                onChange={(e) => setProvider(e.target.value as NotificationProvider)}
              >
                <option value="console">Console / Local Log (No credentials)</option>
                <option value="slack">Slack Incoming Webhook</option>
                <option value="discord">Discord Webhook</option>
                <option value="smtp">Email (SMTP)</option>
              </select>
            </div>
          </div>

          {(provider === "slack" || provider === "discord") && (
            <div className="field">
              <label htmlFor="chan-webhook">Webhook URL</label>
              <input
                id="chan-webhook"
                type="url"
                className="input"
                value={webhookUrl}
                onChange={(e) => setWebhookUrl(e.target.value)}
                placeholder={
                  provider === "slack"
                    ? "https://hooks.slack.com/services/..."
                    : "https://discord.com/api/webhooks/..."
                }
                required
              />
            </div>
          )}

          {provider === "smtp" && (
            <div className="form-grid">
              <div className="field">
                <label htmlFor="chan-email">Recipient email</label>
                <input
                  id="chan-email"
                  type="email"
                  className="input"
                  value={recipientEmail}
                  onChange={(e) => setRecipientEmail(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="chan-smtp-host">SMTP host (optional override)</label>
                <input
                  id="chan-smtp-host"
                  className="input"
                  value={smtpHost}
                  onChange={(e) => setSmtpHost(e.target.value)}
                  placeholder="smtp.example.com"
                />
              </div>
              <div className="field">
                <label htmlFor="chan-smtp-port">SMTP port</label>
                <input
                  id="chan-smtp-port"
                  type="number"
                  className="input"
                  value={smtpPort}
                  onChange={(e) => setSmtpPort(Number(e.target.value))}
                />
              </div>
              <div className="field">
                <label htmlFor="chan-smtp-user">SMTP username</label>
                <input
                  id="chan-smtp-user"
                  className="input"
                  value={smtpUsername}
                  onChange={(e) => setSmtpUsername(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="chan-smtp-pass">SMTP password</label>
                <input
                  id="chan-smtp-pass"
                  type="password"
                  className="input"
                  value={smtpPassword}
                  onChange={(e) => setSmtpPassword(e.target.value)}
                />
              </div>
            </div>
          )}

          <button type="submit" className="btn btn-primary" disabled={saving}>
            <Plus size={15} />
            {saving ? "Saving..." : "Save Channel"}
          </button>
        </form>
      </div>

      {loading ? (
        <LoadingState message="Loading notification channels..." />
      ) : (
        <>
          <div className="card" style={{ marginBottom: "1.5rem" }}>
            <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Configured Channels</h2>
            {channels.length === 0 ? (
              <EmptyState
                title="No notification channels configured"
                description="Add a Console channel for local credential-free demonstrations, or configure Slack, Discord, or SMTP."
              />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Provider</th>
                      <th>Masked Destination</th>
                      <th>State</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {channels.map((ch) => (
                      <tr key={ch.id}>
                        <td style={{ fontWeight: 600 }}>
                          <Bell size={14} style={{ marginRight: 6, verticalAlign: "middle" }} />
                          {ch.name}
                        </td>
                        <td>{ch.provider.toUpperCase()}</td>
                        <td className="mono">{ch.masked_destination}</td>
                        <td>
                          <StatusBadge status={ch.is_enabled ? "up" : "paused"} />
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => void handleTest(ch)}
                              disabled={!ch.is_enabled}
                            >
                              <Send size={13} /> Test
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => void handleToggle(ch)}
                            >
                              {ch.is_enabled ? "Disable" : "Enable"}
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm btn-danger"
                              onClick={() => void handleDelete(ch)}
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="card">
            <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Recent Notification Deliveries</h2>
            {events.length === 0 ? (
              <EmptyState
                title="No notifications sent yet"
                description="Use the Test button above or trigger an incident to observe delivery records."
              />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Status</th>
                      <th>Event</th>
                      <th>Summary</th>
                      <th>Attempts</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {events.map((ev) => (
                      <tr key={ev.id}>
                        <td>
                          <StatusBadge status={ev.status} />
                        </td>
                        <td>{ev.event_type}</td>
                        <td>{ev.payload_summary}</td>
                        <td>{ev.attempts}</td>
                        <td>{formatLocalTime(ev.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

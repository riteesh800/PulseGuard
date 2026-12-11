import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bell, Loader2, Plus, RefreshCw, Send, Trash2 } from "lucide-react";
import { ApiError, notificationsApi } from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  LiveSyncBadge,
  LoadingState,
  NoticeBanner,
  StatusBadge,
  type StatusNotice,
} from "../components/StatusBadge";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import type { NotificationChannel, NotificationEvent, NotificationProvider } from "../types/api";
import { formatLocalTime } from "../utils/format";
import { formatNotificationEventNotice, reconcileQueuedWatches } from "../utils/statusNotices";

interface PendingNotificationWatch {
  eventId: string;
  channelId: string;
  channelName: string;
  startedAt: number;
}

export function NotificationsPage() {
  const [channels, setChannels] = useState<NotificationChannel[]>([]);
  const [events, setEvents] = useState<NotificationEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<StatusNotice | null>(null);

  const [startingChannelId, setStartingChannelId] = useState<string | null>(null);
  const [pendingTests, setPendingTests] = useState<Record<string, PendingNotificationWatch>>({});
  const pendingTestsRef = useRef<Record<string, PendingNotificationWatch>>({});
  const requestSeqRef = useRef(0);
  const mountedRef = useRef(true);

  const [name, setName] = useState("");
  const [provider, setProvider] = useState<NotificationProvider>("console");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [smtpHost, setSmtpHost] = useState("");
  const [smtpPort, setSmtpPort] = useState(587);
  const [smtpUsername, setSmtpUsername] = useState("");
  const [smtpPassword, setSmtpPassword] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const updatePendingTests = useCallback(
    (
      updater: (
        prev: Record<string, PendingNotificationWatch>
      ) => Record<string, PendingNotificationWatch>
    ) => {
      const next = updater(pendingTestsRef.current);
      pendingTestsRef.current = next;
      if (mountedRef.current) {
        setPendingTests(next);
      }
    },
    []
  );

  const loadAll = useCallback(async (background = false) => {
    const seq = ++requestSeqRef.current;
    if (background) {
      setRefreshing(true);
    } else {
      setError(null);
    }

    try {
      const [ch, ev] = await Promise.all([
        notificationsApi.listChannels(),
        notificationsApi.listEvents(1, 20),
      ]);
      if (!mountedRef.current || seq !== requestSeqRef.current) return;

      const {
        nextWatches,
        changed,
        notice: completedNotice,
      } = reconcileQueuedWatches(pendingTestsRef.current, ev.items, {
        formatResult: (updated, watch) => formatNotificationEventNotice(updated, watch.channelName),
        formatTimeout: (watch) => ({
          tone: "warn",
          message: `Test notification for ${watch.channelName} is still queued in the background worker. Auto-refresh remains active.`,
        }),
      });

      if (changed) {
        pendingTestsRef.current = nextWatches;
        setPendingTests(nextWatches);
      }

      setChannels(ch);
      setEvents(ev.items);
      setError(null);
      if (completedNotice) {
        setNotice(completedNotice);
      }
    } catch (err) {
      if (!mountedRef.current || seq !== requestSeqRef.current) return;
      setError(err instanceof ApiError ? err.message : "Failed to load notifications.");
    } finally {
      if (mountedRef.current && seq === requestSeqRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadAll(false);
  }, [loadAll]);

  const testingChannelIds = useMemo(() => {
    const ids = new Set<string>();
    for (const watch of Object.values(pendingTests)) {
      ids.add(watch.channelId);
    }
    if (startingChannelId) {
      ids.add(startingChannelId);
    }
    return ids;
  }, [pendingTests, startingChannelId]);

  const hasPendingTests = Object.keys(pendingTests).length > 0;
  const hasQueuedEvents = events.some((ev) => ev.status.toLowerCase() === "queued");
  const pollInterval = hasPendingTests ? 1000 : hasQueuedEvents ? 2000 : 10000;

  useAutoRefresh(() => loadAll(true), pollInterval, !loading);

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
      setNotice({
        tone: "success",
        message: "Notification channel saved. Secrets are encrypted and masked.",
      });
      await loadAll(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create notification channel.");
    } finally {
      setSaving(false);
    }
  }

  async function handleTest(ch: NotificationChannel) {
    setError(null);
    setStartingChannelId(ch.id);
    setNotice({
      tone: "info",
      inProgress: true,
      message: `Sending test notification to ${ch.name} — waiting for delivery result...`,
    });
    try {
      const event = await notificationsApi.testChannel(ch.id);
      if (event.status.toLowerCase() === "queued") {
        updatePendingTests((prev) => ({
          ...prev,
          [event.id]: {
            eventId: event.id,
            channelId: ch.id,
            channelName: ch.name,
            startedAt: Date.now(),
          },
        }));
      } else {
        setNotice(formatNotificationEventNotice(event, ch.name));
      }
      await loadAll(true);
    } catch (err) {
      setNotice(null);
      setError(err instanceof ApiError ? err.message : "Failed to queue test notification.");
    } finally {
      if (mountedRef.current) {
        setStartingChannelId((prev) => (prev === ch.id ? null : prev));
      }
    }
  }

  async function handleToggle(ch: NotificationChannel) {
    setError(null);
    try {
      await notificationsApi.toggleChannel(ch.id, !ch.is_enabled);
      setNotice({
        tone: "info",
        message: `${ch.name} ${ch.is_enabled ? "disabled" : "enabled"}.`,
      });
      await loadAll(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to toggle channel.");
    }
  }

  async function handleDelete(ch: NotificationChannel) {
    setError(null);
    updatePendingTests((prev) => {
      let changed = false;
      const next: Record<string, PendingNotificationWatch> = {};
      for (const [id, watch] of Object.entries(prev)) {
        if (watch.channelId === ch.id) {
          changed = true;
        } else {
          next[id] = watch;
        }
      }
      return changed ? next : prev;
    });
    try {
      await notificationsApi.deleteChannel(ch.id);
      setNotice({ tone: "info", message: `Deleted ${ch.name}.` });
      await loadAll(true);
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
            Configure alert channels. Webhook URLs and SMTP passwords are encrypted at rest and
            never displayed again after saving.
          </p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
          <LiveSyncBadge
            active={hasPendingTests || hasQueuedEvents || refreshing}
            label={hasPendingTests || hasQueuedEvents ? "Delivering alerts..." : "Auto-refreshing"}
          />
          <button
            type="button"
            className="btn"
            disabled={refreshing}
            onClick={() => void loadAll(true)}
          >
            <RefreshCw size={15} className={refreshing ? "spin" : ""} />
            Refresh
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />
      <NoticeBanner notice={notice} />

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
                    {channels.map((ch) => {
                      const isTesting = testingChannelIds.has(ch.id);
                      return (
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
                                disabled={!ch.is_enabled || isTesting}
                              >
                                {isTesting ? (
                                  <Loader2 size={13} className="spin" />
                                ) : (
                                  <Send size={13} />
                                )}
                                {isTesting ? "Testing..." : "Test"}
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
                      );
                    })}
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
                      <th>Detail</th>
                      <th>Attempts</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {events.map((ev) => {
                      const statusLower = ev.status.toLowerCase();
                      const detailText =
                        statusLower === "queued"
                          ? "Queued for delivery..."
                          : ev.error_message
                            ? ev.error_message
                            : ev.sent_at
                              ? `Delivered at ${formatLocalTime(ev.sent_at)}`
                              : "Delivered";

                      return (
                        <tr key={ev.id}>
                          <td>
                            <StatusBadge status={ev.status} />
                          </td>
                          <td>{ev.event_type}</td>
                          <td>{ev.payload_summary}</td>
                          <td
                            style={{
                              color: statusLower === "failed" ? "#fda4af" : "var(--text-secondary)",
                            }}
                          >
                            {detailText}
                          </td>
                          <td>{ev.attempts}</td>
                          <td>{formatLocalTime(ev.created_at)}</td>
                        </tr>
                      );
                    })}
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

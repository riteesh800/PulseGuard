import { FormEvent, useCallback, useEffect, useState } from "react";
import { Plus, ShieldCheck, Trash2, Zap } from "lucide-react";
import { ApiError, monitorsApi, remediationsApi } from "../api/client";
import { EmptyState, ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import type { Monitor, RemediationConfig, RemediationEvent } from "../types/api";
import { formatLocalTime } from "../utils/format";

export function RemediationPage() {
  const [configs, setConfigs] = useState<RemediationConfig[]>([]);
  const [events, setEvents] = useState<RemediationEvent[]>([]);
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [monitorId, setMonitorId] = useState("");
  const [name, setName] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [hmacSecret, setHmacSecret] = useState("");
  const [cooldownSeconds, setCooldownSeconds] = useState(300);
  const [maxActionsPerHour, setMaxActionsPerHour] = useState(6);
  const [saving, setSaving] = useState(false);

  const [confirmTarget, setConfirmTarget] = useState<RemediationConfig | null>(null);
  const [confirmChecked, setConfirmChecked] = useState(false);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [cfgs, evs, mons] = await Promise.all([
        remediationsApi.list(),
        remediationsApi.listEvents(1, 20),
        monitorsApi.list({ page: 1, page_size: 100 }),
      ]);
      setConfigs(cfgs);
      setEvents(evs.items);
      setMonitors(mons.items);
      if (mons.items.length > 0 && !monitorId) {
        setMonitorId(mons.items[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load remediation data.");
    } finally {
      setLoading(false);
    }
  }, [monitorId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!monitorId || !name.trim() || !webhookUrl.trim() || hmacSecret.length < 16) {
      setError("Monitor, name, webhook URL, and an HMAC secret (>= 16 chars) are required.");
      return;
    }

    setSaving(true);
    try {
      await remediationsApi.create({
        monitor_id: monitorId,
        name: name.trim(),
        webhook_url: webhookUrl.trim(),
        hmac_secret: hmacSecret,
        cooldown_seconds: Number(cooldownSeconds),
        max_actions_per_hour: Number(maxActionsPerHour),
        timeout_seconds: 5,
      });
      setName("");
      setWebhookUrl("");
      setHmacSecret("");
      setNotice("Remediation created in disabled state. Confirm and enable it explicitly below.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save remediation config.");
    } finally {
      setSaving(false);
    }
  }

  async function handleConfirmEnable() {
    if (!confirmTarget || !confirmChecked) return;
    setError(null);
    try {
      await remediationsApi.enable(confirmTarget.id, true);
      setConfirmTarget(null);
      setConfirmChecked(false);
      setNotice("Automated HMAC remediation enabled.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to enable remediation.");
    }
  }

  async function handleDisable(cfg: RemediationConfig) {
    setError(null);
    try {
      await remediationsApi.disable(cfg.id);
      setNotice(`Disabled ${cfg.name}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to disable remediation.");
    }
  }

  async function handleTest(cfg: RemediationConfig) {
    setError(null);
    setNotice(null);
    try {
      await remediationsApi.test(cfg.id);
      setNotice(`Queued signed test remediation webhook for ${cfg.name}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to trigger test remediation.");
    }
  }

  async function handleDelete(cfg: RemediationConfig) {
    setError(null);
    try {
      await remediationsApi.remove(cfg.id);
      setNotice(`Deleted ${cfg.name}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete remediation config.");
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Safe Remediation / Self-Healing</h1>
          <p className="subtitle">
            Bounded, HMAC-SHA256 signed webhook remediation with cooldowns and hourly action budgets
          </p>
        </div>
      </div>

      <div className="alert-warn">
        <strong>Security Boundary:</strong> PulseGuard never executes shell commands or restarts
        third-party servers directly. Actual recovery requires an HTTP endpoint controlled and
        authorized by you (such as the bundled isolated <span className="mono">demo-target</span>{" "}
        <span className="mono">/remediate</span> endpoint).
      </div>

      <ErrorBanner message={error} />
      {notice && <div className="alert-info">{notice}</div>}

      <div className="card" style={{ marginBottom: "1.5rem" }}>
        <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Configure Remediation Webhook</h2>
        {monitors.length === 0 ? (
          <p className="subtitle">Create at least one monitor first before attaching a remediation webhook.</p>
        ) : (
          <form onSubmit={(e) => void handleCreate(e)}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="rem-monitor">Target monitor</label>
                <select
                  id="rem-monitor"
                  className="input"
                  value={monitorId}
                  onChange={(e) => setMonitorId(e.target.value)}
                >
                  {monitors.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="rem-name">Action name</label>
                <input
                  id="rem-name"
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Demo Target Recovery Webhook"
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="rem-url">Signed webhook URL</label>
                <input
                  id="rem-url"
                  type="url"
                  className="input"
                  value={webhookUrl}
                  onChange={(e) => setWebhookUrl(e.target.value)}
                  placeholder="http://demo-target:8090/remediate"
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="rem-secret">HMAC signing secret (min 16 chars)</label>
                <input
                  id="rem-secret"
                  type="password"
                  className="input"
                  value={hmacSecret}
                  onChange={(e) => setHmacSecret(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="rem-cooldown">Cooldown (seconds)</label>
                <input
                  id="rem-cooldown"
                  type="number"
                  min={30}
                  max={86400}
                  className="input"
                  value={cooldownSeconds}
                  onChange={(e) => setCooldownSeconds(Number(e.target.value))}
                />
              </div>
              <div className="field">
                <label htmlFor="rem-budget">Max actions per hour</label>
                <input
                  id="rem-budget"
                  type="number"
                  min={1}
                  max={60}
                  className="input"
                  value={maxActionsPerHour}
                  onChange={(e) => setMaxActionsPerHour(Number(e.target.value))}
                />
              </div>
            </div>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              <Plus size={15} />
              {saving ? "Saving..." : "Save (Disabled by Default)"}
            </button>
          </form>
        )}
      </div>

      {loading ? (
        <LoadingState message="Loading remediation configurations..." />
      ) : (
        <>
          <div className="card" style={{ marginBottom: "1.5rem" }}>
            <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Configured Remediations</h2>
            {configs.length === 0 ? (
              <EmptyState
                title="No remediation webhooks configured"
                description="Remediation actions are disabled by default and require explicit confirmation before triggering."
              />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Monitor</th>
                      <th>Masked Webhook</th>
                      <th>Limits</th>
                      <th>State</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {configs.map((cfg) => (
                      <tr key={cfg.id}>
                        <td style={{ fontWeight: 600 }}>{cfg.name}</td>
                        <td>{cfg.monitor_name ?? cfg.monitor_id}</td>
                        <td className="mono">{cfg.masked_webhook_url}</td>
                        <td>
                          {cfg.cooldown_seconds}s cooldown · {cfg.max_actions_per_hour}/hr max
                        </td>
                        <td>
                          <StatusBadge status={cfg.is_enabled ? "up" : "paused"} />
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                            {cfg.is_enabled ? (
                              <button
                                type="button"
                                className="btn btn-sm"
                                onClick={() => void handleDisable(cfg)}
                              >
                                Disable
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn btn-sm btn-primary"
                                onClick={() => {
                                  setConfirmTarget(cfg);
                                  setConfirmChecked(false);
                                }}
                              >
                                <ShieldCheck size={13} /> Enable
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => void handleTest(cfg)}
                            >
                              <Zap size={13} /> Test
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm btn-danger"
                              onClick={() => void handleDelete(cfg)}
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
            <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Remediation Action Audit History</h2>
            {events.length === 0 ? (
              <EmptyState
                title="No remediation attempts recorded"
                description="Triggered, cooldown-skipped, rate-limited, and test remediation attempts are audited here."
              />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Status</th>
                      <th>HTTP Code</th>
                      <th>Attempts</th>
                      <th>Reason</th>
                      <th>Response Summary</th>
                      <th>Timestamp</th>
                    </tr>
                  </thead>
                  <tbody>
                    {events.map((ev) => (
                      <tr key={ev.id}>
                        <td>
                          <StatusBadge status={ev.status} />
                        </td>
                        <td>{ev.http_status_code ?? "—"}</td>
                        <td>{ev.attempts}</td>
                        <td>{ev.trigger_reason}</td>
                        <td style={{ color: "var(--text-secondary)" }}>
                          {ev.response_summary ?? "Pending"}
                        </td>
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

      {confirmTarget && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Confirm remediation activation"
        >
          <div className="modal-card">
            <h2 style={{ marginTop: 0 }}>Confirm Automated Remediation</h2>
            <p>
              Enabling <strong>{confirmTarget.name}</strong> allows PulseGuard workers to send
              HMAC-SHA256 signed POST requests to{" "}
              <span className="mono">{confirmTarget.masked_webhook_url}</span> whenever an outage
              incident opens.
            </p>
            <label
              style={{
                display: "flex",
                gap: "0.6rem",
                alignItems: "flex-start",
                marginBottom: "1.25rem",
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={confirmChecked}
                onChange={(e) => setConfirmChecked(e.target.checked)}
              />
              <span>
                I confirm that I control this destination endpoint, have configured HMAC signature
                verification, and understand automated triggers are subject to cooldown and hourly
                action budgets.
              </span>
            </label>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.65rem" }}>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setConfirmTarget(null);
                  setConfirmChecked(false);
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!confirmChecked}
                onClick={() => void handleConfirmEnable()}
              >
                Confirm &amp; Enable Remediation
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

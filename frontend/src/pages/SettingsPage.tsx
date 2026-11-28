import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, auditApi, authApi } from "../api/client";
import { ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/auth-context";
import type { AuditLog } from "../types/api";
import { formatLocalTime } from "../utils/format";

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [defaultInterval, setDefaultInterval] = useState(
    user?.default_check_interval_seconds ?? 60
  );
  const [defaultTimeout, setDefaultTimeout] = useState(user?.default_timeout_seconds ?? 5);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLoading, setAuditLoading] = useState(true);

  const loadAudit = useCallback(async () => {
    try {
      const res = await auditApi.list(1, 15);
      setAuditLogs(res.items);
    } catch {
      // Non-blocking audit display
    } finally {
      setAuditLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setDefaultInterval(user.default_check_interval_seconds);
      setDefaultTimeout(user.default_timeout_seconds);
    }
    void loadAudit();
  }, [loadAudit, user]);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      await authApi.updateMe({
        full_name: fullName.trim(),
        default_check_interval_seconds: Number(defaultInterval),
        default_timeout_seconds: Number(defaultTimeout),
      });
      await refreshUser();
      setNotice("Account settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Settings</h1>
          <p className="subtitle">Account profile, monitoring defaults, and security audit trail</p>
        </div>
      </div>

      <ErrorBanner message={error} />
      {notice && <div className="alert-info">{notice}</div>}

      <div className="card" style={{ marginBottom: "1.5rem" }}>
        <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Profile &amp; Monitoring Defaults</h2>
        <form onSubmit={(e) => void handleSave(e)}>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="set-email">Account email</label>
              <input id="set-email" className="input" value={user?.email ?? ""} disabled />
            </div>
            <div className="field">
              <label htmlFor="set-name">Full name</label>
              <input
                id="set-name"
                className="input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="set-interval">Default check interval (seconds)</label>
              <input
                id="set-interval"
                type="number"
                min={10}
                max={86400}
                className="input"
                value={defaultInterval}
                onChange={(e) => setDefaultInterval(Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="set-timeout">Default probe timeout (seconds)</label>
              <input
                id="set-timeout"
                type="number"
                min={1}
                max={30}
                className="input"
                value={defaultTimeout}
                onChange={(e) => setDefaultTimeout(Number(e.target.value))}
              />
            </div>
          </div>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </form>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Recent Security Audit Log</h2>
        {auditLoading ? (
          <LoadingState message="Loading audit trail..." />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Action</th>
                  <th>Outcome</th>
                  <th>Resource</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.map((log) => (
                  <tr key={log.id}>
                    <td className="mono">{log.action}</td>
                    <td>
                      <StatusBadge
                        status={log.outcome === "success" ? "up" : "down"}
                      />
                    </td>
                    <td>
                      {log.resource_type}{" "}
                      {log.resource_id ? (
                        <span className="mono">{log.resource_id.slice(0, 8)}</span>
                      ) : null}
                    </td>
                    <td>{formatLocalTime(log.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

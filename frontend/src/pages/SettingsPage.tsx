import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { ApiError, auditApi, authApi } from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  LiveSyncBadge,
  LoadingState,
  NoticeBanner,
  StatusBadge,
  type StatusNotice,
} from "../components/StatusBadge";
import { useAuth } from "../context/auth-context";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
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
  const [notice, setNotice] = useState<StatusNotice | null>(null);

  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLoading, setAuditLoading] = useState(true);
  const [auditRefreshing, setAuditRefreshing] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadAudit = useCallback(async (background = false) => {
    if (background) {
      setAuditRefreshing(true);
    } else {
      setAuditError(null);
    }
    try {
      const res = await auditApi.list(1, 15);
      if (!mountedRef.current) return;
      setAuditLogs(res.items);
      setAuditError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      setAuditError(err instanceof ApiError ? err.message : "Failed to load audit log.");
    } finally {
      if (mountedRef.current) {
        setAuditLoading(false);
        setAuditRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setDefaultInterval(user.default_check_interval_seconds);
      setDefaultTimeout(user.default_timeout_seconds);
    }
  }, [user]);

  useEffect(() => {
    void loadAudit(false);
  }, [loadAudit]);

  useAutoRefresh(() => loadAudit(true), 10000, !auditLoading);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice({ tone: "info", inProgress: true, message: "Saving account settings..." });
    setSaving(true);
    try {
      await authApi.updateMe({
        full_name: fullName.trim(),
        default_check_interval_seconds: Number(defaultInterval),
        default_timeout_seconds: Number(defaultTimeout),
      });
      await refreshUser();
      await loadAudit(true);
      setNotice({ tone: "success", message: "Account settings saved." });
    } catch (err) {
      setNotice(null);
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
        <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
          <LiveSyncBadge active={auditRefreshing} label="Auto-refreshing" />
          <button
            type="button"
            className="btn"
            disabled={auditRefreshing}
            onClick={() => void loadAudit(true)}
          >
            <RefreshCw size={15} className={auditRefreshing ? "spin" : ""} />
            Refresh
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />
      <NoticeBanner notice={notice} />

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
        <ErrorBanner message={auditError} />
        {auditLoading ? (
          <LoadingState message="Loading audit trail..." />
        ) : auditLogs.length === 0 ? (
          <EmptyState
            title="No audit entries recorded"
            description="Authentication, monitor, notification, and remediation security events will appear here automatically."
          />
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
                      <StatusBadge status={log.outcome === "success" ? "up" : "down"} />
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

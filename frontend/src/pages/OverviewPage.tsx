import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { ApiError, monitorsApi } from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  LiveSyncBadge,
  LoadingState,
  StatusBadge,
} from "../components/StatusBadge";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import type { DashboardOverview } from "../types/api";
import { formatLocalTime } from "../utils/format";

export function OverviewPage() {
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = useCallback(async (background = false) => {
    if (background) {
      setRefreshing(true);
    } else {
      setError(null);
    }
    try {
      const overview = await monitorsApi.overview();
      if (!mountedRef.current) return;
      setData(overview);
      setError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      setError(err instanceof ApiError ? err.message : "Failed to load overview metrics.");
    } finally {
      if (mountedRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  const hasPendingMonitors = Boolean(data && data.pending_monitors > 0);
  useAutoRefresh(() => load(true), hasPendingMonitors ? 2000 : 10000, !loading);

  if (loading) {
    return <LoadingState message="Loading dashboard overview..." />;
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Overview</h1>
          <p className="subtitle">Live health status derived strictly from persisted check data</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
          <LiveSyncBadge
            active={hasPendingMonitors || refreshing}
            label={hasPendingMonitors ? "Checking pending monitors..." : "Auto-refreshing"}
          />
          <button
            type="button"
            className="btn"
            disabled={refreshing}
            onClick={() => void load(true)}
          >
            <RefreshCw size={15} className={refreshing ? "spin" : ""} />
            Refresh
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />

      {data && (
        <>
          <div className="card-grid">
            <div className="card">
              <div className="stat-label">Total Monitors</div>
              <div className="stat-value">{data.total_monitors}</div>
            </div>
            <div className="card">
              <div className="stat-label">Up</div>
              <div className="stat-value" style={{ color: "var(--success)" }}>
                {data.up_monitors}
              </div>
            </div>
            <div className="card">
              <div className="stat-label">Down</div>
              <div className="stat-value" style={{ color: "var(--danger)" }}>
                {data.down_monitors}
              </div>
            </div>
            <div className="card">
              <div className="stat-label">Degraded</div>
              <div className="stat-value" style={{ color: "var(--warning)" }}>
                {data.degraded_monitors}
              </div>
            </div>
            <div className="card">
              <div className="stat-label">Paused</div>
              <div className="stat-value" style={{ color: "var(--muted)" }}>
                {data.paused_monitors}
              </div>
            </div>
            {data.pending_monitors > 0 && (
              <div className="card">
                <div className="stat-label">Pending</div>
                <div className="stat-value" style={{ color: "var(--accent)" }}>
                  {data.pending_monitors}
                </div>
              </div>
            )}
            <div className="card">
              <div className="stat-label">Open Incidents</div>
              <div className="stat-value" style={{ color: "var(--danger)" }}>
                {data.open_incidents}
              </div>
            </div>
          </div>

          <div className="card">
            <div className="page-header" style={{ marginBottom: "0.75rem" }}>
              <h2 style={{ margin: 0, fontSize: "1.1rem" }}>Recent Check Activity</h2>
              <Link to="/monitors">Manage monitors</Link>
            </div>

            {data.recent_checks.length === 0 ? (
              <EmptyState
                title="No checks recorded yet"
                description="Add an HTTP/HTTPS monitor or wait for the scheduler and worker to execute your first check."
                action={
                  <Link className="btn btn-primary" to="/monitors">
                    Add a monitor
                  </Link>
                }
              />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Monitor</th>
                      <th>Outcome</th>
                      <th>HTTP Status</th>
                      <th>Latency</th>
                      <th>Checked At</th>
                      <th>Detail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_checks.map((chk) => (
                      <tr key={chk.id}>
                        <td>
                          <Link to={`/monitors/${chk.monitor_id}`} className="mono">
                            {chk.monitor_id.slice(0, 8)}…
                          </Link>
                        </td>
                        <td>
                          <StatusBadge
                            status={chk.success ? (chk.is_degraded ? "degraded" : "up") : "down"}
                          />
                        </td>
                        <td>{chk.status_code ?? "—"}</td>
                        <td>
                          {chk.response_time_ms !== null
                            ? `${Math.round(chk.response_time_ms)} ms`
                            : "—"}
                        </td>
                        <td>{formatLocalTime(chk.checked_at)}</td>
                        <td style={{ color: "var(--text-secondary)" }}>
                          {chk.error_detail ?? "OK"}
                        </td>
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

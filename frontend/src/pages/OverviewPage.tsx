import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { ApiError, monitorsApi } from "../api/client";
import { EmptyState, ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import type { DashboardOverview } from "../types/api";
import { formatLocalTime } from "../utils/format";

export function OverviewPage() {
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const overview = await monitorsApi.overview();
      setData(overview);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load overview metrics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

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
        <button type="button" className="btn" onClick={() => void load()}>
          <RefreshCw size={15} />
          Refresh
        </button>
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
                            status={
                              chk.success ? (chk.is_degraded ? "degraded" : "up") : "down"
                            }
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

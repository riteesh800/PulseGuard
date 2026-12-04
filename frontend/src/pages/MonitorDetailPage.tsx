import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Pause, Play, RefreshCw, Zap } from "lucide-react";
import { ApiError, monitorsApi } from "../api/client";
import { ResponseTimeChart } from "../components/ResponseTimeChart";
import { EmptyState, ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import type {
  Incident,
  Monitor,
  MonitorCheck,
  MonitorRisk,
  MonitorUptimeSummary,
} from "../types/api";
import { formatDuration, formatLocalTime } from "../utils/format";

export function MonitorDetailPage() {
  const { monitorId } = useParams<{ monitorId: string }>();
  const [monitor, setMonitor] = useState<Monitor | null>(null);
  const [summary, setSummary] = useState<MonitorUptimeSummary | null>(null);
  const [checks, setChecks] = useState<MonitorCheck[]>([]);
  const [checksPage, setChecksPage] = useState(1);
  const [checksTotalPages, setChecksTotalPages] = useState(0);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [risk, setRisk] = useState<MonitorRisk | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!monitorId) return;
    setError(null);
    try {
      const [m, s, c, inc, rk] = await Promise.all([
        monitorsApi.get(monitorId),
        monitorsApi.summary(monitorId),
        monitorsApi.checks(monitorId, checksPage, 25),
        monitorsApi.incidents(monitorId, 1, 15),
        monitorsApi.risk(monitorId).catch(() => null),
      ]);
      setMonitor(m);
      setSummary(s);
      setChecks(c.items);
      setChecksTotalPages(c.total_pages);
      setIncidents(inc.items);
      setRisk(rk);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load monitor details.");
    } finally {
      setLoading(false);
    }
  }, [checksPage, monitorId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function togglePause() {
    if (!monitor) return;
    try {
      if (monitor.is_paused) {
        await monitorsApi.resume(monitor.id);
        setNotice("Monitor resumed.");
      } else {
        await monitorsApi.pause(monitor.id);
        setNotice("Monitor paused.");
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update monitor.");
    }
  }

  async function triggerCheck() {
    if (!monitor) return;
    try {
      const res = await monitorsApi.triggerCheck(monitor.id);
      setNotice(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to queue check.");
    }
  }

  if (loading) return <LoadingState message="Loading monitor details..." />;
  if (!monitor) {
    return (
      <div>
        <ErrorBanner message={error ?? "Monitor not found."} />
        <Link to="/monitors" className="btn">
          <ArrowLeft size={15} /> Back to Monitors
        </Link>
      </div>
    );
  }

  return (
    <div>
      <div style={{ marginBottom: "0.75rem" }}>
        <Link to="/monitors" style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
          <ArrowLeft size={15} /> Back to Monitors
        </Link>
      </div>

      <div className="page-header">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <h1 style={{ margin: 0 }}>{monitor.name}</h1>
            <StatusBadge status={monitor.status} />
          </div>
          <p className="subtitle mono">
            {monitor.method} {monitor.url} · every {monitor.interval_seconds}s
          </p>
        </div>

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <button type="button" className="btn" onClick={() => void togglePause()}>
            {monitor.is_paused ? <Play size={15} /> : <Pause size={15} />}
            {monitor.is_paused ? "Resume" : "Pause"}
          </button>
          {!monitor.is_paused && (
            <button type="button" className="btn btn-primary" onClick={() => void triggerCheck()}>
              <Zap size={15} /> Run Check Now
            </button>
          )}
          <button type="button" className="btn" onClick={() => void loadAll()}>
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />
      {notice && <div className="alert-info">{notice}</div>}

      <div className="card-grid">
        <div className="card">
          <div className="stat-label">Measured Uptime</div>
          <div className="stat-value">
            {summary?.uptime_percentage !== null && summary?.uptime_percentage !== undefined
              ? `${summary.uptime_percentage}%`
              : "—"}
          </div>
        </div>
        <div className="card">
          <div className="stat-label">Avg Latency</div>
          <div className="stat-value">
            {summary?.avg_response_time_ms !== null && summary?.avg_response_time_ms !== undefined
              ? `${summary.avg_response_time_ms} ms`
              : "—"}
          </div>
        </div>
        <div className="card">
          <div className="stat-label">P95 Latency</div>
          <div className="stat-value">
            {summary?.p95_response_time_ms !== null && summary?.p95_response_time_ms !== undefined
              ? `${summary.p95_response_time_ms} ms`
              : "—"}
          </div>
        </div>
        <div className="card">
          <div className="stat-label">Total Recorded Checks</div>
          <div className="stat-value">{summary?.total_checks ?? 0}</div>
        </div>
        <div className="card">
          <div className="stat-label">Next Scheduled Check</div>
          <div style={{ fontWeight: 600, marginTop: "0.45rem" }}>
            {monitor.is_paused ? "Paused" : formatLocalTime(monitor.next_check_at)}
          </div>
        </div>
      </div>

      <ResponseTimeChart checks={checks} latencyThresholdMs={monitor.latency_threshold_ms} />

      {risk && (
        <div className="card" style={{ marginBottom: "1.5rem" }}>
          <div className="page-header" style={{ marginBottom: "0.75rem" }}>
            <div>
              <h2 style={{ margin: 0, fontSize: "1.05rem" }}>
                ML Anomaly &amp; Outage Risk Assessment
              </h2>
              <p className="subtitle">
                Model v{risk.model_version} · evaluated last {risk.evaluated_checks} check(s)
              </p>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
              <span style={{ fontWeight: 700, fontSize: "1.1rem" }}>
                {Math.round(risk.risk_score * 100)}% risk
              </span>
              <StatusBadge status={risk.risk_level} />
            </div>
          </div>
          <p style={{ margin: "0 0 0.65rem", color: "var(--text-secondary)" }}>
            <strong>Recommended Action:</strong> {risk.recommended_action}
          </p>
          <ul style={{ margin: 0, paddingLeft: "1.2rem", color: "var(--text-secondary)" }}>
            {risk.contributing_factors.map((factor) => (
              <li key={factor}>{factor}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="card" style={{ marginBottom: "1.5rem" }}>
        <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Incident Timeline</h2>
        {incidents.length === 0 ? (
          <EmptyState
            title="No incidents recorded"
            description="No outages have met the configured consecutive-failure threshold for this monitor."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>State</th>
                  <th>Trigger Condition</th>
                  <th>Started At</th>
                  <th>Resolved At</th>
                  <th>Duration</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => (
                  <tr key={inc.id}>
                    <td>
                      <StatusBadge status={inc.status} />
                    </td>
                    <td>{inc.trigger_condition}</td>
                    <td>{formatLocalTime(inc.started_at)}</td>
                    <td>{inc.resolved_at ? formatLocalTime(inc.resolved_at) : "Ongoing"}</td>
                    <td>{formatDuration(inc.duration_seconds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Recent Check History</h2>
        {checks.length === 0 ? (
          <EmptyState
            title="No checks executed yet"
            description="Checks will appear here once the worker completes its first probe."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Checked At</th>
                  <th>Outcome</th>
                  <th>HTTP Status</th>
                  <th>Response Time</th>
                  <th>Size</th>
                  <th>Diagnostic</th>
                </tr>
              </thead>
              <tbody>
                {checks.map((chk) => (
                  <tr key={chk.id}>
                    <td>{formatLocalTime(chk.checked_at)}</td>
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
                    <td>
                      {chk.response_size_bytes !== null ? `${chk.response_size_bytes} B` : "—"}
                    </td>
                    <td style={{ color: "var(--text-secondary)" }}>
                      {chk.error_detail ?? "OK"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            {checksTotalPages > 1 && (
              <div className="pagination">
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={checksPage <= 1}
                  onClick={() => setChecksPage((p) => p - 1)}
                >
                  Previous
                </button>
                <span className="subtitle">
                  Page {checksPage} of {checksTotalPages}
                </span>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={checksPage >= checksTotalPages}
                  onClick={() => setChecksPage((p) => p + 1)}
                >
                  Next
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

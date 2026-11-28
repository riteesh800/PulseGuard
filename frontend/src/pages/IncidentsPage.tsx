import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, incidentsApi } from "../api/client";
import { EmptyState, ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import type { Incident } from "../types/api";
import { formatDuration, formatLocalTime } from "../utils/format";

export function IncidentsPage() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const res = await incidentsApi.list({
        status: statusFilter || undefined,
        page,
        page_size: 20,
      });
      setIncidents(res.items);
      setTotalPages(res.total_pages);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load incidents.");
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Incidents</h1>
          <p className="subtitle">Outage detection and automated recovery events</p>
        </div>
        <select
          aria-label="Filter incidents by status"
          className="input"
          style={{ maxWidth: 180 }}
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All incidents</option>
          <option value="open">Open only</option>
          <option value="resolved">Resolved only</option>
        </select>
      </div>

      <ErrorBanner message={error} />

      {loading ? (
        <LoadingState message="Loading incidents..." />
      ) : incidents.length === 0 ? (
        <EmptyState
          title="No incidents recorded"
          description="PulseGuard opens an incident only after a monitor hits its configured consecutive failure threshold."
        />
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Status</th>
                <th>Monitor</th>
                <th>Trigger Condition</th>
                <th>Failures</th>
                <th>Started</th>
                <th>Resolved</th>
                <th>Duration</th>
              </tr>
            </thead>
            <tbody>
              {incidents.map((inc) => (
                <tr key={inc.id}>
                  <td>
                    <StatusBadge status={inc.status} />
                  </td>
                  <td>
                    <Link to={`/monitors/${inc.monitor_id}`}>
                      {inc.monitor_name ?? inc.monitor_id}
                    </Link>
                  </td>
                  <td>{inc.trigger_condition}</td>
                  <td>{inc.failure_count}</td>
                  <td>{formatLocalTime(inc.started_at)}</td>
                  <td>{inc.resolved_at ? formatLocalTime(inc.resolved_at) : "Ongoing"}</td>
                  <td>{formatDuration(inc.duration_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {totalPages > 1 && (
            <div className="pagination">
              <button
                type="button"
                className="btn btn-sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </button>
              <span className="subtitle">
                Page {page} of {totalPages}
              </span>
              <button
                type="button"
                className="btn btn-sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

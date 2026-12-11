import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { ApiError, incidentsApi } from "../api/client";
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
import type { Incident } from "../types/api";
import { formatDuration, formatLocalTime } from "../utils/format";

export function IncidentsPage() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<StatusNotice | null>(null);

  const prevSnapshotRef = useRef<{ key: string; map: Map<string, Incident> } | null>(null);
  const requestSeqRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = useCallback(
    async (background = false) => {
      const seq = ++requestSeqRef.current;
      const snapshotKey = `${statusFilter}:${page}`;
      if (background) {
        setRefreshing(true);
      } else {
        setError(null);
      }

      try {
        const res = await incidentsApi.list({
          status: statusFilter || undefined,
          page,
          page_size: 20,
        });
        if (!mountedRef.current || seq !== requestSeqRef.current) return;

        const prevSnapshot = prevSnapshotRef.current;
        if (prevSnapshot && prevSnapshot.key === snapshotKey) {
          for (const inc of res.items) {
            const prevInc = prevSnapshot.map.get(inc.id);
            if (prevInc && prevInc.status === "open" && inc.status === "resolved") {
              setNotice({
                tone: "success",
                message: `Incident resolved for ${inc.monitor_name ?? inc.monitor_id} (${formatDuration(inc.duration_seconds)}).`,
              });
              break;
            }
            if (!prevInc && inc.status === "open") {
              setNotice({
                tone: "warn",
                message: `New outage incident opened for ${inc.monitor_name ?? inc.monitor_id}.`,
              });
              break;
            }
          }
        }
        prevSnapshotRef.current = {
          key: snapshotKey,
          map: new Map(res.items.map((item) => [item.id, item])),
        };

        setIncidents(res.items);
        setTotalPages(res.total_pages);
        setError(null);
      } catch (err) {
        if (!mountedRef.current || seq !== requestSeqRef.current) return;
        setError(err instanceof ApiError ? err.message : "Failed to load incidents.");
      } finally {
        if (mountedRef.current && seq === requestSeqRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [page, statusFilter]
  );

  useEffect(() => {
    void load(false);
  }, [load]);

  const hasOpenIncidents = incidents.some((i) => i.status === "open") || statusFilter === "open";
  useAutoRefresh(() => load(true), hasOpenIncidents ? 3000 : 10000, !loading);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Incidents</h1>
          <p className="subtitle">Outage detection and automated recovery events</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
          <LiveSyncBadge
            active={hasOpenIncidents || refreshing}
            label={hasOpenIncidents ? "Tracking open incidents..." : "Auto-refreshing"}
          />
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
      <NoticeBanner notice={notice} />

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

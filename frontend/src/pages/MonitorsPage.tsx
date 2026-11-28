import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Pause, Play, Plus, Trash2, Zap } from "lucide-react";
import { ApiError, monitorsApi } from "../api/client";
import { EmptyState, ErrorBanner, LoadingState, StatusBadge } from "../components/StatusBadge";
import type { Monitor } from "../types/api";
import { formatLocalTime } from "../utils/format";

interface MonitorFormState {
  name: string;
  url: string;
  method: "GET" | "HEAD";
  interval_seconds: number;
  timeout_seconds: number;
  expected_status_codes: string;
  latency_threshold_ms: string;
  failure_threshold: number;
  recovery_threshold: number;
}

const DEFAULT_FORM: MonitorFormState = {
  name: "",
  url: "",
  method: "GET",
  interval_seconds: 60,
  timeout_seconds: 5,
  expected_status_codes: "200",
  latency_threshold_ms: "",
  failure_threshold: 2,
  recovery_threshold: 1,
};

export function MonitorsPage() {
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<"created_at" | "name" | "status" | "last_checked_at">(
    "created_at"
  );
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<MonitorFormState>(DEFAULT_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const loadMonitors = useCallback(async () => {
    setError(null);
    try {
      const res = await monitorsApi.list({
        status: statusFilter || undefined,
        search: search.trim() || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
        page,
        page_size: 15,
      });
      setMonitors(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to fetch monitors.");
    } finally {
      setLoading(false);
    }
  }, [page, search, sortBy, sortDir, statusFilter]);

  useEffect(() => {
    void loadMonitors();
  }, [loadMonitors]);

  function openCreate() {
    setEditingId(null);
    setForm(DEFAULT_FORM);
    setFormError(null);
    setModalOpen(true);
  }

  function openEdit(m: Monitor) {
    setEditingId(m.id);
    setForm({
      name: m.name,
      url: m.url,
      method: m.method,
      interval_seconds: m.interval_seconds,
      timeout_seconds: m.timeout_seconds,
      expected_status_codes: m.expected_status_codes.join(","),
      latency_threshold_ms: m.latency_threshold_ms ? String(m.latency_threshold_ms) : "",
      failure_threshold: m.failure_threshold,
      recovery_threshold: m.recovery_threshold,
    });
    setFormError(null);
    setModalOpen(true);
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    const codes = form.expected_status_codes
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isInteger(n) && n >= 100 && n <= 599);

    if (!form.name.trim() || !form.url.trim()) {
      setFormError("Name and endpoint URL are required.");
      return;
    }
    if (codes.length === 0) {
      setFormError("Provide at least one valid HTTP status code (e.g. 200,204).");
      return;
    }

    const payload = {
      name: form.name.trim(),
      url: form.url.trim(),
      method: form.method,
      interval_seconds: Number(form.interval_seconds),
      timeout_seconds: Number(form.timeout_seconds),
      expected_status_codes: codes,
      latency_threshold_ms: form.latency_threshold_ms ? Number(form.latency_threshold_ms) : null,
      failure_threshold: Number(form.failure_threshold),
      recovery_threshold: Number(form.recovery_threshold),
    };

    setSaving(true);
    try {
      if (editingId) {
        await monitorsApi.update(editingId, payload);
        setNotice("Monitor updated.");
      } else {
        await monitorsApi.create(payload);
        setNotice("Monitor created.");
      }
      setModalOpen(false);
      await loadMonitors();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Failed to save monitor.");
    } finally {
      setSaving(false);
    }
  }

  async function handleTogglePause(m: Monitor) {
    setError(null);
    setNotice(null);
    try {
      if (m.is_paused) {
        await monitorsApi.resume(m.id);
        setNotice(`Resumed ${m.name}.`);
      } else {
        await monitorsApi.pause(m.id);
        setNotice(`Paused ${m.name}.`);
      }
      await loadMonitors();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update monitor state.");
    }
  }

  async function handleTrigger(m: Monitor) {
    setError(null);
    setNotice(null);
    try {
      const res = await monitorsApi.triggerCheck(m.id);
      setNotice(`${m.name}: ${res.message}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to queue immediate check.");
    }
  }

  async function handleDelete(m: Monitor) {
    setError(null);
    setNotice(null);
    try {
      await monitorsApi.remove(m.id);
      setNotice(`Deleted ${m.name}.`);
      await loadMonitors();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete monitor.");
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Monitors</h1>
          <p className="subtitle">{total} configured endpoint(s)</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={openCreate}>
          <Plus size={16} />
          Add Monitor
        </button>
      </div>

      <ErrorBanner message={error} />
      {notice && <div className="alert-info">{notice}</div>}

      <div className="toolbar">
        <input
          aria-label="Search monitors"
          className="input"
          style={{ maxWidth: 260 }}
          placeholder="Search name or URL..."
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
        <select
          aria-label="Filter by state"
          className="input"
          style={{ maxWidth: 160 }}
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All states</option>
          <option value="up">UP</option>
          <option value="down">DOWN</option>
          <option value="degraded">DEGRADED</option>
          <option value="paused">PAUSED</option>
          <option value="pending">PENDING</option>
        </select>
        <select
          aria-label="Sort monitors by"
          className="input"
          style={{ maxWidth: 180 }}
          value={sortBy}
          onChange={(e) =>
            setSortBy(e.target.value as "created_at" | "name" | "status" | "last_checked_at")
          }
        >
          <option value="created_at">Sort: Created</option>
          <option value="name">Sort: Name</option>
          <option value="status">Sort: State</option>
          <option value="last_checked_at">Sort: Last Checked</option>
        </select>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
        >
          Order: {sortDir.toUpperCase()}
        </button>
      </div>

      {loading ? (
        <LoadingState message="Loading monitors..." />
      ) : monitors.length === 0 ? (
        <EmptyState
          title="No monitors found"
          description="Register an HTTP/HTTPS endpoint to start scheduling background health checks."
          action={
            <button type="button" className="btn btn-primary" onClick={openCreate}>
              <Plus size={16} />
              Add your first monitor
            </button>
          }
        />
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>State</th>
                <th>Interval</th>
                <th>Last Latency</th>
                <th>Last Checked</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {monitors.map((m) => (
                <tr key={m.id}>
                  <td>
                    <Link to={`/monitors/${m.id}`} style={{ fontWeight: 600 }}>
                      {m.name}
                    </Link>
                    <div className="mono" style={{ color: "var(--text-secondary)" }}>
                      {m.method} {m.url}
                    </div>
                  </td>
                  <td>
                    <StatusBadge status={m.status} />
                  </td>
                  <td>{m.interval_seconds}s</td>
                  <td>
                    {m.last_response_time_ms !== null
                      ? `${Math.round(m.last_response_time_ms)} ms`
                      : "—"}
                  </td>
                  <td>{formatLocalTime(m.last_checked_at)}</td>
                  <td>
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                      <button type="button" className="btn btn-sm" onClick={() => openEdit(m)}>
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void handleTogglePause(m)}
                      >
                        {m.is_paused ? <Play size={13} /> : <Pause size={13} />}
                        {m.is_paused ? "Resume" : "Pause"}
                      </button>
                      {!m.is_paused && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => void handleTrigger(m)}
                        >
                          <Zap size={13} />
                          Check
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        aria-label={`Delete ${m.name}`}
                        onClick={() => void handleDelete(m)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </td>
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

      {modalOpen && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Monitor form">
          <div className="modal-card">
            <h2 style={{ marginTop: 0 }}>{editingId ? "Edit Monitor" : "New Monitor"}</h2>
            <ErrorBanner message={formError} />
            <form onSubmit={(e) => void handleSave(e)}>
              <div className="field">
                <label htmlFor="mon-name">Display name</label>
                <input
                  id="mon-name"
                  className="input"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="Demo Target Health"
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="mon-url">HTTP/HTTPS URL</label>
                <input
                  id="mon-url"
                  className="input"
                  value={form.url}
                  onChange={(e) => setForm({ ...form, url: e.target.value })}
                  placeholder="https://api.example.com/health"
                  required
                />
              </div>
              <div className="form-grid">
                <div className="field">
                  <label htmlFor="mon-method">HTTP Method</label>
                  <select
                    id="mon-method"
                    className="input"
                    value={form.method}
                    onChange={(e) => setForm({ ...form, method: e.target.value as "GET" | "HEAD" })}
                  >
                    <option value="GET">GET</option>
                    <option value="HEAD">HEAD</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="mon-interval">Interval (seconds, min 10s)</label>
                  <input
                    id="mon-interval"
                    type="number"
                    min={10}
                    max={86400}
                    className="input"
                    value={form.interval_seconds}
                    onChange={(e) =>
                      setForm({ ...form, interval_seconds: Number(e.target.value) })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="mon-timeout">Timeout (seconds)</label>
                  <input
                    id="mon-timeout"
                    type="number"
                    min={1}
                    max={30}
                    className="input"
                    value={form.timeout_seconds}
                    onChange={(e) => setForm({ ...form, timeout_seconds: Number(e.target.value) })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="mon-codes">Expected status codes</label>
                  <input
                    id="mon-codes"
                    className="input"
                    value={form.expected_status_codes}
                    onChange={(e) => setForm({ ...form, expected_status_codes: e.target.value })}
                    placeholder="200,204"
                  />
                </div>
                <div className="field">
                  <label htmlFor="mon-latency">Latency threshold (ms, optional)</label>
                  <input
                    id="mon-latency"
                    type="number"
                    min={50}
                    max={30000}
                    className="input"
                    value={form.latency_threshold_ms}
                    onChange={(e) => setForm({ ...form, latency_threshold_ms: e.target.value })}
                    placeholder="500"
                  />
                </div>
                <div className="field">
                  <label htmlFor="mon-fail-thresh">Failures to open incident</label>
                  <input
                    id="mon-fail-thresh"
                    type="number"
                    min={1}
                    max={20}
                    className="input"
                    value={form.failure_threshold}
                    onChange={(e) =>
                      setForm({ ...form, failure_threshold: Number(e.target.value) })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="mon-rec-thresh">Successes to resolve</label>
                  <input
                    id="mon-rec-thresh"
                    type="number"
                    min={1}
                    max={10}
                    className="input"
                    value={form.recovery_threshold}
                    onChange={(e) =>
                      setForm({ ...form, recovery_threshold: Number(e.target.value) })
                    }
                  />
                </div>
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.65rem" }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setModalOpen(false)}
                  disabled={saving}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? "Saving..." : "Save Monitor"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

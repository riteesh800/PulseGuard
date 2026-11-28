import type { MonitorCheck } from "../types/api";

interface ResponseTimeChartProps {
  checks: MonitorCheck[];
  latencyThresholdMs: number | null;
}

export function ResponseTimeChart({ checks, latencyThresholdMs }: ResponseTimeChartProps) {
  const ordered = [...checks]
    .filter((c) => c.response_time_ms !== null)
    .slice(0, 40)
    .reverse();

  if (ordered.length === 0) {
    return (
      <div className="card empty-state">
        <p>No check response-time measurements recorded yet.</p>
      </div>
    );
  }

  const width = 760;
  const height = 220;
  const pad = 28;
  const values = ordered.map((c) => c.response_time_ms ?? 0);
  const maxVal = Math.max(...values, latencyThresholdMs ?? 0, 100);

  const xFor = (idx: number) => {
    if (ordered.length === 1) return width / 2;
    return pad + (idx / (ordered.length - 1)) * (width - pad * 2);
  };
  const yFor = (val: number) =>
    height - pad - (val / maxVal) * (height - pad * 2);

  const points = ordered
    .map((c, i) => `${xFor(i).toFixed(1)},${yFor(c.response_time_ms ?? 0).toFixed(1)}`)
    .join(" ");

  const thresholdY = latencyThresholdMs !== null ? yFor(latencyThresholdMs) : null;

  return (
    <div className="card" style={{ marginBottom: "1.5rem" }}>
      <div className="page-header" style={{ marginBottom: "0.75rem" }}>
        <h2 style={{ margin: 0, fontSize: "1.05rem" }}>Response Time History (ms)</h2>
        <span className="subtitle">Last {ordered.length} measured checks</span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width="100%"
        height="220"
        role="img"
        aria-label="Monitor response time chart"
      >
        <line x1={pad} y1={height - pad} x2={width - pad} y2={height - pad} stroke="#334155" />
        <line x1={pad} y1={pad} x2={pad} y2={height - pad} stroke="#334155" />
        {thresholdY !== null && (
          <>
            <line
              x1={pad}
              y1={thresholdY}
              x2={width - pad}
              y2={thresholdY}
              stroke="#f59e0b"
              strokeDasharray="5 5"
            />
            <text x={width - pad - 110} y={thresholdY - 6} fill="#fbbf24" fontSize="11">
              Threshold {latencyThresholdMs}ms
            </text>
          </>
        )}
        <polyline fill="none" stroke="#38bdf8" strokeWidth="2.5" points={points} />
        {ordered.map((c, idx) => (
          <circle
            key={c.id}
            cx={xFor(idx)}
            cy={yFor(c.response_time_ms ?? 0)}
            r="4"
            fill={c.success ? (c.is_degraded ? "#f59e0b" : "#10b981") : "#f43f5e"}
          >
            <title>
              {`${c.response_time_ms ?? 0}ms (${c.status_code ?? c.error_category ?? "error"})`}
            </title>
          </circle>
        ))}
        <text x={4} y={pad + 4} fill="#94a3b8" fontSize="11">
          {Math.round(maxVal)}ms
        </text>
        <text x={4} y={height - pad} fill="#94a3b8" fontSize="11">
          0ms
        </text>
      </svg>
    </div>
  );
}

import type { StatusNotice } from "../components/StatusBadge";
import type { Monitor, MonitorCheck, NotificationEvent, RemediationEvent } from "../types/api";

export const ASYNC_WAIT_TIMEOUT_MS = 30_000;

/** Reconcile tracked queued events against freshly fetched records and emit a completion notice. */
export function reconcileQueuedWatches<
  TEvent extends { id: string; status: string },
  TWatch extends { startedAt: number },
>(
  watches: Record<string, TWatch>,
  events: TEvent[],
  options: {
    now?: number;
    timeoutMs?: number;
    formatResult: (event: TEvent, watch: TWatch) => StatusNotice;
    formatTimeout: (watch: TWatch) => StatusNotice;
  }
): {
  nextWatches: Record<string, TWatch>;
  changed: boolean;
  notice: StatusNotice | null;
} {
  const watchIds = Object.keys(watches);
  if (watchIds.length === 0) {
    return { nextWatches: watches, changed: false, notice: null };
  }

  const now = options.now ?? Date.now();
  const timeoutMs = options.timeoutMs ?? ASYNC_WAIT_TIMEOUT_MS;
  const eventMap = new Map(events.map((item) => [item.id, item]));
  const nextWatches: Record<string, TWatch> = { ...watches };
  let changed = false;
  let notice: StatusNotice | null = null;

  for (const eventId of watchIds) {
    const watch = watches[eventId];
    const updated = eventMap.get(eventId);
    if (updated && updated.status.toLowerCase() !== "queued") {
      delete nextWatches[eventId];
      changed = true;
      notice = options.formatResult(updated, watch);
    } else if (now - watch.startedAt > timeoutMs) {
      delete nextWatches[eventId];
      changed = true;
      notice = options.formatTimeout(watch);
    }
  }

  return { nextWatches, changed, notice };
}

/** Format a completion notice for a monitor check from its updated Monitor summary fields. */
export function formatMonitorCheckNotice(monitor: Monitor): StatusNotice {
  const latencyText =
    monitor.last_response_time_ms !== null
      ? `${Math.round(monitor.last_response_time_ms)} ms`
      : null;
  const codeText = monitor.last_status_code ? `HTTP ${monitor.last_status_code}` : null;

  if (monitor.last_error) {
    const meta = codeText ? ` (${codeText})` : "";
    return {
      tone: "error",
      message: `${monitor.name}: Check failed — ${monitor.last_error}${meta} · Status: ${monitor.status.toUpperCase()}.`,
    };
  }

  if (monitor.status === "degraded") {
    const details = [codeText, latencyText].filter(Boolean).join(", ");
    return {
      tone: "warn",
      message: `${monitor.name}: Check completed (DEGRADED${details ? ` · ${details}` : ""}).`,
    };
  }

  const details = [codeText ?? "OK", latencyText].filter(Boolean).join(", ");
  return {
    tone: "success",
    message: `${monitor.name}: Check succeeded (${details}) · Status: ${monitor.status.toUpperCase()}.`,
  };
}

/** Format a completion notice using both the newly persisted MonitorCheck and Monitor. */
export function formatDetailedCheckNotice(
  monitor: Monitor,
  latestCheck: MonitorCheck | undefined
): StatusNotice {
  if (!latestCheck) {
    return formatMonitorCheckNotice(monitor);
  }

  const latencyText =
    latestCheck.response_time_ms !== null ? `${Math.round(latestCheck.response_time_ms)} ms` : null;
  const codeText = latestCheck.status_code ? `HTTP ${latestCheck.status_code}` : null;

  if (!latestCheck.success) {
    const detail = latestCheck.error_detail ?? monitor.last_error ?? "Probe failed";
    const meta = codeText ? ` (${codeText})` : "";
    return {
      tone: "error",
      message: `Check failed: ${detail}${meta} · Monitor status: ${monitor.status.toUpperCase()}.`,
    };
  }

  if (latestCheck.is_degraded) {
    const details = [codeText ?? "OK", latencyText].filter(Boolean).join(", ");
    return {
      tone: "warn",
      message: `Check completed (DEGRADED · ${details}) — latency exceeded threshold · Monitor status: ${monitor.status.toUpperCase()}.`,
    };
  }

  const details = [codeText ?? "OK", latencyText].filter(Boolean).join(", ");
  return {
    tone: "success",
    message: `Check succeeded (${details}) · Monitor status: ${monitor.status.toUpperCase()}.`,
  };
}

/** Format the final outcome banner for a notification channel test event. */
export function formatNotificationEventNotice(
  event: NotificationEvent,
  channelName: string
): StatusNotice {
  const status = event.status.toLowerCase();
  if (status === "sent") {
    return {
      tone: "success",
      message: `Test notification delivered successfully to ${channelName}.`,
    };
  }
  if (status === "failed") {
    return {
      tone: "error",
      message: `Test notification failed for ${channelName}${event.error_message ? `: ${event.error_message}` : "."}`,
    };
  }
  if (status === "suppressed") {
    return {
      tone: "warn",
      message: `Test notification suppressed for ${channelName}${event.error_message ? `: ${event.error_message}` : "."}`,
    };
  }
  return {
    tone: "info",
    message: `Test notification for ${channelName} finished with status: ${status.toUpperCase()}.`,
  };
}

/** Format the final outcome banner for a remediation webhook test event. */
export function formatRemediationEventNotice(
  event: RemediationEvent,
  configName: string
): StatusNotice {
  const status = event.status.toLowerCase();
  const codePart = event.http_status_code ? `HTTP ${event.http_status_code}` : null;
  const summaryPart = event.response_summary ? event.response_summary : null;

  if (status === "succeeded") {
    const meta = [codePart, summaryPart].filter(Boolean).join(" — ");
    return {
      tone: "success",
      message: `Test remediation succeeded for ${configName}${meta ? ` (${meta})` : "."}`,
    };
  }
  if (status === "failed" || status === "ssrf_blocked") {
    const label = status.replace(/_/g, " ");
    const meta = [codePart, summaryPart].filter(Boolean).join(" — ");
    return {
      tone: "error",
      message: `Test remediation failed for ${configName} (${label})${meta ? `: ${meta}` : "."}`,
    };
  }
  if (status === "cooldown_skipped" || status === "rate_limited") {
    const label = status.replace(/_/g, " ");
    return {
      tone: "warn",
      message: `Test remediation skipped for ${configName} (${label})${summaryPart ? `: ${summaryPart}` : "."}`,
    };
  }
  return {
    tone: "info",
    message: `Test remediation for ${configName} finished with status: ${status.toUpperCase()}.`,
  };
}

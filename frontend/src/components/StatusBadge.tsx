import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import type { ReactNode } from "react";

const IN_PROGRESS_STATUSES = new Set(["pending", "queued", "processing", "checking"]);

export type NoticeTone = "info" | "success" | "warn" | "error";

export interface StatusNotice {
  tone: NoticeTone;
  message: string;
  inProgress?: boolean;
}

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  const label = normalized.replace(/_/g, " ").toUpperCase();
  const isInProgress = IN_PROGRESS_STATUSES.has(normalized);
  return (
    <span className={`badge badge-${normalized}`}>
      {isInProgress && <Loader2 size={11} className="spin" aria-hidden="true" />}
      {label}
    </span>
  );
}

export function LiveSyncBadge({
  active = false,
  label = "Live updates",
}: {
  active?: boolean;
  label?: string;
}) {
  return (
    <span className={`live-pill ${active ? "live-pill-active" : ""}`} aria-live="polite">
      <span className={`live-dot ${active ? "live-dot-active" : ""}`} aria-hidden="true" />
      {label}
    </span>
  );
}

export function LoadingState({ message = "Loading data..." }: { message?: string }) {
  return (
    <div className="card empty-state" role="status" aria-live="polite">
      <p>{message}</p>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="card empty-state">
      <h3 style={{ marginTop: 0, color: "var(--text-primary)" }}>{title}</h3>
      <p style={{ maxWidth: 460, margin: "0.4rem auto 1rem" }}>{description}</p>
      {action}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="alert-error" role="alert">
      {message}
    </div>
  );
}

export function NoticeBanner({ notice }: { notice: StatusNotice | null }) {
  if (!notice) return null;

  const renderIcon = () => {
    if (notice.inProgress) {
      return <Loader2 size={16} className="spin" aria-hidden="true" />;
    }
    switch (notice.tone) {
      case "success":
        return <CheckCircle2 size={16} aria-hidden="true" />;
      case "warn":
        return <AlertTriangle size={16} aria-hidden="true" />;
      case "error":
        return <XCircle size={16} aria-hidden="true" />;
      default:
        return <Info size={16} aria-hidden="true" />;
    }
  };

  return (
    <div className={`alert-${notice.tone} alert-with-icon`} role="status" aria-live="polite">
      {renderIcon()}
      <span>{notice.message}</span>
    </div>
  );
}

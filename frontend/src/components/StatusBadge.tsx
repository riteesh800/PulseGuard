import type { ReactNode } from "react";

export function StatusBadge({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  const label = normalized.replace(/_/g, " ").toUpperCase();
  return <span className={`badge badge-${normalized}`}>{label}</span>;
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

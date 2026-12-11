import type {
  AuditLog,
  AuthTokenResponse,
  DashboardOverview,
  Incident,
  Monitor,
  MonitorCheck,
  MonitorRisk,
  MonitorUptimeSummary,
  NotificationChannel,
  NotificationEvent,
  NotificationProvider,
  PaginatedResponse,
  RemediationConfig,
  RemediationEvent,
  User,
} from "../types/api";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

const API_BASE = "/api/v1";

let refreshInFlight: Promise<boolean> | null = null;

async function refreshSessionCookie(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      credentials: "include",
    })
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      return data.detail.map((d: { msg?: string }) => d.msg ?? "Validation error").join("; ");
    }
  } catch {
    // Ignore non-JSON error body
  }
  return `Request failed with status ${response.status}`;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers ?? {}),
    },
  });

  if (
    response.status === 401 &&
    retryOnUnauthorized &&
    !path.startsWith("/auth/login") &&
    !path.startsWith("/auth/register") &&
    !path.startsWith("/auth/refresh")
  ) {
    const refreshed = await refreshSessionCookie();
    if (refreshed) {
      return request<T>(path, options, false);
    }
  }

  if (!response.ok) {
    const msg = await parseErrorMessage(response);
    throw new ApiError(response.status, msg);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const authApi = {
  register(payload: { email: string; full_name: string; password: string }) {
    return request<AuthTokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  login(payload: { email: string; password: string }) {
    return request<AuthTokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  logout() {
    return request<{ message: string }>("/auth/logout", { method: "POST" }, false);
  },
  me() {
    return request<User>("/auth/me");
  },
  updateMe(payload: {
    full_name?: string;
    default_check_interval_seconds?: number;
    default_timeout_seconds?: number;
  }) {
    return request<User>("/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
};

export const monitorsApi = {
  overview() {
    return request<DashboardOverview>("/monitors/overview");
  },
  list(params: {
    status?: string;
    search?: string;
    sort_by?: string;
    sort_dir?: "asc" | "desc";
    page?: number;
    page_size?: number;
  }) {
    const qs = new URLSearchParams();
    if (params.status) qs.set("status", params.status);
    if (params.search) qs.set("search", params.search);
    if (params.sort_by) qs.set("sort_by", params.sort_by);
    if (params.sort_dir) qs.set("sort_dir", params.sort_dir);
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    const query = qs.toString();
    return request<PaginatedResponse<Monitor>>(`/monitors${query ? `?${query}` : ""}`);
  },
  get(id: string) {
    return request<Monitor>(`/monitors/${id}`);
  },
  create(payload: {
    name: string;
    url: string;
    method: "GET" | "HEAD";
    interval_seconds: number;
    timeout_seconds: number;
    expected_status_codes: number[];
    latency_threshold_ms: number | null;
    failure_threshold: number;
    recovery_threshold: number;
  }) {
    return request<Monitor>("/monitors", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  update(
    id: string,
    payload: Partial<{
      name: string;
      url: string;
      method: "GET" | "HEAD";
      interval_seconds: number;
      timeout_seconds: number;
      expected_status_codes: number[];
      latency_threshold_ms: number | null;
      failure_threshold: number;
      recovery_threshold: number;
    }>
  ) {
    return request<Monitor>(`/monitors/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
  pause(id: string) {
    return request<Monitor>(`/monitors/${id}/pause`, { method: "POST" });
  },
  resume(id: string) {
    return request<Monitor>(`/monitors/${id}/resume`, { method: "POST" });
  },
  triggerCheck(id: string) {
    return request<{ message: string }>(`/monitors/${id}/trigger-check`, { method: "POST" });
  },
  remove(id: string) {
    return request<{ message: string }>(`/monitors/${id}`, { method: "DELETE" });
  },
  checks(id: string, page = 1, pageSize = 25) {
    return request<PaginatedResponse<MonitorCheck>>(
      `/monitors/${id}/checks?page=${page}&page_size=${pageSize}`
    );
  },
  summary(id: string) {
    return request<MonitorUptimeSummary>(`/monitors/${id}/summary`);
  },
  incidents(id: string, page = 1, pageSize = 20) {
    return request<PaginatedResponse<Incident>>(
      `/monitors/${id}/incidents?page=${page}&page_size=${pageSize}`
    );
  },
  risk(id: string) {
    return request<MonitorRisk>(`/monitors/${id}/risk`);
  },
};

export const incidentsApi = {
  list(params: { status?: string; page?: number; page_size?: number } = {}) {
    const qs = new URLSearchParams();
    if (params.status) qs.set("status", params.status);
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    const query = qs.toString();
    return request<PaginatedResponse<Incident>>(`/incidents${query ? `?${query}` : ""}`);
  },
};

export const notificationsApi = {
  listChannels() {
    return request<NotificationChannel[]>("/notifications/channels");
  },
  createChannel(payload: {
    name: string;
    provider: NotificationProvider;
    is_enabled: boolean;
    webhook_url?: string;
    recipient_email?: string;
    smtp_host?: string;
    smtp_port?: number;
    smtp_username?: string;
    smtp_password?: string;
    smtp_use_tls?: boolean;
  }) {
    return request<NotificationChannel>("/notifications/channels", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  toggleChannel(id: string, is_enabled: boolean) {
    return request<NotificationChannel>(`/notifications/channels/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_enabled }),
    });
  },
  testChannel(id: string) {
    return request<NotificationEvent>(`/notifications/channels/${id}/test`, {
      method: "POST",
    });
  },
  deleteChannel(id: string) {
    return request<{ message: string }>(`/notifications/channels/${id}`, {
      method: "DELETE",
    });
  },
  listEvents(page = 1, pageSize = 20) {
    return request<PaginatedResponse<NotificationEvent>>(
      `/notifications/events?page=${page}&page_size=${pageSize}`
    );
  },
};

export const remediationsApi = {
  list() {
    return request<RemediationConfig[]>("/remediations");
  },
  create(payload: {
    monitor_id: string;
    name: string;
    webhook_url: string;
    hmac_secret: string;
    cooldown_seconds: number;
    max_actions_per_hour: number;
    timeout_seconds: number;
  }) {
    return request<RemediationConfig>("/remediations", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  enable(id: string, confirmed: boolean) {
    return request<RemediationConfig>(`/remediations/${id}/enable`, {
      method: "POST",
      body: JSON.stringify({ confirmed }),
    });
  },
  disable(id: string) {
    return request<RemediationConfig>(`/remediations/${id}/disable`, {
      method: "POST",
    });
  },
  test(id: string) {
    return request<RemediationEvent>(`/remediations/${id}/test`, {
      method: "POST",
    });
  },
  remove(id: string) {
    return request<{ message: string }>(`/remediations/${id}`, {
      method: "DELETE",
    });
  },
  listEvents(page = 1, pageSize = 20) {
    return request<PaginatedResponse<RemediationEvent>>(
      `/remediations/events?page=${page}&page_size=${pageSize}`
    );
  },
};

export const auditApi = {
  list(page = 1, pageSize = 20) {
    return request<PaginatedResponse<AuditLog>>(`/audit-logs?page=${page}&page_size=${pageSize}`);
  },
};

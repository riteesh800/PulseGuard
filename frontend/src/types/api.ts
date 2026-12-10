export type MonitorStatus = "up" | "down" | "degraded" | "paused" | "pending";
export type IncidentStatus = "open" | "resolved";
export type NotificationProvider = "console" | "slack" | "discord" | "smtp";

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  default_check_interval_seconds: number;
  default_timeout_seconds: number;
  created_at: string;
}

export interface AuthTokenResponse {
  user: User;
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
}

export interface Monitor {
  id: string;
  name: string;
  url: string;
  method: "GET" | "HEAD";
  interval_seconds: number;
  timeout_seconds: number;
  expected_status_codes: number[];
  latency_threshold_ms: number | null;
  failure_threshold: number;
  recovery_threshold: number;
  status: MonitorStatus;
  is_paused: boolean;
  consecutive_failures: number;
  consecutive_successes: number;
  last_checked_at: string | null;
  next_check_at: string;
  last_status_code: number | null;
  last_response_time_ms: number | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface MonitorCheck {
  id: string;
  monitor_id: string;
  checked_at: string;
  success: boolean;
  is_degraded: boolean;
  status_code: number | null;
  response_time_ms: number | null;
  response_size_bytes: number | null;
  error_category: string | null;
  error_detail: string | null;
}

export interface MonitorUptimeSummary {
  total_checks: number;
  successful_checks: number;
  uptime_percentage: number | null;
  avg_response_time_ms: number | null;
  p95_response_time_ms: number | null;
}

export interface MonitorRisk {
  monitor_id: string;
  risk_score: number;
  risk_level: "low" | "elevated" | "high_risk";
  is_anomalous: boolean;
  contributing_factors: string[];
  model_version: string;
  evaluated_checks: number;
  recommended_action: string;
}

export interface DashboardOverview {
  total_monitors: number;
  up_monitors: number;
  down_monitors: number;
  degraded_monitors: number;
  paused_monitors: number;
  pending_monitors: number;
  open_incidents: number;
  recent_checks: MonitorCheck[];
}

export interface Incident {
  id: string;
  monitor_id: string;
  monitor_name: string | null;
  status: IncidentStatus;
  incident_type: string;
  trigger_condition: string;
  opening_check_id: string | null;
  closing_check_id: string | null;
  started_at: string;
  resolved_at: string | null;
  duration_seconds: number | null;
  failure_count: number;
}

export interface NotificationChannel {
  id: string;
  name: string;
  provider: NotificationProvider;
  is_enabled: boolean;
  masked_destination: string;
  created_at: string;
  updated_at: string;
}

export interface NotificationEvent {
  id: string;
  channel_id: string;
  incident_id: string | null;
  monitor_id: string | null;
  event_type: string;
  status: string;
  attempts: number;
  error_message: string | null;
  payload_summary: string;
  created_at: string;
  sent_at: string | null;
}

export interface RemediationConfig {
  id: string;
  monitor_id: string;
  monitor_name: string | null;
  name: string;
  masked_webhook_url: string;
  is_enabled: boolean;
  confirmed_by_user: boolean;
  confirmed_at: string | null;
  trigger_on: string;
  cooldown_seconds: number;
  max_actions_per_hour: number;
  timeout_seconds: number;
  last_triggered_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RemediationEvent {
  id: string;
  event_id: string;
  remediation_config_id: string;
  monitor_id: string;
  incident_id: string | null;
  trigger_reason: string;
  status: string;
  http_status_code: number | null;
  attempts: number;
  response_summary: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface AuditLog {
  id: string;
  user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  ip_address: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { monitorsApi } from "../src/api/client";
import { AuthProvider } from "../src/context/AuthContext";
import { IncidentsPage } from "../src/pages/IncidentsPage";
import { MonitorDetailPage } from "../src/pages/MonitorDetailPage";
import { MonitorsPage } from "../src/pages/MonitorsPage";
import { NotificationsPage } from "../src/pages/NotificationsPage";
import { OverviewPage } from "../src/pages/OverviewPage";
import { RemediationPage } from "../src/pages/RemediationPage";
import { SettingsPage } from "../src/pages/SettingsPage";

function mockJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function flushMicrotasks() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

async function advanceAndFlush(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("Live status updates without manual refresh", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("OverviewPage auto-refreshes pending monitors to UP without manual refresh", async () => {
    let phase = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v1/monitors/overview") {
        if (phase === 0) {
          return mockJsonResponse({
            total_monitors: 1,
            up_monitors: 0,
            down_monitors: 0,
            degraded_monitors: 0,
            paused_monitors: 0,
            pending_monitors: 1,
            open_incidents: 0,
            recent_checks: [],
          });
        }
        return mockJsonResponse({
          total_monitors: 1,
          up_monitors: 1,
          down_monitors: 0,
          degraded_monitors: 0,
          paused_monitors: 0,
          pending_monitors: 0,
          open_incidents: 0,
          recent_checks: [
            {
              id: "chk-1",
              monitor_id: "mon-12345678",
              checked_at: "2026-12-11T08:00:00Z",
              success: true,
              is_degraded: false,
              status_code: 200,
              response_time_ms: 42,
              response_size_bytes: 128,
              error_category: null,
              error_detail: null,
            },
          ],
        });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    expect(screen.getByText(/checking pending monitors/i)).toBeInTheDocument();
    expect(screen.getByText(/no checks recorded yet/i)).toBeInTheDocument();

    phase = 1;
    await advanceAndFlush(2000);

    expect(screen.getByText(/auto-refreshing/i)).toBeInTheDocument();
    expect(screen.getByText("42 ms")).toBeInTheDocument();
    expect(screen.getByText("200")).toBeInTheDocument();
  });

  it("MonitorsPage updates triggered check from checking to UP and DOWN without refresh", async () => {
    let monitorState = {
      id: "mon-1",
      name: "Demo Target",
      url: "https://api.example.com/health",
      method: "GET",
      interval_seconds: 60,
      timeout_seconds: 5,
      expected_status_codes: [200],
      latency_threshold_ms: 500,
      failure_threshold: 1,
      recovery_threshold: 1,
      status: "pending",
      is_paused: false,
      consecutive_failures: 0,
      consecutive_successes: 0,
      last_checked_at: null as string | null,
      next_check_at: "2026-12-11T08:00:00Z",
      last_status_code: null as number | null,
      last_response_time_ms: null as number | null,
      last_error: null as string | null,
      created_at: "2026-12-11T07:59:00Z",
      updated_at: "2026-12-11T07:59:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.startsWith("/api/v1/monitors") && (!init?.method || init.method === "GET")) {
        return mockJsonResponse({
          items: [monitorState],
          total: 1,
          page: 1,
          page_size: 15,
          total_pages: 1,
        });
      }
      if (url === "/api/v1/monitors/mon-1/trigger-check" && init?.method === "POST") {
        return mockJsonResponse({ message: "Check queued for execution" });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <MonitorsPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    expect(screen.getByText("PENDING", { selector: ".badge" })).toBeInTheDocument();

    // Trigger check -> stays in checking while worker has not updated yet
    fireEvent.click(screen.getByRole("button", { name: /^check$/i }));
    await flushMicrotasks();
    expect(screen.getByRole("button", { name: /checking\.\.\./i })).toBeDisabled();
    expect(screen.getByText(/running check for demo target/i)).toBeInTheDocument();

    // Worker finishes with success
    monitorState = {
      ...monitorState,
      status: "up",
      consecutive_successes: 1,
      last_checked_at: "2026-12-11T08:00:05Z",
      last_status_code: 200,
      last_response_time_ms: 85,
      last_error: null,
    };
    await advanceAndFlush(1000);

    expect(screen.getByText("UP", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getByText("85 ms")).toBeInTheDocument();
    expect(
      screen.getByText(/demo target: check succeeded \(http 200, 85 ms\)/i)
    ).toBeInTheDocument();

    // Trigger another check that fails
    fireEvent.click(screen.getByRole("button", { name: /^check$/i }));
    await flushMicrotasks();

    monitorState = {
      ...monitorState,
      status: "down",
      consecutive_failures: 1,
      consecutive_successes: 0,
      last_checked_at: "2026-12-11T08:00:10Z",
      last_status_code: 503,
      last_response_time_ms: 140,
      last_error: "Received HTTP 503; expected one of [200]",
    };
    await advanceAndFlush(1000);

    expect(screen.getByText("DOWN", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getByText(/demo target: check failed — received http 503/i)).toBeInTheDocument();
  });

  it("MonitorDetailPage updates check results, metrics, and status automatically after Run Check Now", async () => {
    let completed = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/monitors/mon-1" && (!init?.method || init.method === "GET")) {
        return mockJsonResponse({
          id: "mon-1",
          name: "Checkout API",
          url: "https://api.example.com/health",
          method: "GET",
          interval_seconds: 60,
          timeout_seconds: 5,
          expected_status_codes: [200],
          latency_threshold_ms: 500,
          failure_threshold: 2,
          recovery_threshold: 1,
          status: completed ? "up" : "pending",
          is_paused: false,
          consecutive_failures: 0,
          consecutive_successes: completed ? 1 : 0,
          last_checked_at: completed ? "2026-12-11T08:01:00Z" : null,
          next_check_at: "2026-12-11T08:02:00Z",
          last_status_code: completed ? 200 : null,
          last_response_time_ms: completed ? 95 : null,
          last_error: null,
          created_at: "2026-12-11T08:00:00Z",
          updated_at: "2026-12-11T08:01:00Z",
        });
      }
      if (url === "/api/v1/monitors/mon-1/summary") {
        return mockJsonResponse({
          total_checks: completed ? 1 : 0,
          successful_checks: completed ? 1 : 0,
          uptime_percentage: completed ? 100 : null,
          avg_response_time_ms: completed ? 95 : null,
          p95_response_time_ms: completed ? 95 : null,
        });
      }
      if (url.startsWith("/api/v1/monitors/mon-1/checks")) {
        return mockJsonResponse({
          items: completed
            ? [
                {
                  id: "chk-new",
                  monitor_id: "mon-1",
                  checked_at: "2026-12-11T08:01:00Z",
                  success: true,
                  is_degraded: false,
                  status_code: 200,
                  response_time_ms: 95,
                  response_size_bytes: 64,
                  error_category: null,
                  error_detail: null,
                },
              ]
            : [],
          total: completed ? 1 : 0,
          page: 1,
          page_size: 25,
          total_pages: completed ? 1 : 0,
        });
      }
      if (url.startsWith("/api/v1/monitors/mon-1/incidents")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 15, total_pages: 0 });
      }
      if (url === "/api/v1/monitors/mon-1/risk") {
        return mockJsonResponse({
          monitor_id: "mon-1",
          risk_score: 0.1,
          risk_level: "low",
          is_anomalous: false,
          contributing_factors: ["Nominal"],
          model_version: "1.0.0",
          evaluated_checks: completed ? 1 : 0,
          recommended_action: "No action needed",
        });
      }
      if (url === "/api/v1/monitors/mon-1/trigger-check" && init?.method === "POST") {
        return mockJsonResponse({ message: "Check queued for execution" });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/monitors/mon-1"]}>
        <Routes>
          <Route path="/monitors/:monitorId" element={<MonitorDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    await flushMicrotasks();
    expect(screen.getByText("PENDING")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /run check now/i }));
    await flushMicrotasks();
    expect(screen.getByRole("button", { name: /checking\.\.\./i })).toBeDisabled();
    expect(screen.getByText(/waiting for probe result/i)).toBeInTheDocument();

    completed = true;
    await advanceAndFlush(1000);

    expect(screen.getByText(/check succeeded \(http 200, 95 ms\)/i)).toBeInTheDocument();
    expect(screen.getByText("100%")).toBeInTheDocument();
    expect(screen.getAllByText("UP").length).toBeGreaterThan(0);
  });

  it("IncidentsPage transitions OPEN incident to RESOLVED automatically without refresh", async () => {
    let resolved = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith("/api/v1/incidents")) {
        return mockJsonResponse({
          items: [
            {
              id: "inc-1",
              monitor_id: "mon-1",
              monitor_name: "Billing API",
              status: resolved ? "resolved" : "open",
              incident_type: "availability",
              trigger_condition: "2 consecutive failed check(s): timeout",
              opening_check_id: "chk-1",
              closing_check_id: resolved ? "chk-2" : null,
              started_at: "2026-12-11T08:00:00Z",
              resolved_at: resolved ? "2026-12-11T08:01:35Z" : null,
              duration_seconds: resolved ? 95 : null,
              failure_count: 2,
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
          total_pages: 1,
        });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <IncidentsPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    expect(screen.getByText("OPEN", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getAllByText("Ongoing")).toHaveLength(2);

    resolved = true;
    await advanceAndFlush(3000);

    expect(screen.getByText("RESOLVED", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.queryByText("Ongoing")).not.toBeInTheDocument();
    expect(screen.getByText("1m 35s")).toBeInTheDocument();
    expect(screen.getByText(/incident resolved for billing api/i)).toBeInTheDocument();
  });

  it("NotificationsPage polls queued test notification until SENT or FAILED without refresh", async () => {
    let eventsList: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/notifications/channels") {
        return mockJsonResponse([
          {
            id: "chan-1",
            name: "Slack Ops",
            provider: "slack",
            is_enabled: true,
            masked_destination: "https://hooks.slack.com/****ABCD",
            created_at: "2026-12-11T08:00:00Z",
            updated_at: "2026-12-11T08:00:00Z",
          },
        ]);
      }
      if (url.startsWith("/api/v1/notifications/events")) {
        return mockJsonResponse({
          items: eventsList,
          total: eventsList.length,
          page: 1,
          page_size: 20,
          total_pages: eventsList.length > 0 ? 1 : 0,
        });
      }
      if (url === "/api/v1/notifications/channels/chan-1/test" && init?.method === "POST") {
        const nextId = eventsList.length === 0 ? "ev-1" : "ev-2";
        const queuedEv = {
          id: nextId,
          channel_id: "chan-1",
          incident_id: null,
          monitor_id: null,
          event_type: "test",
          status: "queued",
          attempts: 0,
          error_message: null,
          payload_summary: `Test Notification (Slack Ops) | slack | Manual test check`,
          created_at: "2026-12-11T08:01:00Z",
          sent_at: null,
        };
        eventsList = [queuedEv, ...eventsList];
        return mockJsonResponse(queuedEv);
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <NotificationsPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    fireEvent.click(screen.getByRole("button", { name: /^test$/i }));
    await flushMicrotasks();

    expect(screen.getByText("QUEUED")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /testing\.\.\./i })).toBeDisabled();

    // Worker completes delivery with SENT
    eventsList = [
      {
        ...eventsList[0],
        status: "sent",
        attempts: 1,
        sent_at: "2026-12-11T08:01:01Z",
      },
    ];
    await advanceAndFlush(1000);

    expect(screen.getByText("SENT")).toBeInTheDocument();
    expect(
      screen.getByText(/test notification delivered successfully to slack ops/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^test$/i })).toBeEnabled();

    // Second test fails in worker
    fireEvent.click(screen.getByRole("button", { name: /^test$/i }));
    await flushMicrotasks();

    eventsList = [
      {
        ...eventsList[0],
        status: "failed",
        attempts: 1,
        error_message: "slack returned HTTP 404",
      },
      eventsList[1],
    ];
    await advanceAndFlush(1000);

    expect(screen.getByText("FAILED")).toBeInTheDocument();
    expect(screen.getByText("slack returned HTTP 404")).toBeInTheDocument();
    expect(
      screen.getByText(/test notification failed for slack ops: slack returned http 404/i)
    ).toBeInTheDocument();
  });

  it("RemediationPage polls queued test webhook until SUCCEEDED or FAILED without refresh", async () => {
    let eventsList: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/remediations") {
        return mockJsonResponse([
          {
            id: "rem-1",
            monitor_id: "mon-1",
            monitor_name: "Demo Service",
            name: "Restart Demo",
            masked_webhook_url: "http://demo-target:8090/****iate",
            is_enabled: true,
            confirmed_by_user: true,
            confirmed_at: "2026-12-11T08:00:00Z",
            trigger_on: "down",
            cooldown_seconds: 300,
            max_actions_per_hour: 6,
            timeout_seconds: 5,
            last_triggered_at: null,
            created_at: "2026-12-11T08:00:00Z",
            updated_at: "2026-12-11T08:00:00Z",
          },
        ]);
      }
      if (url.startsWith("/api/v1/remediations/events")) {
        return mockJsonResponse({
          items: eventsList,
          total: eventsList.length,
          page: 1,
          page_size: 20,
          total_pages: eventsList.length > 0 ? 1 : 0,
        });
      }
      if (url.startsWith("/api/v1/monitors")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 100, total_pages: 0 });
      }
      if (url === "/api/v1/remediations/rem-1/test" && init?.method === "POST") {
        const nextId = eventsList.length === 0 ? "rev-1" : "rev-2";
        const queuedEv = {
          id: nextId,
          event_id: "pub-" + nextId,
          remediation_config_id: "rem-1",
          monitor_id: "mon-1",
          incident_id: null,
          trigger_reason: "Manual remediation webhook test",
          status: "queued",
          http_status_code: null,
          attempts: 0,
          response_summary: null,
          created_at: "2026-12-11T08:01:00Z",
          completed_at: null,
        };
        eventsList = [queuedEv, ...eventsList];
        return mockJsonResponse(queuedEv);
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <RemediationPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    fireEvent.click(screen.getByRole("button", { name: /^test$/i }));
    await flushMicrotasks();

    expect(screen.getByText("QUEUED")).toBeInTheDocument();
    expect(screen.getByText("Processing...")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /testing\.\.\./i })).toBeDisabled();

    // Worker succeeds
    eventsList = [
      {
        ...eventsList[0],
        status: "succeeded",
        http_status_code: 200,
        attempts: 1,
        response_summary: "service restarted",
        completed_at: "2026-12-11T08:01:01Z",
      },
    ];
    await advanceAndFlush(1000);

    expect(screen.getByText("SUCCEEDED")).toBeInTheDocument();
    expect(screen.getByText("service restarted")).toBeInTheDocument();
    expect(
      screen.getByText(
        /test remediation succeeded for restart demo \(http 200 — service restarted\)/i
      )
    ).toBeInTheDocument();

    // Second test fails
    fireEvent.click(screen.getByRole("button", { name: /^test$/i }));
    await flushMicrotasks();

    eventsList = [
      {
        ...eventsList[0],
        status: "failed",
        http_status_code: 502,
        attempts: 2,
        response_summary: "HTTP 502: Bad Gateway",
        completed_at: "2026-12-11T08:01:05Z",
      },
      eventsList[1],
    ];
    await advanceAndFlush(1000);

    expect(screen.getByText("FAILED")).toBeInTheDocument();
    expect(screen.getByText("HTTP 502: Bad Gateway")).toBeInTheDocument();
    expect(
      screen.getByText(/test remediation failed for restart demo \(failed\)/i)
    ).toBeInTheDocument();
  });

  it("SettingsPage auto-refreshes audit log and updates profile without reload", async () => {
    let logs = [
      {
        id: "log-1",
        user_id: "u-1",
        action: "auth.login",
        resource_type: "user",
        resource_id: "u-1",
        outcome: "success",
        ip_address: "127.0.0.1",
        details: null,
        created_at: "2026-12-11T08:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/auth/me" && (!init?.method || init.method === "GET")) {
        return mockJsonResponse({
          id: "u-1",
          email: "ops@example.com",
          full_name: "Ops Lead",
          is_active: true,
          default_check_interval_seconds: 60,
          default_timeout_seconds: 5,
          created_at: "2026-12-11T07:00:00Z",
        });
      }
      if (url === "/api/v1/auth/me" && init?.method === "PATCH") {
        return mockJsonResponse({
          id: "u-1",
          email: "ops@example.com",
          full_name: "Ops Lead Updated",
          is_active: true,
          default_check_interval_seconds: 30,
          default_timeout_seconds: 5,
          created_at: "2026-12-11T07:00:00Z",
        });
      }
      if (url.startsWith("/api/v1/audit-logs")) {
        return mockJsonResponse({
          items: logs,
          total: logs.length,
          page: 1,
          page_size: 15,
          total_pages: 1,
        });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <AuthProvider>
        <SettingsPage />
      </AuthProvider>
    );

    await flushMicrotasks();
    expect(screen.getByText("auth.login")).toBeInTheDocument();

    logs = [
      {
        id: "log-2",
        user_id: "u-1",
        action: "monitor.create",
        resource_type: "monitor",
        resource_id: "mon-1234",
        outcome: "success",
        ip_address: "127.0.0.1",
        details: null,
        created_at: "2026-12-11T08:00:10Z",
      },
      ...logs,
    ];
    await advanceAndFlush(10000);

    expect(screen.getByText("monitor.create")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /save settings/i }));
    await flushMicrotasks();

    expect(screen.getByText(/account settings saved/i)).toBeInTheDocument();
  });

  it("API client deduplicates concurrent refresh calls on 401", async () => {
    let refreshCount = 0;
    let firstAttempt = true;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v1/auth/refresh") {
        refreshCount += 1;
        firstAttempt = false;
        return mockJsonResponse({ access_token: "new" }, 200);
      }
      if (url === "/api/v1/monitors/overview") {
        if (firstAttempt) {
          return mockJsonResponse({ detail: "Expired" }, 401);
        }
        return mockJsonResponse({
          total_monitors: 0,
          up_monitors: 0,
          down_monitors: 0,
          degraded_monitors: 0,
          paused_monitors: 0,
          pending_monitors: 0,
          open_incidents: 0,
          recent_checks: [],
        });
      }
      if (url === "/api/v1/monitors" || url.startsWith("/api/v1/monitors?")) {
        if (firstAttempt) {
          return mockJsonResponse({ detail: "Expired" }, 401);
        }
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
      }
      return mockJsonResponse({}, 404);
    });

    const [overview, list] = await Promise.all([monitorsApi.overview(), monitorsApi.list({})]);
    expect(overview.total_monitors).toBe(0);
    expect(list.total).toBe(0);
    expect(refreshCount).toBe(1);
  });

  it("MonitorsPage tracks newly created and filtered monitors until completion without refresh", async () => {
    let createdStatus: "pending" | "degraded" | "up" = "pending";
    let lastCheckedAt: string | null = null;
    let lastRt: number | null = null;

    const makeCreatedMonitor = () => ({
      id: "mon-new",
      name: "Slow Gateway",
      url: "https://api.example.com/slow",
      method: "GET",
      interval_seconds: 30,
      timeout_seconds: 5,
      expected_status_codes: [200],
      latency_threshold_ms: 200,
      failure_threshold: 2,
      recovery_threshold: 1,
      status: createdStatus,
      is_paused: false,
      consecutive_failures: 0,
      consecutive_successes: createdStatus === "pending" ? 0 : 1,
      last_checked_at: lastCheckedAt,
      next_check_at: "2026-12-11T08:01:00Z",
      last_status_code: createdStatus === "pending" ? null : 200,
      last_response_time_ms: lastRt,
      last_error: null,
      created_at: "2026-12-11T08:00:00Z",
      updated_at: "2026-12-11T08:00:00Z",
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/monitors" && init?.method === "POST") {
        return mockJsonResponse(makeCreatedMonitor(), 201);
      }
      if (url === "/api/v1/monitors/mon-new" && (!init?.method || init.method === "GET")) {
        return mockJsonResponse(makeCreatedMonitor());
      }
      if (url === "/api/v1/monitors/mon-new/trigger-check" && init?.method === "POST") {
        return mockJsonResponse({ message: "Check queued for execution" });
      }
      if (url.startsWith("/api/v1/monitors") && (!init?.method || init.method === "GET")) {
        const current = makeCreatedMonitor();
        const isPendingFilter = url.includes("status=pending");
        const items =
          lastCheckedAt === null && createdStatus === "pending" && !isPendingFilter
            ? []
            : isPendingFilter && current.status !== "pending"
              ? []
              : [current];
        return mockJsonResponse({
          items,
          total: items.length,
          page: 1,
          page_size: 15,
          total_pages: items.length > 0 ? 1 : 0,
        });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <MonitorsPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    fireEvent.click(screen.getByRole("button", { name: /add monitor/i }));
    fireEvent.change(screen.getByLabelText(/display name/i), {
      target: { value: "Slow Gateway" },
    });
    fireEvent.change(screen.getByLabelText(/http\/https url/i), {
      target: { value: "https://api.example.com/slow" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save monitor/i }));
    await flushMicrotasks();

    expect(
      screen.getByText(/monitor "slow gateway" created — waiting for initial check result/i)
    ).toBeInTheDocument();

    createdStatus = "degraded";
    lastCheckedAt = "2026-12-11T08:00:02Z";
    lastRt = 350;
    await advanceAndFlush(1000);

    expect(screen.getByText("DEGRADED", { selector: ".badge" })).toBeInTheDocument();
    expect(
      screen.getByText(/slow gateway: check completed \(degraded · http 200, 350 ms\)/i)
    ).toBeInTheDocument();

    // Filter to pending only -> empty, reset back to pending, trigger check, then monitor leaves filter
    createdStatus = "pending";
    lastCheckedAt = null;
    lastRt = null;
    fireEvent.change(screen.getByLabelText(/filter by state/i), {
      target: { value: "pending" },
    });
    await flushMicrotasks();
    expect(screen.getByText("PENDING", { selector: ".badge" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^check$/i }));
    await flushMicrotasks();

    createdStatus = "up";
    lastCheckedAt = "2026-12-11T08:00:05Z";
    lastRt = 72;
    await advanceAndFlush(1000);

    expect(
      screen.getByText(/slow gateway: check succeeded \(http 200, 72 ms\)/i)
    ).toBeInTheDocument();
  });

  it("NotificationsPage gracefully times out long-queued test without leaving button stuck", async () => {
    const queuedEv = {
      id: "ev-slow",
      channel_id: "chan-1",
      incident_id: null,
      monitor_id: null,
      event_type: "test",
      status: "queued",
      attempts: 0,
      error_message: null,
      payload_summary: "Test Notification (Console) | console | Manual test check",
      created_at: "2026-12-11T08:01:00Z",
      sent_at: null,
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/notifications/channels") {
        return mockJsonResponse([
          {
            id: "chan-1",
            name: "Console",
            provider: "console",
            is_enabled: true,
            masked_destination: "console://local-log",
            created_at: "2026-12-11T08:00:00Z",
            updated_at: "2026-12-11T08:00:00Z",
          },
        ]);
      }
      if (url.startsWith("/api/v1/notifications/events")) {
        return mockJsonResponse({
          items: [queuedEv],
          total: 1,
          page: 1,
          page_size: 20,
          total_pages: 1,
        });
      }
      if (url === "/api/v1/notifications/channels/chan-1/test" && init?.method === "POST") {
        return mockJsonResponse(queuedEv);
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <NotificationsPage />
      </MemoryRouter>
    );

    await flushMicrotasks();
    fireEvent.click(screen.getByRole("button", { name: /^test$/i }));
    await flushMicrotasks();
    expect(screen.getByRole("button", { name: /testing\.\.\./i })).toBeDisabled();

    // Advance past ASYNC_WAIT_TIMEOUT_MS (30s)
    await advanceAndFlush(32000);

    expect(
      screen.getByText(/test notification for console is still queued in the background worker/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^test$/i })).toBeEnabled();
  });

  it("LoginRegisterPage signs in and renders Overview without manual refresh", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/auth/me") {
        return mockJsonResponse({ detail: "Unauthorized" }, 401);
      }
      if (url === "/api/v1/auth/refresh") {
        return mockJsonResponse({ detail: "No refresh token" }, 401);
      }
      if (url === "/api/v1/auth/login" && init?.method === "POST") {
        return mockJsonResponse({
          user: {
            id: "u-1",
            email: "ops@example.com",
            full_name: "Ops User",
            is_active: true,
            default_check_interval_seconds: 60,
            default_timeout_seconds: 5,
            created_at: "2026-12-11T08:00:00Z",
          },
          access_token: "tok",
          token_type: "bearer",
          expires_in_seconds: 900,
        });
      }
      if (url === "/api/v1/monitors/overview") {
        return mockJsonResponse({
          total_monitors: 2,
          up_monitors: 2,
          down_monitors: 0,
          degraded_monitors: 0,
          paused_monitors: 0,
          pending_monitors: 0,
          open_incidents: 0,
          recent_checks: [],
        });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/login"]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    );

    await flushMicrotasks();
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "ops@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: "StrongPassword123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^sign in$/i }));
    await flushMicrotasks();

    expect(screen.getByRole("heading", { name: /overview/i })).toBeInTheDocument();
    expect(screen.getByText("Ops User")).toBeInTheDocument();
  });
});

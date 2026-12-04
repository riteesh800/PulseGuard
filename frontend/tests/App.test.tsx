import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/context/AuthContext";
import { MonitorDetailPage } from "../src/pages/MonitorDetailPage";
import { MonitorsPage } from "../src/pages/MonitorsPage";
import { NotificationsPage } from "../src/pages/NotificationsPage";
import { OverviewPage } from "../src/pages/OverviewPage";
import { RemediationPage } from "../src/pages/RemediationPage";

function mockJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("PulseGuard Frontend", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated users to login and validates inputs", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return mockJsonResponse({ detail: "Authentication required" }, 401);
      }
      if (url.endsWith("/api/v1/auth/refresh")) {
        return mockJsonResponse({ detail: "Refresh token missing" }, 401);
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/monitors"]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByRole("heading", { name: /pulseguard/i })).toBeInTheDocument();
    expect(await screen.findByLabelText(/email address/i)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /^sign in$/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/email and password are required/i);
  });

  it("renders real overview data without fake numbers and handles empty & error states", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      mockJsonResponse({
        total_monitors: 3,
        up_monitors: 2,
        down_monitors: 1,
        degraded_monitors: 0,
        paused_monitors: 0,
        pending_monitors: 0,
        open_incidents: 1,
        recent_checks: [],
      })
    );

    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>
    );

    expect(screen.getByText(/loading dashboard overview/i)).toBeInTheDocument();
    expect(await screen.findByText(/no checks recorded yet/i)).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText(/open incidents/i)).toBeInTheDocument();

    // Error state on failed fetch
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      mockJsonResponse({ detail: "Database unavailable" }, 503)
    );
    await userEvent.setup().click(screen.getByRole("button", { name: /refresh/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Database unavailable");
  });

  it("creates monitors and displays server SSRF validation errors", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.startsWith("/api/v1/monitors") && (!init?.method || init.method === "GET")) {
        return mockJsonResponse({
          items: [],
          total: 0,
          page: 1,
          page_size: 15,
          total_pages: 0,
        });
      }
      if (url === "/api/v1/monitors" && init?.method === "POST") {
        return mockJsonResponse(
          { detail: "Destination resolves to a non-public or restricted IP range" },
          422
        );
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <MonitorsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/no monitors found/i)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /add monitor/i }));
    await user.type(screen.getByLabelText(/display name/i), "Local Probe");
    await user.type(screen.getByLabelText(/http\/https url/i), "http://127.0.0.1/");
    await user.click(screen.getByRole("button", { name: /save monitor/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/non-public or restricted IP/i);
    expect(fetchMock).toHaveBeenCalled();
  });

  it("displays masked notification destinations without exposing raw secrets", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/notifications/channels")) {
        return mockJsonResponse([
          {
            id: "chan-1",
            name: "Slack Ops",
            provider: "slack",
            is_enabled: true,
            masked_destination: "https://hooks.slack.com/****ABCD",
            created_at: "2026-11-28T10:00:00Z",
            updated_at: "2026-11-28T10:00:00Z",
          },
        ]);
      }
      if (url.startsWith("/api/v1/notifications/events")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <NotificationsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Slack Ops")).toBeInTheDocument();
    expect(screen.getByText("https://hooks.slack.com/****ABCD")).toBeInTheDocument();
  });

  it("requires explicit user confirmation before enabling remediation", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/v1/remediations") {
        return mockJsonResponse([
          {
            id: "rem-1",
            monitor_id: "mon-1",
            monitor_name: "Demo Service",
            name: "Restart Demo",
            masked_webhook_url: "http://demo-target:8090/****iate",
            is_enabled: false,
            confirmed_by_user: false,
            confirmed_at: null,
            trigger_on: "down",
            cooldown_seconds: 300,
            max_actions_per_hour: 6,
            timeout_seconds: 5,
            last_triggered_at: null,
            created_at: "2026-11-28T10:00:00Z",
            updated_at: "2026-11-28T10:00:00Z",
          },
        ]);
      }
      if (url.startsWith("/api/v1/remediations/events")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
      }
      if (url.startsWith("/api/v1/monitors")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 100, total_pages: 0 });
      }
      if (url === "/api/v1/remediations/rem-1/enable" && init?.method === "POST") {
        return mockJsonResponse({ id: "rem-1", is_enabled: true });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter>
        <RemediationPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Restart Demo")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /^enable$/i }));

    const confirmBtn = screen.getByRole("button", { name: /confirm & enable remediation/i });
    expect(confirmBtn).toBeDisabled();

    await user.click(screen.getByRole("checkbox"));
    expect(confirmBtn).toBeEnabled();
    await user.click(confirmBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/remediations/rem-1/enable",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("renders ML anomaly and outage risk assessment on monitor detail page", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v1/monitors/mon-1") {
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
          status: "up",
          is_paused: false,
          consecutive_failures: 0,
          consecutive_successes: 3,
          last_checked_at: "2026-12-04T10:00:00Z",
          next_check_at: "2026-12-04T10:01:00Z",
          last_status_code: 200,
          last_response_time_ms: 120,
          last_error: null,
          created_at: "2026-12-04T09:00:00Z",
          updated_at: "2026-12-04T10:00:00Z",
        });
      }
      if (url === "/api/v1/monitors/mon-1/summary") {
        return mockJsonResponse({
          total_checks: 5,
          successful_checks: 5,
          uptime_percentage: 100,
          avg_response_time_ms: 120,
          p95_response_time_ms: 150,
        });
      }
      if (url.startsWith("/api/v1/monitors/mon-1/checks")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 25, total_pages: 0 });
      }
      if (url.startsWith("/api/v1/monitors/mon-1/incidents")) {
        return mockJsonResponse({ items: [], total: 0, page: 1, page_size: 15, total_pages: 0 });
      }
      if (url === "/api/v1/monitors/mon-1/risk") {
        return mockJsonResponse({
          monitor_id: "mon-1",
          risk_score: 0.12,
          risk_level: "low",
          is_anomalous: false,
          contributing_factors: ["Latency, status codes, and payload size within nominal baseline"],
          model_version: "1.0.0",
          evaluated_checks: 5,
          recommended_action: "No action needed; endpoint operating within baseline",
        });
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

    expect(await screen.findByText(/ml anomaly & outage risk assessment/i)).toBeInTheDocument();
    expect(screen.getByText(/12% risk/i)).toBeInTheDocument();
    expect(screen.getByText(/nominal baseline/i)).toBeInTheDocument();
  });
});

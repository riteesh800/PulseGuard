import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  Bell,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import { useAuth } from "../context/auth-context";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/monitors", label: "Monitors", icon: Activity },
  { to: "/incidents", label: "Incidents", icon: AlertTriangle },
  { to: "/notifications", label: "Notifications", icon: Bell },
  { to: "/remediation", label: "Remediation", icon: Wrench },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function Layout() {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="app-shell">
      <div className="mobile-topbar">
        <div className="brand">
          <ShieldAlert size={20} color="#38bdf8" />
          <span>PulseGuard</span>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          <Menu size={18} />
          Menu
        </button>
      </div>

      <aside className={`sidebar ${menuOpen ? "open" : ""}`} aria-label="Primary navigation">
        <div className="brand">
          <ShieldAlert size={22} color="#38bdf8" />
          <span>PulseGuard</span>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
              onClick={() => setMenuOpen(false)}
            >
              <Icon size={17} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div style={{ fontSize: "0.84rem" }}>
            <div style={{ fontWeight: 600 }}>{user?.full_name}</div>
            <div style={{ color: "var(--text-secondary)", wordBreak: "break-word" }}>
              {user?.email}
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={() => void logout()}>
            <LogOut size={15} />
            Sign out
          </button>
        </div>
      </aside>

      <main className="main-area">
        <div className="content">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { LayoutGrid, Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { useHealthState } from "../health.js";
import { LAB_META } from "../labs/meta.js";
import { Brand, Led } from "./ui.jsx";

const STORE = "sidebar.collapsed";

/** App frame: a persistent sidebar to switch between the labs, and the page on the right. */
export default function Shell() {
  const health = useHealthState();
  const { pathname } = useLocation();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(STORE) === "1");
  const [open, setOpen] = useState(false); // drawer on small screens

  useEffect(() => localStorage.setItem(STORE, collapsed ? "1" : "0"), [collapsed]);
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const running = LAB_META.filter((l) => health[l.id]).length;
  const checked = LAB_META.every((l) => health[l.id] !== undefined);
  const allUp = checked ? running === LAB_META.length : undefined;
  const summary = checked ? `${running} of ${LAB_META.length} services running` : "Checking services…";

  return (
    <div className={`shell ${collapsed ? "collapsed" : ""} ${open ? "drawer-open" : ""}`}>
      <header className="mobilebar">
        <button type="button" className="icon-btn" aria-label="Open navigation" onClick={() => setOpen(true)}>
          <Menu size={20} />
        </button>
        <Brand />
      </header>
      {open && <div className="scrim" onClick={() => setOpen(false)} aria-hidden />}

      <aside className="sidebar" aria-label="Labs">
        <div className="sidebar-head">
          <Brand />
          <button type="button" className="icon-btn sidebar-toggle" onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
          <button type="button" className="icon-btn sidebar-close" onClick={() => setOpen(false)} aria-label="Close navigation">
            <X size={18} />
          </button>
        </div>

        <nav className="nav">
          <NavLink to="/" end className="nav-item" title="Overview">
            <span className="nav-icon"><LayoutGrid size={18} aria-hidden /></span>
            <span className="nav-text"><strong>Overview</strong></span>
          </NavLink>

          <p className="nav-label">Labs</p>
          {LAB_META.map((lab) => {
            const Icon = lab.icon;
            return (
              <NavLink key={lab.id} to={lab.path} className="nav-item" title={`Lab ${lab.n}: ${lab.title}`}>
                <span className="nav-icon">
                  <Icon size={18} aria-hidden />
                  <span className="nav-dot"><Led state={health[lab.id]} /></span>
                </span>
                <span className="nav-text">
                  <strong>{lab.name}</strong>
                  <small>Lab {lab.n} · {lab.pattern}</small>
                </span>
                <span className="nav-led"><Led state={health[lab.id]} /></span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-foot" title={summary}>
          <Led state={allUp} />
          <span>{summary}</span>
        </div>
      </aside>

      <main className="shell-main">
        <Outlet />
      </main>
    </div>
  );
}

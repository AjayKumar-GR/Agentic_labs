import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { api } from "../api.js";
import { useHealthState } from "../health.js";
import { Brand, Led } from "../components/ui.jsx";
import { LAB_META } from "./meta.js";

// One live figure per lab, read from that lab's own service.
const FIGURES = {
  lab1: async () => ({ value: (await api.get("lab1", "/reports")).length, label: "reports saved" }),
  lab2: async () => ({ value: (await api.get("lab2", "/status")).permit_count, label: "permit records" }),
  lab3: async () => {
    const m = (await api.get("lab3", "/dashboard")).metrics;
    return { value: m.total_open, label: `open work orders, ${m.safety_critical} safety critical` };
  },
  lab4: async () => ({ value: (await api.get("lab4", "/documents")).length, label: "documents generated" }),
  lab5: async () => ({ value: (await api.get("lab5", "/registry")).length, label: "MCP servers registered" }),
};

export default function Home() {
  const health = useHealthState();
  const [figures, setFigures] = useState({});
  useEffect(() => {
    LAB_META.forEach(async (lab) => {
      try {
        const f = await FIGURES[lab.id]();
        setFigures((x) => ({ ...x, [lab.id]: f }));
      } catch {
        setFigures((x) => ({ ...x, [lab.id]: null }));
      }
    });
  }, []);

  const running = LAB_META.filter((l) => health[l.id]).length;
  const checked = LAB_META.every((l) => health[l.id] !== undefined);

  return (
    <div className="home">
      <header className="appbar">
        <div className="appbar-inner">
          <Brand />
          <div className="appbar-end">
            <span className="appbar-services">
              <Led state={checked ? running === LAB_META.length : undefined} />
              {checked ? `${running} of ${LAB_META.length} lab services running` : "Checking lab services…"}
            </span>
          </div>
        </div>
      </header>

      <div className="home-body">
        <div className="home-intro">
          <h1>Choose a lab</h1>
          <p>
            Five AI agents for plant operations and county services. Each lab opens in its own workspace with its own
            agent, data and settings.
          </p>
        </div>

        <ul className="launcher">
          {LAB_META.map((lab) => {
            const Icon = lab.icon;
            const f = figures[lab.id];
            return (
              <li key={lab.id}>
                <Link to={lab.path} className="tile">
                  <span className="tile-top">
                    <span className="tile-icon"><Icon size={20} aria-hidden /></span>
                    <span className="tile-lab">Lab {lab.n}</span>
                    <Led state={health[lab.id]} />
                  </span>
                  <span className="tile-title">{lab.title}</span>
                  <span className="tile-summary">{lab.summary}</span>
                  <span className="tile-foot">
                    <span className="tile-figure">
                      {f === undefined ? (
                        <span className="muted">Loading…</span>
                      ) : f === null ? (
                        <span className="muted">Service offline</span>
                      ) : (
                        <>
                          <strong>{f.value ?? "—"}</strong> {f.label}
                        </>
                      )}
                    </span>
                    <span className="tile-open">
                      Open <ArrowUpRight size={15} aria-hidden />
                    </span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

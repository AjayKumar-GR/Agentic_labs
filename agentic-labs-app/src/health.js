import { createContext, useContext, useEffect, useState } from "react";
import { LAB_META } from "./labs/meta.js";

export const HealthContext = createContext({});
export const useHealthState = () => useContext(HealthContext);

/** Polls each lab service so the app can show which ones are running. */
export function useHealth() {
  const [health, setHealth] = useState({});
  useEffect(() => {
    let alive = true;
    const check = () =>
      LAB_META.forEach(async (lab) => {
        let ok = false;
        try {
          ok = (await fetch(`/api/${lab.id}/health`)).ok;
        } catch {
          ok = false;
        }
        if (alive) setHealth((h) => (h[lab.id] === ok ? h : { ...h, [lab.id]: ok }));
      });
    check();
    const t = setInterval(check, 10000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);
  return health;
}

import { useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { HealthContext, useHealth } from "./health.js";
import { LAB_META } from "./labs/meta.js";
import Shell from "./components/Shell.jsx";
import Home from "./labs/Home.jsx";
import Lab1 from "./labs/Lab1.jsx";
import Lab2 from "./labs/Lab2.jsx";
import Lab3 from "./labs/Lab3.jsx";
import Lab4 from "./labs/Lab4.jsx";
import Lab5 from "./labs/Lab5.jsx";

const PAGES = { lab1: Lab1, lab2: Lab2, lab3: Lab3, lab4: Lab4, lab5: Lab5 };

export default function App() {
  const health = useHealth();
  const { pathname } = useLocation();
  const lab = LAB_META.find((l) => l.path === pathname);

  useEffect(() => {
    window.scrollTo(0, 0);
    document.title = lab ? `${lab.title} | Agentic Labs` : "Agentic Labs";
  }, [pathname, lab]);

  return (
    <HealthContext.Provider value={health}>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/" element={<Home />} />
          {LAB_META.map((l) => {
            const Page = PAGES[l.id];
            return <Route key={l.id} path={l.path} element={<Page meta={l} />} />;
          })}
          <Route path="*" element={<Home />} />
        </Route>
      </Routes>
    </HealthContext.Provider>
  );
}

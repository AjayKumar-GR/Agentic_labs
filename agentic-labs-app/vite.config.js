import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { LABS } from "./labs.config.js";

// /api/lab3/dashboard -> http://127.0.0.1:8103/dashboard
const proxy = Object.fromEntries(
  LABS.map((lab) => [
    `/api/${lab.id}`,
    {
      target: `http://127.0.0.1:${lab.port}`,
      changeOrigin: true,
      rewrite: (p) => p.replace(new RegExp(`^/api/${lab.id}`), "") || "/",
      timeout: 15 * 60 * 1000,
      proxyTimeout: 15 * 60 * 1000,
    },
  ]),
);

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
});

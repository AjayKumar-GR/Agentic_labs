// Starts the five lab API services (each with its own lab's .venv Python)
// and then the React app. Ctrl+C stops everything.
//
//   npm start                  -> services + Vite dev server (http://localhost:5173)
//   npm start -- --preview     -> services + built app (run `npm run build` first)
//   npm run services           -> services only
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { LABS } from "../labs.config.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const appDir = path.resolve(here, "..");
const labsRoot = path.resolve(appDir, "..");
const args = process.argv.slice(2);
const children = [];
const colors = [36, 33, 35, 32, 34, 37];

function prefixed(stream, tag, color) {
  let buf = "";
  stream.on("data", (chunk) => {
    buf += chunk.toString();
    const lines = buf.split(/\r?\n/);
    buf = lines.pop();
    for (const line of lines) if (line.trim()) console.log(`\x1b[${color}m[${tag}]\x1b[0m ${line}`);
  });
}

function run(tag, color, command, cmdArgs, options) {
  const child = spawn(command, cmdArgs, { ...options, stdio: ["ignore", "pipe", "pipe"] });
  prefixed(child.stdout, tag, color);
  prefixed(child.stderr, tag, color);
  child.on("exit", (code) => {
    if (!shuttingDown) console.log(`\x1b[31m[${tag}] stopped (exit code ${code})\x1b[0m`);
  });
  children.push(child);
  return child;
}

let shuttingDown = false;
function shutdown() {
  if (shuttingDown) return;
  shuttingDown = true;
  for (const c of children) {
    if (process.platform === "win32") spawn("taskkill", ["/pid", String(c.pid), "/T", "/F"], { stdio: "ignore" });
    else c.kill("SIGTERM");
  }
  setTimeout(() => process.exit(0), 500);
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

// Refuse to start if another copy of the app (or anything else) already holds our ports.
const portFree = (port, host) =>
  new Promise((resolve) => {
    const srv = net.createServer();
    srv.once("error", (err) => resolve(err.code !== "EADDRINUSE")); // e.g. no IPv6 on this machine
    srv.once("listening", () => srv.close(() => resolve(true)));
    srv.listen(port, host);
  });
const webPort = args.includes("--preview") ? 4173 : 5173;
const ports = [...LABS.map((l) => l.port), ...(args.includes("--services-only") ? [] : [webPort])];
const busy = [];
for (const port of ports) {
  if (!(await portFree(port, "127.0.0.1")) || !(await portFree(port, "::1"))) busy.push(port);
}
if (busy.length) {
  console.log(`\x1b[31mPort${busy.length > 1 ? "s" : ""} ${busy.join(", ")} already in use.\x1b[0m`);
  console.log("The app is probably already running in another terminal or preview.");
  console.log(`Open http://localhost:${webPort}, or stop the other copy (Ctrl+C in its terminal) and run npm start again.`);
  process.exit(1);
}

LABS.forEach((lab, i) => {
  const labDir = path.join(labsRoot, lab.folder);
  const python = process.platform === "win32"
    ? path.join(labDir, ".venv", "Scripts", "python.exe")
    : path.join(labDir, ".venv", "bin", "python");
  if (!existsSync(python)) {
    console.log(`\x1b[31m[${lab.id}] no virtual environment at ${python} - create it and install the lab's requirements.txt\x1b[0m`);
    return;
  }
  run(lab.id, colors[i], python, [path.join(appDir, "services", `${lab.id}_service.py`)], {
    cwd: labDir,
    env: { ...process.env, PORT: String(lab.port), PYTHONIOENCODING: "utf-8", PYTHONUNBUFFERED: "1" },
  });
  console.log(`\x1b[${colors[i]}m[${lab.id}]\x1b[0m ${lab.name} -> http://127.0.0.1:${lab.port}`);
});

// Wait until every lab answers /health, so the web app never asks a lab that is still starting.
async function waitForLabs(timeoutMs = 90000) {
  const pending = new Set(LABS.map((l) => l.port));
  const deadline = Date.now() + timeoutMs;
  while (pending.size && Date.now() < deadline && !shuttingDown) {
    await Promise.all([...pending].map(async (port) => {
      try {
        if ((await fetch(`http://127.0.0.1:${port}/health`, { signal: AbortSignal.timeout(1500) })).ok) pending.delete(port);
      } catch { /* not up yet */ }
    }));
    if (pending.size) await new Promise((r) => setTimeout(r, 500));
  }
  if (pending.size) {
    const names = LABS.filter((l) => pending.has(l.port)).map((l) => l.id).join(", ");
    console.log(`\x1b[31mStill not responding: ${names}. Check its messages above. Starting the web app anyway.\x1b[0m`);
  } else {
    console.log("\x1b[32mAll lab services are ready.\x1b[0m");
  }
}

if (!args.includes("--services-only")) {
  console.log("Waiting for the lab services to start…");
  await waitForLabs();
  const vite = path.join(appDir, "node_modules", "vite", "bin", "vite.js");
  run("web", colors[5], process.execPath, [vite, ...(args.includes("--preview") ? ["preview"] : [])], { cwd: appDir });
}

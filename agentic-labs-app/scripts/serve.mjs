// Production mode: builds the web app if needed, then runs the single server (server/main.py),
// which starts the five labs and serves everything on one port.
//
//   npm run serve                 -> http://127.0.0.1:8080   (PORT / HOST / APP_PASSWORD are honoured)
import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const appDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

if (!existsSync(path.join(appDir, "dist", "index.html")) || process.argv.includes("--build")) {
  console.log("Building the web app…");
  const vite = path.join(appDir, "node_modules", "vite", "bin", "vite.js");
  const built = spawnSync(process.execPath, [vite, "build"], { cwd: appDir, stdio: "inherit" });
  if (built.status !== 0) process.exit(built.status ?? 1);
}

// Any Python 3.11+ that has server/requirements.txt installed; LABS_PYTHON overrides.
const candidates = process.platform === "win32" ? [["py", ["-3"]], ["python", []]] : [["python3", []], ["python", []]];
const [command, prefix] = process.env.SERVER_PYTHON
  ? [process.env.SERVER_PYTHON, []]
  : candidates.find(([c, a]) => spawnSync(c, [...a, "--version"], { stdio: "ignore" }).status === 0) || candidates[0];

const child = spawn(command, [...prefix, path.join(appDir, "server", "main.py")], { cwd: appDir, stdio: "inherit" });
const stop = () => (process.platform === "win32" ? spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" }) : child.kill("SIGTERM"));
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
child.on("exit", (code) => process.exit(code ?? 0));

// One place that says which lab lives where (labs.config.json, also read by the Python server).
// Used by the dev launcher and the Vite proxy.
import { readFileSync } from "node:fs";

export const LABS = JSON.parse(readFileSync(new URL("./labs.config.json", import.meta.url), "utf8"));

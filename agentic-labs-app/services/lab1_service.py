"""Lab 1 - Production Shift Report Agent, as a JSON API."""
from __future__ import annotations

import os
from datetime import datetime

from _common import Api, ApiError, enter_lab, require, safe_file, serve

LAB = enter_lab("lab1_ShiftRrportAgent")

from agent.report_agent import generate_shift_report  # noqa: E402

REPORTS = LAB / "reports"
SAMPLES = LAB / "data" / "sample"
api = Api("lab1")


@api.get("/status")
def status(_b, _r):
    return {"api_key": bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
            "model": os.getenv("ANTHROPIC_MODEL") or None}


MAX_FILES = 20
MAX_TOTAL_CHARS = 400_000  # keeps the request well inside one Claude call
SAMPLE_ORDER = ["older_shift.csv", "previous_shift.csv", "current_shift.csv"]


@api.get("/samples")
def samples(_b, _r):
    """Sample shift files, oldest first."""
    return [{"name": n, "text": (SAMPLES / n).read_text(encoding="utf-8-sig")}
            for n in SAMPLE_ORDER if (SAMPLES / n).exists()]


@api.post("/report")
def report(body, _r):
    (files,) = require(body, "files")
    if not isinstance(files, list) or not files:
        raise ApiError("Add at least one shift CSV file.")
    if len(files) > MAX_FILES:
        raise ApiError(f"Too many files: {len(files)}. The limit is {MAX_FILES} per report.")
    pairs = []
    for i, f in enumerate(files, 1):
        text = (f or {}).get("text") if isinstance(f, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise ApiError(f"File {i} is empty.")
        pairs.append((str(f.get("name") or f"file_{i}.csv"), text.lstrip("﻿")))
    if sum(len(t) for _, t in pairs) > MAX_TOTAL_CHARS:
        raise ApiError("The files are too large for one report (about 400 KB of CSV in total). "
                       "Remove some files and try again.")
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise ApiError("ANTHROPIC_API_KEY is missing in lab1_ShiftRrportAgent/.env.")
    if not os.getenv("ANTHROPIC_MODEL", "").strip():
        raise ApiError("ANTHROPIC_MODEL is missing in lab1_ShiftRrportAgent/.env.")
    result = generate_shift_report(pairs)
    if result.get("file_errors"):
        return {"file_errors": result["file_errors"]}
    name = f"shift_report_{datetime.now():%Y%m%d_%H%M%S}.md"
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / name).write_text(result["report"], encoding="utf-8")
    return {**result, "file_name": name}


@api.get("/reports")
def reports(_b, _r):
    files = sorted(REPORTS.glob("shift_report_*.md"), reverse=True)
    return [{"name": f.name, "size": f.stat().st_size,
             "created": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")} for f in files]


@api.get("/reports/{name}")
def report_file(_b, request):
    path = safe_file(REPORTS, request.path_params["name"])
    return {"name": path.name, "content": path.read_text(encoding="utf-8")}


app = api.app()

if __name__ == "__main__":
    serve(app, 8101)

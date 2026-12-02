"""Static validation of generated server code before it is deployed."""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_TOOLS = {"list_tables", "describe_table", "run_select_query"}
ALLOWED_IMPORTS = {"json", "os", "re", "sys", "time", "mcp", "sqlalchemy"}
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "system", "popen", "Popen", "run", "call"}
SECRET_NAMES = ("password", "passwd", "secret", "token", "api_key")


@dataclass
class ValidationReport:
    ok: bool
    errors: list[str] = field(default_factory=list)


def validate_generated_code(server_file: Path, secrets: list[str] | None = None) -> ValidationReport:
    src = Path(server_file).read_text(encoding="utf-8")
    errors: list[str] = []
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return ValidationReport(False, [f"Syntax error: {exc}"])

    for s in secrets or []:
        if s and len(s) >= 3 and s in src:
            errors.append("Generated code contains a credential value.")

    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    missing = REQUIRED_TOOLS - set(funcs)
    if missing:
        errors.append(f"Missing tools: {sorted(missing)}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [(node.module or "").split(".")[0]]
        else:
            mods = []
        for m in mods:
            if m not in ALLOWED_IMPORTS:
                errors.append(f"Disallowed import: {m}")
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name in BANNED_CALLS and name != "run":
                errors.append(f"Disallowed call: {name}()")
        # hard-coded secrets: NAME = "literal"
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str) and node.value.value:
            for t in node.targets:
                if isinstance(t, ast.Name) and any(k in t.id.lower() for k in SECRET_NAMES):
                    errors.append(f"Hard-coded secret in variable '{t.id}'")

    rq = funcs.get("run_select_query")
    if rq is not None and not any(
            isinstance(n, ast.Call) and getattr(n.func, "id", "") == "validate_select"
            for n in ast.walk(rq)):
        errors.append("run_select_query does not call validate_select().")
    if "mode=ro" not in src and "default_transaction_read_only" not in src:
        errors.append("No read-only database connection settings found.")
    return ValidationReport(not errors, errors)

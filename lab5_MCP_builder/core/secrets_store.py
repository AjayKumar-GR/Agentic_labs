"""Stores credentials OUTSIDE generated code, in a per-source env file (gitignored)."""
from __future__ import annotations

import os
from pathlib import Path

from .config import SECRETS_DIR, slugify
from .models import ConnectionParams


def secrets_path(name: str) -> Path:
    return SECRETS_DIR / f"{slugify(name)}.env"


def build_env(p: ConnectionParams) -> dict[str, str]:
    env = {"MCP_DB_DIALECT": "sqlite" if p.db_type == "SQLite" else "postgresql"}
    if p.db_type == "SQLite":
        env["MCP_DB_PATH"] = str(Path(p.database).expanduser().resolve())
    else:
        env.update({
            "MCP_DB_HOST": p.address, "MCP_DB_PORT": str(p.port or 5432),
            "MCP_DB_NAME": p.database, "MCP_DB_USER": p.username,
            "MCP_DB_PASSWORD": p.password,
        })
    return env


def save_secrets(p: ConnectionParams) -> Path:
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    path = secrets_path(p.name)
    path.write_text("".join(f"{k}={v}\n" for k, v in build_env(p).items()), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def load_env_file(path: str | Path) -> dict[str, str]:
    env = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            env[k] = v
    return env

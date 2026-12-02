"""The host application's MCP registry (a JSON file, mcpServers-style)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core.config import REGISTRY_FILE


class RegistrationError(Exception):
    pass


class DuplicateRegistration(RegistrationError):
    pass


class Registry:
    def __init__(self, path: Path = REGISTRY_FILE):
        self.path = Path(path)

    def _load(self) -> dict:
        if not self.path.exists():
            return {"mcpServers": {}}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def list(self) -> dict:
        return self._load()["mcpServers"]

    def get(self, name: str) -> dict | None:
        return self.list().get(name)

    def register(self, name: str, launch: dict, *, connection_ok: bool, deployed: bool,
                 tools: list[str]) -> dict:
        """Register only after a successful connection test AND deployment; never duplicate."""
        if not connection_ok:
            raise RegistrationError("Refusing to register: connection test has not succeeded.")
        if not deployed:
            raise RegistrationError("Refusing to register: server is not deployed.")
        data = self._load()
        if name in data["mcpServers"]:
            raise DuplicateRegistration(f"'{name}' is already registered.")
        entry = dict(launch, tools=tools, registered_at=datetime.now(timezone.utc).isoformat())
        data["mcpServers"][name] = entry
        self._save(data)
        return entry

    def unregister(self, name: str) -> bool:
        data = self._load()
        existed = data["mcpServers"].pop(name, None) is not None
        self._save(data)
        return existed

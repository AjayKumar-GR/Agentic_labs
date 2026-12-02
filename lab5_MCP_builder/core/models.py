"""Data models. The password is never included in repr/dict output."""
from __future__ import annotations

from dataclasses import dataclass, field

DB_TYPES = ["SQLite", "PostgreSQL"]
DEFAULT_PORTS = {"SQLite": 0, "PostgreSQL": 5432}


@dataclass
class ConnectionParams:
    name: str = ""
    db_type: str = "SQLite"
    host: str = ""        # server / hostname
    ip: str = ""          # optional IP address (used instead of host when given)
    port: int = 0
    database: str = ""    # SQLite: path to file
    username: str = ""
    password: str = field(default="", repr=False)

    @property
    def address(self) -> str:
        return self.ip.strip() or self.host.strip()

    def public_dict(self) -> dict:
        return {
            "name": self.name, "db_type": self.db_type, "host": self.host, "ip": self.ip,
            "port": self.port, "database": self.database, "username": self.username,
            "password": "********" if self.password else "",
        }


@dataclass
class ConnectionResult:
    ok: bool
    status: str            # "Connected" | "Failed"
    message: str
    tables: list[str] = field(default_factory=list)

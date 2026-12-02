"""Central configuration and paths."""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
SECRETS_DIR = DATA_DIR / "secrets"
GENERATED_DIR = ROOT / "generated_servers"
REGISTRY_FILE = ROOT / "registry" / "mcp_registry.json"
SAMPLE_DB = DATA_DIR / "sample_store.db"

MAX_ROWS = int(os.getenv("MCP_MAX_ROWS", "100"))
QUERY_TIMEOUT = int(os.getenv("MCP_QUERY_TIMEOUT", "10"))
PREFER_DOCKER = os.getenv("PREFER_DOCKER", "true").lower() == "true"
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return s or "datasource"

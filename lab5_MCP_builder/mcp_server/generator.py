"""Dynamically generates a read-only MCP server package from validated connection parameters.

Only NON-secret facts (name, limits) are templated into the code. Credentials go to the
secrets env file (core.secrets_store) and reach the server only as environment variables.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core import sql_guard
from core.config import GENERATED_DIR, MAX_ROWS, QUERY_TIMEOUT, slugify
from core.models import ConnectionParams

TEMPLATE = Path(__file__).parent / "server_template.py.tmpl"

DOCKERFILE = """FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py .
# No secrets are baked in: pass MCP_DB_* at run time (--env-file).
CMD ["python", "server.py"]
"""

REQUIREMENTS = "mcp>=1.12,<2\nsqlalchemy>=2.0\npsycopg2-binary>=2.9\n"

LAMBDA_HANDLER = '''"""AWS Lambda entry point (architecture-ready; deployment needs AWS credentials)."""
import json
import server


def handler(event, _context):
    tool = event.get("tool", "run_select_query")
    if tool == "list_tables":
        return {"result": json.loads(server.list_tables())}
    return {"result": json.loads(server.run_select_query(event["sql"], event.get("max_rows", 50)))}
'''


@dataclass
class GeneratedServer:
    slug: str
    directory: Path
    server_file: Path
    image_tag: str


def generate_server(p: ConnectionParams, out_root: Path = GENERATED_DIR) -> GeneratedServer:
    slug = slugify(p.name)
    d = Path(out_root) / slug
    d.mkdir(parents=True, exist_ok=True)
    code = (TEMPLATE.read_text(encoding="utf-8")
            .replace("__GUARD__", Path(sql_guard.__file__).read_text(encoding="utf-8"))
            .replace("__SOURCE_NAME__", slug)
            .replace("__SLUG__", slug)
            .replace("__MAX_ROWS__", str(MAX_ROWS))
            .replace("__TIMEOUT__", str(QUERY_TIMEOUT)))
    server_file = d / "server.py"
    server_file.write_text(code, encoding="utf-8")
    (d / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
    (d / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    (d / "lambda_handler.py").write_text(LAMBDA_HANDLER, encoding="utf-8")
    return GeneratedServer(slug, d, server_file, f"mcp-{slug.replace('_', '-')}")

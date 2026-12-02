# Deployment, Troubleshooting, Demo

## Deployment
- **Docker** (preferred): start Docker Desktop; the app builds `mcp-<name>` and registers
  `docker run -i --rm --env-file … mcp-<name>`. SQLite files are mounted read-only at `/data`;
  `localhost` Postgres hosts are rewritten to `host.docker.internal`.
- **Local process** fallback: used (and labelled) when Docker is unavailable.
- **AWS Lambda**: generated `lambda_handler.py` is ready; publishing needs AWS credentials, `LAMBDA_ROLE_ARN`,
  and VPC access to the DB. Not implemented/faked here.

## Troubleshooting
| Symptom | Fix |
|---|---|
| "Docker daemon is not running" | Start Docker Desktop, or accept the local-process fallback |
| "Invalid username or password" | Re-enter credentials and press Test Connection again |
| "Cannot reach host:port" | Check host/IP, port, firewall, that the DB is running |
| "'x' is already registered" | Click *Replace existing registration* (or Start over) |
| `pip.exe` blocked by policy | Use `python -m pip …` |
| mcp 2.x import error | `requirements.txt` pins `mcp<2` |

## Demo script
1. Open http://localhost:8501, keep the pre-filled SQLite sample, click **Test Connection** (🟢 Connected).
2. Try a wrong path first to see the Failed state and retry.
3. Click **Let the agent do steps 3–6**; watch generate → deploy → register → verify.
4. Final screen shows the tools, real query rows, and 4 refused write attempts.
5. Try `DROP TABLE customers` in the query box — refused.

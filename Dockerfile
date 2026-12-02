# Agentic Labs as one container: build the web app, then run server/main.py, which starts the five
# labs and serves everything on a single port.
#
#   docker build -t agentic-labs .
#   docker run -p 8080:8080 -e ANTHROPIC_API_KEY=sk-ant-... agentic-labs

# ---- 1. build the React app
FROM node:22-alpine AS web
WORKDIR /build
COPY agentic-labs-app/package.json agentic-labs-app/package-lock.json ./
RUN npm ci
COPY agentic-labs-app/index.html agentic-labs-app/vite.config.js agentic-labs-app/labs.config.js agentic-labs-app/labs.config.json ./
COPY agentic-labs-app/src ./src
RUN npm run build

# ---- 2. runtime: one Python environment for the server and all five labs
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOST=0.0.0.0 PORT=8080 LABS_PYTHON=/usr/local/bin/python WEB_DIR=/app/agentic-labs-app/dist
WORKDIR /app

COPY agentic-labs-app/server/requirements.txt agentic-labs-app/server/requirements.txt
RUN pip install -r agentic-labs-app/server/requirements.txt

COPY lab1_ShiftRrportAgent ./lab1_ShiftRrportAgent
COPY Lab2_PermitStatusQueryAgent ./Lab2_PermitStatusQueryAgent
COPY Lab3_Maintenance_Triage_Agent ./Lab3_Maintenance_Triage_Agent
COPY Lab4_Job_Aid_Generator ./Lab4_Job_Aid_Generator
COPY lab5_MCP_builder ./lab5_MCP_builder
COPY agentic-labs-app/server ./agentic-labs-app/server
COPY agentic-labs-app/services ./agentic-labs-app/services
COPY agentic-labs-app/labs.config.json ./agentic-labs-app/labs.config.json
COPY --from=web /build/dist ./agentic-labs-app/dist

# Run as a normal user; it needs to write the labs' data folders.
RUN useradd --create-home --uid 10001 labs && chown -R labs:labs /app
USER labs

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD python -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8080'), timeout=4)"
CMD ["python", "agentic-labs-app/server/main.py"]

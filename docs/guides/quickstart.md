# Quick Start & Installation

## Prerequisites

- **Python**: `3.11+` (`3.13` tested in CI and Docker)
- **Git**: `2.40+`
- **Docker**: Docker Desktop / Engine (for Harbor trial validation and containerized Web UI)
- **Node.js**: `20+` (`22` tested in CI; only needed for native frontend development)
- **LLM API Key** *(optional for replay/export inspection; required only for live `generate` / `improve`)*: `GEMINI_API_KEY` (or OpenAI-compatible key) in `.env`

## Option A — Native Python CLI & Inspection (Fastest)

```bash
git clone https://github.com/rishmore-07/RepoSmith.git
cd RepoSmith

python -m venv .venv
# Linux / macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -e ".[dev]"
cp .env.example .env
reposmith check-env
```

Inspect the verified 5-task export without Docker or LLM calls:

```bash
reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json
reposmith mutate outputs/export/tasks/click-exception-structured-payload --workers 4
```

## Option B — Containerized Web Control Plane (`http://localhost:8050`)

### Linux / macOS

```bash
docker compose build
docker compose up -d
docker compose ps
```

### Windows (OneDrive-Safe TAR Build)

If the repository lives inside a Windows OneDrive folder, standard BuildKit directory scans can fail on cloud placeholder / PAX reparse metadata. Use the included TAR stream builder:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1
docker compose up -d
docker compose ps
```

Open **`http://localhost:8050`** in your browser. Health endpoint: `http://localhost:8050/api/health`.

### Optional Container-Initiated Harbor Mode

Default `docker-compose.yml` runs in **Safe Mode** (no host Docker socket mount). To allow clicking Harbor validation inside the containerized UI on Linux/macOS/WSL2:

```bash
docker compose -f docker-compose.yml -f docker-compose.harbor.yml up -d
```

## Option C — Local Development Mode (Hot Reload)

```bash
# Terminal 1: FastAPI backend on port 8000
uvicorn backend.app:app --reload --port 8000

# Terminal 2: Vite dev server on port 5173 (proxies /api to :8000)
npm --prefix frontend ci
npm --prefix frontend run dev
```

For deeper platform troubleshooting, see [`DEPLOY.md`](../../DEPLOY.md).

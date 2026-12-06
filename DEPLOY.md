# RepoSmith Phase 5 Deployment & Demo Guide

## 1. Local Production Launch (Windows & Linux)

### Prerequisites
- Python `>=3.11` (`3.13` tested), Node.js `>=20` (`v24.18.0` tested), Git, Docker Engine / Docker Desktop (Linux container backend), and `harbor==0.25.0`.
- Copy `.env.example` to `.env` and configure `GEMINI_API_KEY` (and optional `OPENAI_API_KEY`). **Never commit `.env`.**

### Start Backend + Built Frontend (Single Server)
```bash
# 1. Build React TypeScript UI bundle (if modified)
cd frontend && npm install && npm run build && cd ..

# 2. Launch FastAPI production control plane (serving UI + API + SSE)
# Windows PowerShell:
$env:HARBOR_TELEMETRY="0"; .venv\Scripts\uvicorn.exe backend.app:app --host 0.0.0.0 --port 8050
# Linux / macOS:
HARBOR_TELEMETRY=0 .venv/bin/uvicorn backend.app:app --host 0.0.0.0 --port 8050
```
Open: `http://localhost:8050`

### Development Hot-Reload Mode
```bash
# Terminal 1 (Backend):
.venv/Scripts/uvicorn.exe backend.app:app --reload --port 8000
# Terminal 2 (Frontend Vite):
npm --prefix frontend run dev
```

---

## 2. Docker Application Deployment

### Why OneDrive Workspaces Need a Normalized Tar Build Context
When the repository resides inside a Windows OneDrive folder (even with *"Always keep on this device"* enabled), NTFS attaches Microsoft Cloud Files reparse metadata (`Attributes = 525344` / `0x80420`, reparse tag `0x9000A01A`) to tracked files such as `backend/__init__.py`. Docker BuildKit's direct filesystem context walker (`docker build .` or `docker compose up -d --build`) rejects those reparse-tagged entries during `[internal] load build context` with:
```text
ERROR: failed to build: failed to solve: invalid file request backend/__init__.py
```
RepoSmith resolves this **without relocating the project or modifying OneDrive settings** using [`scripts/docker_context.py`](scripts/docker_context.py) and [`scripts/docker-build.ps1`](scripts/docker-build.ps1):
1. Python reads the workspace files directly as clean byte streams into an in-flight normalized PAX/POSIX `tar` stream (`docker build -`), omitting NTFS reparse attributes.
2. `.dockerignore` rules (plus defense-in-depth exclusions for `.env`, `.env.*` except `.env.example`, `*.pem`, `*.key`, `.git`, `.venv`, `venv`, `node_modules`, `__pycache__`, `*_cache`, and scratch run directories) are enforced strictly before streaming.
3. [`docker-compose.yml`](docker-compose.yml) sets `image: reposmith-app:0.1.0` with `pull_policy: never` and omits `build:` so `docker compose up -d` never triggers a direct OneDrive filesystem walk.

### Build & Start (Safe Default Mode — No Docker Socket)
```powershell
# 1. Optional dry-run audit (verifies file count, pruned caches, and zero secrets included)
powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1 -DryRun

# 2. Build reposmith-app:0.1.0 via normalized PAX tar stream
powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1

# 3. Start container without triggering a direct filesystem build
docker compose up -d --no-build

# 4. Verify container health and endpoints
docker compose ps
Invoke-WebRequest http://127.0.0.1:8050/api/health -UseBasicParsing
```
- Serves RepoSmith UI + API at `http://localhost:8050` (`${REPOSMITH_PORT:-8050}:8000`).
- Runs as non-root user `reposmith` with `cap_drop: [ALL]`, `no-new-privileges: true`, `init: true`, graceful `SIGTERM` handling (`stop_grace_period: 15s`), and a fast `/api/health` Docker `HEALTHCHECK` (`quick_task_count()` + bounded 2s Docker check, avoiding slow deep-evidence scans over bind-mounted `./outputs`).
- Loads secrets solely at runtime via `.env` (`env_file`), never baked into image layers.

### Controlled Harbor-in-Container Override (Opt-In)
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1
docker compose -f docker-compose.yml -f docker-compose.harbor.yml up -d --no-build
```
- **Security Implication Notice**: Mounting `/var/run/docker.sock` allows the `reposmith_app` control container to invoke `harbor run` against sibling Linux containers via Docker Desktop / host daemon. Only enable `docker-compose.harbor.yml` on trusted single-tenant workstations; temporary Harbor agent/verifier containers themselves remain isolated (`network_mode = "no-network"`, non-privileged, zero API keys injected, zero Docker socket inside task containers).
- To shut down cleanly:
```bash
docker compose down
```

---

## 3. Guided Hackathon Demo Mode vs. Live Generation
1. **Offline Guided Demo Mode** (requires **zero LLM API quota**):
   - Open `http://localhost:8050` -> Click **Run Guided Demo Showcase (Offline)** on the USP tab or inside **Live Factory & Checkpoints**.
   - Replays verified Phase 3.1 & Phase 4 artifacts directly from `outputs/export/` and `outputs/evidence/` (clearly badged `DEMO MODE (Historical Evidence)`), highlighting `click-exception-structured-payload`'s `69.57% -> 100.00%` (`16/23 -> 23/23` mutants killed) self-repair loop alongside all 5 Harbor-validated tasks.
2. **Live Generation Mode**:
   - Configure repository, commit SHA, provider (`gemini` / `openai`), primary & explicit quota-fallback model (`gemini/gemini-3.1-flash-lite`), token budget, mutation target (`>=0.90`), and Harbor toggle, then click **Run Live Generation** (or stream progress via `/api/runs/{run_id}/stream`).


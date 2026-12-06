# Docker Deployment Topology

RepoSmith ships as a single production container (`reposmith-app:0.1.0`) combining the FastAPI backend, built React SPA, Python `3.13` runtime, and verified benchmark snapshot (`outputs/export/` + `outputs/reposmith-track1-benchmark.zip`).

![Deployment Topology](../assets/diagrams/deployment-topology.svg)

## Multi-Stage Build ([`Dockerfile`](../../Dockerfile))

1. **Stage 1 (`frontend-builder`, `node:22-alpine`)**: Installs `frontend/package-lock.json` (`npm ci`) and compiles the TypeScript/Vite SPA (`npm run build` -> `dist/`).
2. **Stage 2 (`docker-cli`, `docker:27-cli`)**: Extracts only the Docker CLI binary (without shipping a Docker daemon inside the image).
3. **Stage 3 (`runtime`, `python:3.13-slim-bookworm`)**:
   - Installs `git`, `ca-certificates`, Python packages from `pyproject.toml`, and `pytest`.
   - Copies compiled `frontend/dist/`, `outputs/export/`, and `outputs/reposmith-track1-benchmark.zip`.
   - Creates non-root system user `reposmith` and sets `HEALTHCHECK` against `http://127.0.0.1:8000/api/health`.

## Compose Modes & Windows OneDrive Build Note

- **Standard Compose (`docker-compose.yml`)**: Binds host `${REPOSMITH_PORT:-8050}:8000`, mounts `./outputs` and `./workspaces`, drops all Linux capabilities (`cap_drop: [ALL]`), and sets `pull_policy: never` so `docker compose up -d` starts immediately from the pre-built image.
- **Windows OneDrive PAX Context Helper ([`scripts/docker-build.ps1`](../../scripts/docker-build.ps1) + [`scripts/docker_context.py`](../../scripts/docker_context.py))**: On Windows machines synced with OneDrive, cloud placeholder files and `tar` PAX reparse attributes can trigger BuildKit context walk errors during standard `docker build .`. Running `powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1` packs a clean deterministic source tarball into `docker build -`—eliminating OneDrive sync stalls while producing an identical image. See [`DEPLOY.md`](../../DEPLOY.md) for platform troubleshooting steps.
- **Opt-In Harbor Socket Override**: `docker compose -f docker-compose.yml -f docker-compose.harbor.yml up -d` attaches `/var/run/docker.sock` when container-initiated Harbor execution is explicitly needed (see [Security Boundaries](./security.md)).

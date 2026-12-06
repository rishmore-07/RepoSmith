# Security, Containment & Execution Boundaries

Automated benchmark factories execute untrusted model-generated code and build Docker containers. RepoSmith isolates untrusted test execution, inspects generated packages statically, and restricts host exposure by default.

## Eight Containment Checks (`docker_guard.py`)

Implemented in [`reposmith/sandbox/docker_guard.py`](../../reposmith/sandbox/docker_guard.py) and enforced before packaging acceptance:

| # | Guard Check | What It Prevents |
|---|---|---|
| 1 | **Symlink & root confinement** | Path traversal (`..`) or symlinks escaping the task/workspace root (`ensure_within_root()`) |
| 2 | **40-char SHA commit pinning** | Ambiguous mutable branch refs (`main`/`HEAD`) in `task.toml` |
| 3 | **Separate verifier environment** | Agent modifying verifier harness via `VerifierEnvironmentMode.SEPARATE` |
| 4 | **`NO_NETWORK` policy** | External internet egress during environment, agent, or verifier runs (`NetworkMode.NO_NETWORK`) |
| 5 | **Non-root agent user** | Root privilege escalation (`agent.user` non-root enforcement) |
| 6 | **CPU & RAM resource bounds** | Infinite loops or OOM fork-bombs during agent evaluation |
| 7 | **Zero spec/solution/test leakage** | `Dockerfile` directives `COPY tests/`, `COPY solution/`, `--privileged`, `docker.sock`, or secret `ENV` injection |
| 8 | **Clean `tests/test.sh` audit** | Blocking `curl`, `wget`, or live `pip install` downloads inside verifier test scripts, plus `@sha256` pinned base images |

## Secret Redaction & Environment Sanitization

- [`reposmith/validation/harbor_runner.py`](../../reposmith/validation/harbor_runner.py) filters subprocess environments via `_sanitized_subprocess_env()` so LLM API keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`) are **never** inherited by Harbor container builds or pytest child processes.
- Structured logging ([`reposmith/logging.py`](../../reposmith/logging.py)) redacts configured secret values before emitting to terminal, SSE streams, or persisted manifests.
- CI ([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)) explicitly fails if `.env` is ever tracked by Git.

## Container vs. Host Execution Boundaries

To follow least privilege in the Web Control Plane:

- **Default Safe Mode ([`docker-compose.yml`](../../docker-compose.yml))**: `reposmith_app` runs as non-root `reposmith` with `cap_drop: [ALL]`, `no-new-privileges:true`, **no Docker daemon socket mount**, and baked-in read-only snapshots of `outputs/export/`. In this mode, judges and evaluators can run `Inspect`, explore all 5 benchmark tasks, inspect Proof Lab mutation histories, run `Demo`, and verify/download exports safely without exposing host Docker control.
- **Opt-In Harbor Container Mode ([`docker-compose.harbor.yml`](../../docker-compose.harbor.yml))**: Launches sibling Harbor containers from within the web container by mounting `/var/run/docker.sock`. Because Docker socket access implies root-equivalent host engine control, it is disabled by default and clearly documented as opt-in.
- **Recommended Live Validation Workflow**: Run `reposmith validate`, `mutate`, `improve`, `generate --harbor`, or `replay` natively on the host where Harbor CLI talks directly to Docker Desktop / Engine, without exposing a long-lived web service to Docker socket escalation.

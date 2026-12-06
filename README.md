# RepoSmith

**Automated proof-carrying coding benchmark factory for Innodata AI Hackathon Track 1.**

RepoSmith inspects an approved upstream repository at a pinned, passing commit and generates Harbor `0.25.x` coding benchmark tasks backed by independent specification/solution/test generation, differential baseline/oracle execution, adversarial mutation checks, and reproducible provenance.

## Documentation
All planning contracts and official reference documents live in [`RepoSmith-starter/`](RepoSmith-starter/README.md):
- Official problem statement & technical specifications: [`RepoSmith-starter/docs/reference/`](RepoSmith-starter/docs/reference/)
- Requirements & traceability matrix: [`RepoSmith-starter/REQUIREMENTS.md`](RepoSmith-starter/REQUIREMENTS.md)
- Implementation plan: [`RepoSmith-starter/PLAN.md`](RepoSmith-starter/PLAN.md)
- Persistent engineering state: [`PROGRESS.md`](PROGRESS.md) & [`DECISIONS.md`](DECISIONS.md)

## Quick Setup & CLI Usage
```bash
uv venv .venv --python 3.13
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
cp .env.example .env  # add your GEMINI_API_KEY (never commit .env)
.venv/Scripts/reposmith.exe check-env
.venv/Scripts/pytest.exe -m "not docker"

# Phase 4 benchmark factory, quality gates, cross-task replay & export
.venv/Scripts/reposmith.exe generate --max-tasks 1 --pool-size 3 --max-waves 2 --improve-tests --target-score 0.90 --harbor
.venv/Scripts/reposmith.exe replay --harbor --repeats 1
.venv/Scripts/reposmith.exe report
.venv/Scripts/reposmith.exe export --verify --verify-harbor --repeats 1 --archive
# Phase 5 Production Web Application & Docker Deployment (OneDrive-safe normalized tar build)
powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1
docker compose up -d --no-build
# Open http://localhost:8050 (Demo Mode works offline; configure .env for Live Mode)
```
See [`DEPLOY.md`](DEPLOY.md) for Windows/Linux native setup, Docker security boundary (`docker-compose.harbor.yml`), and Demo walkthrough.

## Phase 4 Verified Export Bundle
- Export directory: `outputs/export/` (`tasks/`, `evidence/`, `benchmark_manifest.json`, `export_verification.json`)
- Zip archive: `outputs/reposmith-track1-benchmark.zip`
- Quality report: [`outputs/export/BENCHMARK_QUALITY_REPORT.md`](outputs/export/BENCHMARK_QUALITY_REPORT.md)
- Clean-machine replay guide: [`outputs/export/REPLAY.md`](outputs/export/REPLAY.md)

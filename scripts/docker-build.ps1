<#
.SYNOPSIS
    Build the RepoSmith Docker image safely from a OneDrive-backed workspace.
.DESCRIPTION
    Builds a normalized PAX/POSIX tar stream in memory using scripts/docker_context.py
    (honoring .dockerignore and excluding .env*, keys, .venv, and node_modules) and pipes
    it directly into `docker build -`, avoiding OneDrive NTFS reparse metadata errors
    (0x9000A01A / "invalid file request") without relocating the project.
#>
param(
    [string]$Tag = "reposmith-app:0.1.0",
    [switch]$NoCache,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PythonExe = if (Test-Path $VenvPython) { $VenvPython } else { "python" }
$ContextScript = Join-Path $PSScriptRoot "docker_context.py"

$ArgsList = @($ContextScript, "--root", $RepoRoot, "--tag", $Tag)
if ($NoCache) {
    $ArgsList += "--no-cache"
}
if ($DryRun) {
    $ArgsList += "--manifest"
}

Write-Host "[RepoSmith] Building image '$Tag' via normalized tar stream..." -ForegroundColor Cyan
& $PythonExe @ArgsList
if ($LASTEXITCODE -ne 0) {
    throw "RepoSmith Docker build failed with exit code $LASTEXITCODE"
}

if (-not $DryRun) {
    Write-Host "[RepoSmith] Image '$Tag' built cleanly." -ForegroundColor Green
    Write-Host "Next: docker compose up -d --no-build" -ForegroundColor Gray
}

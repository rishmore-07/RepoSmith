"""Build a normalized POSIX tar Docker build context cleanly from OneDrive workspaces.

Reads repository files as raw byte streams into an in-flight PAX tar archive piped
directly to ``docker build -``. This bypasses Windows Cloud Files / OneDrive NTFS
reparse metadata (e.g. ``0x9000A01A`` / attribute ``525344``) that causes BuildKit's
direct filesystem context walker to fail with ``invalid file request``, while strictly
honoring ``.dockerignore`` and never copying the repository out of OneDrive.
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import io
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_HARD_BLOCKED_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    }
)
_HARD_BLOCKED_REL_PREFIXES = (
    "outputs/cache",
    "outputs/runs",
    "outputs/evidence",
    "outputs/tasks",
    "workspaces/.click-venv",
    "workspaces/_agent_work",
    "workspaces/_verify",
    "frontend/node_modules",
    "frontend/dist",
)
_HARD_BLOCKED_SUFFIXES = (".pem", ".key", ".pyc", ".pyo", ".pyd")
_HARD_ALLOWED_ENV_NAMES = frozenset({".env.example"})


@dataclass(frozen=True)
class IgnoreRule:
    """Single parsed ``.dockerignore`` pattern entry."""

    pattern: str
    negated: bool
    dir_only: bool


def parse_dockerignore(dockerignore_path: Path) -> list[IgnoreRule]:
    """Parse ``.dockerignore`` into ordered inclusion/exclusion rules."""
    if not dockerignore_path.is_file():
        return []
    rules: list[IgnoreRule] = []
    for raw_line in dockerignore_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        if negated:
            line = line[1:].strip()
        dir_only = line.endswith("/")
        line = line.replace("\\", "/").lstrip("./").strip("/")
        if not line:
            continue
        rules.append(IgnoreRule(pattern=line, negated=negated, dir_only=dir_only))
    return rules


def _rule_matches(rel_posix: str, is_dir: bool, rule: IgnoreRule) -> bool:
    pat = rule.pattern
    if rule.dir_only and not is_dir and "/" not in rel_posix:
        return False
    if "/" in pat:
        return (
            rel_posix == pat
            or rel_posix.startswith(pat + "/")
            or fnmatch.fnmatch(rel_posix, pat)
            or fnmatch.fnmatch(rel_posix, pat + "/*")
        )
    parts = rel_posix.split("/")
    for idx, part in enumerate(parts):
        if fnmatch.fnmatch(part, pat) and (not rule.dir_only or is_dir or idx < len(parts) - 1):
            return True
    return fnmatch.fnmatch(rel_posix, pat)


def is_hard_blocked(rel_posix: str) -> bool:
    """Defense-in-depth exclusion for secrets, VCS metadata, virtualenvs, and scratch outputs."""
    parts = rel_posix.split("/")
    if any(part in _HARD_BLOCKED_PARTS for part in parts):
        return True
    if any(part.endswith(".egg-info") for part in parts):
        return True
    for prefix in _HARD_BLOCKED_REL_PREFIXES:
        if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
            return True
    name = parts[-1]
    if (name == ".env" or name.startswith(".env.")) and name not in _HARD_ALLOWED_ENV_NAMES:
        return True
    return name.endswith(_HARD_BLOCKED_SUFFIXES)


def should_include(rel_posix: str, *, is_dir: bool, rules: list[IgnoreRule]) -> bool:
    """Return True iff ``rel_posix`` is allowed by hard security rules and ``.dockerignore``."""
    norm = rel_posix.replace("\\", "/").strip("/")
    if not norm:
        return False
    if is_hard_blocked(norm):
        return False
    ignored = False
    for rule in rules:
        if _rule_matches(norm, is_dir, rule):
            ignored = not rule.negated
    return not ignored


def collect_context_files(root: Path) -> tuple[list[Path], list[str]]:
    """Collect sorted repository files matching ``.dockerignore`` and security filters."""
    root = root.resolve()
    rules = parse_dockerignore(root / ".dockerignore")
    negated_prefixes = tuple(
        r.pattern.split("/")[0] for r in rules if r.negated and r.pattern
    )
    included: list[Path] = []
    pruned_dirs: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        cur = Path(dirpath)
        rel_dir = cur.relative_to(root).as_posix()
        rel_prefix = "" if rel_dir == "." else rel_dir + "/"

        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            dpath = cur / dname
            if dpath.is_symlink():
                pruned_dirs.append(rel_prefix + dname)
                continue
            rel_d = rel_prefix + dname
            if is_hard_blocked(rel_d):
                pruned_dirs.append(rel_d)
                continue
            has_negation_inside = any(
                np == dname or rel_d.startswith(np) for np in negated_prefixes
            )
            if not should_include(rel_d, is_dir=True, rules=rules) and not has_negation_inside:
                pruned_dirs.append(rel_d)
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = cur / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            rel_f = rel_prefix + fname
            if should_include(rel_f, is_dir=False, rules=rules):
                included.append(fpath)

    return included, pruned_dirs


def write_normalized_tar(
    root: Path,
    fileobj: io.BufferedIOBase | object,
    *,
    progress_cb: Callable[[int, int], None] | None = None,
) -> tuple[int, int]:
    """Write selected files as a normalized PAX tar stream without host reparse metadata."""
    root = root.resolve()
    files, _ = collect_context_files(root)
    total_bytes = 0
    with tarfile.open(fileobj=fileobj, mode="w|", format=tarfile.PAX_FORMAT) as tf:  # type: ignore[call-overload]
        seen_dirs: set[str] = set()
        for idx, fpath in enumerate(files, start=1):
            rel_posix = fpath.relative_to(root).as_posix()
            parent = posixpath.dirname(rel_posix)
            if parent:
                acc = ""
                for seg in parent.split("/"):
                    acc = f"{acc}/{seg}" if acc else seg
                    if acc not in seen_dirs:
                        seen_dirs.add(acc)
                        dinfo = tarfile.TarInfo(name=acc)
                        dinfo.type = tarfile.DIRTYPE
                        dinfo.mode = 0o755
                        dinfo.uid = 0
                        dinfo.gid = 0
                        dinfo.uname = "root"
                        dinfo.gname = "root"
                        dinfo.mtime = int(fpath.parent.stat().st_mtime)
                        tf.addfile(dinfo)

            st = fpath.stat()
            tinfo = tarfile.TarInfo(name=rel_posix)
            tinfo.type = tarfile.REGTYPE
            tinfo.size = st.st_size
            tinfo.mode = 0o755 if fpath.suffix in {".sh", ".ps1"} else 0o644
            tinfo.uid = 0
            tinfo.gid = 0
            tinfo.uname = "root"
            tinfo.gname = "root"
            tinfo.mtime = int(st.st_mtime)
            with fpath.open("rb") as src:
                tf.addfile(tinfo, src)
            total_bytes += st.st_size
            if progress_cb and (idx % 100 == 0 or idx == len(files)):
                progress_cb(idx, len(files))
    return len(files), total_bytes


def build_image_from_tar_stream(
    root: Path,
    *,
    tag: str = "reposmith-app:0.1.0",
    no_cache: bool = False,
) -> int:
    """Stream normalized build context directly to ``docker build -``."""
    docker_exe = shutil.which("docker")
    if not docker_exe:
        print("ERROR: docker executable not found on PATH.", file=sys.stderr)
        return 1

    files, pruned = collect_context_files(root)
    est_bytes = sum(p.stat().st_size for p in files)
    print(
        f"Streaming normalized PAX tar build context: {len(files)} files "
        f"({est_bytes / (1024 * 1024):.2f} MiB uncompressed), {len(pruned)} excluded dirs pruned.",
        flush=True,
    )

    cmd = [docker_exe, "build", "--progress=plain", "-t", tag]
    if no_cache:
        cmd.append("--no-cache")
    cmd.append("-")

    creationflags = 0x08000000 if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=sys.stdout,
        stderr=sys.stderr,
        creationflags=creationflags,
    )
    assert proc.stdin is not None
    try:
        write_normalized_tar(root, proc.stdin)
    except BrokenPipeError:
        pass
    finally:
        with contextlib.suppress(OSError):
            proc.stdin.close()
    return proc.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Normalized tar Docker context builder for RepoSmith."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root.")
    parser.add_argument("--tag", default="reposmith-app:0.1.0", help="Docker image tag.")
    parser.add_argument("--no-cache", action="store_true", help="Pass --no-cache to docker build.")
    parser.add_argument(
        "--manifest", action="store_true", help="Print JSON manifest only (dry run)."
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if args.manifest:
        files, pruned = collect_context_files(root)
        rels = [p.relative_to(root).as_posix() for p in files]
        secret_violations = [
            r
            for r in rels
            if (
                posixpath.basename(r) == ".env"
                or (
                    posixpath.basename(r).startswith(".env.")
                    and posixpath.basename(r) not in _HARD_ALLOWED_ENV_NAMES
                )
                or r.endswith((".pem", ".key"))
            )
        ]
        summary = {
            "root": str(root),
            "file_count": len(files),
            "total_bytes": sum(p.stat().st_size for p in files),
            "pruned_dir_count": len(pruned),
            "pruned_dirs": pruned,
            "secret_check_passed": len(secret_violations) == 0,
            "secret_violations": secret_violations,
            "contains_dockerfile": "Dockerfile" in rels,
            "contains_backend_init": "backend/__init__.py" in rels,
            "sample_files": rels[:25],
        }
        print(json.dumps(summary, indent=2))
        return 0 if not secret_violations else 2

    return build_image_from_tar_stream(root, tag=args.tag, no_cache=args.no_cache)


if __name__ == "__main__":
    raise SystemExit(main())

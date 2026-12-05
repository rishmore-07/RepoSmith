"""RepoSmith: Automated proof-carrying coding benchmark factory (Track 1)."""

from __future__ import annotations

import os

# Disable Harbor background HTTP telemetry subprocess before harbor.* imports: on Windows 11,
# harbor.telemetry._spawn_sender() omits CREATE_NO_WINDOW and pops up Windows Terminal 0x800700e8.
os.environ.setdefault("HARBOR_TELEMETRY", "0")

__version__ = "0.1.0"

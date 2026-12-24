#!/usr/bin/env python3
"""The daily worktree sweep: report, remove the "delete" rows, keep the report.

Started by com.almir.worktree-sweep.plist. Python and not a shell script: macOS does not let a shell started by
launchd read ~/Documents ("Operation not permitted", exit 126, on 2026-12-24).
"""
import subprocess
import sys
import time
from pathlib import Path

logs = Path.home() / "Library" / "Logs" / "worktree-sweep"
logs.mkdir(parents=True, exist_ok=True)
report = logs / f"{time.strftime('%Y-%m-%d')}.txt"
with report.open("w") as out:
    code = subprocess.run([sys.executable, Path(__file__).resolve().parent / "worktrees.py", "--remove"],
                          stdout=out, stderr=subprocess.STDOUT).returncode
    out.write(f"exit code {code}, {time.strftime('%Y-%m-%d %H:%M')}\n")
latest = logs / "latest.txt"
latest.unlink(missing_ok=True)
latest.symlink_to(report)
sys.exit(code)

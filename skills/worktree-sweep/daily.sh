#!/bin/bash
# The daily worktree sweep: report, remove the "delete" rows, keep the report. Started by com.almir.worktree-sweep.plist.
set -uo pipefail
here="$(cd "$(dirname "$(readlink "$0" || echo "$0")")" && pwd)"
logs="$HOME/Library/Logs/worktree-sweep"
mkdir -p "$logs"
report="$logs/$(date +%Y-%m-%d).txt"
python3 "$here/worktrees.py" --remove > "$report" 2>&1
code=$?
echo "exit code $code, $(date '+%Y-%m-%d %H:%M')" >> "$report"
ln -sf "$report" "$logs/latest.txt"
exit $code

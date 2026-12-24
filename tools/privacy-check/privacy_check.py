#!/usr/bin/env python3
"""privacy_check: keep private details out of this public repository.

Stops a commit that adds an e-mail address, a phone number, or a name from the private deny list
(companies, products, people, account IDs). The deny list is not in this repository: it would name
exactly what must stay out. See README.md in this folder.

    privacy_check.py            # the staged changes (what the pre-commit hook runs)
    privacy_check.py --all      # every tracked file
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

DENY_FILE = Path(os.environ.get("PRIVACY_DENY_FILE", "~/Documents/GitHub/kaza/ai-private/deny.txt")).expanduser()
ALLOW_FILE = Path(__file__).with_name("allow.txt")

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
WHATSAPP_ID = re.compile(r"\d{6,}(?::\d+)?@(?:s\.whatsapp\.net|g\.us|lid)\b")
PHONE = re.compile(r"(?<![\w+])\+\d(?: ?\d){7,14}(?!\d)")
# Addresses that are placeholders by convention, in any file.
PLACEHOLDER_DOMAINS = {"example.com", "example.org", "example.net"}
PLACEHOLDER_ADDRESSES = {"git@github.com", "noreply@anthropic.com"}
SKIPPED = ("package-lock.json", "node_modules/")
EDGE = r"[^\W_]"  # a letter or digit: a term next to one is part of a longer word


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str  # "name" (deny list), "e-mail", "phone"
    match: str


def parse_deny(text: str) -> list[re.Pattern]:
    """One term per line; `#` starts a comment line; `re:<pattern>` is a regular expression used as written.
    A plain term matches in any case, as a whole word (a hyphen, slash or underscore next to it is a word edge)."""
    patterns = []
    for raw in text.splitlines():
        term = raw.strip()
        if not term or term.startswith("#"):
            continue
        if term.startswith("re:"):
            patterns.append(re.compile(term[3:]))
        else:
            patterns.append(re.compile(f"(?<!{EDGE}){re.escape(term)}(?!{EDGE})", re.IGNORECASE))
    return patterns


def parse_allow(text: str) -> set[str]:
    return {line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")}


def load_deny(path: Path = DENY_FILE) -> list[re.Pattern]:
    if not path.exists():
        sys.exit(f"privacy-check: deny list not found at {path}. Clone the private repository there, or set "
                 "PRIVACY_DENY_FILE. Without it the check cannot know which names are private.")
    return parse_deny(path.read_text(encoding="utf-8"))


def load_allow(path: Path = ALLOW_FILE) -> set[str]:
    return parse_allow(path.read_text(encoding="utf-8")) if path.exists() else set()


def scan_line(line: str, deny: list[re.Pattern], allow: set[str]) -> list[tuple[str, str]]:
    """[(kind, match)] for one line, left to right."""
    found: list[tuple[int, str, str]] = []
    ids = [m for m in WHATSAPP_ID.finditer(line)]
    for m in ids:
        found.append((m.start(), "phone", m.group()))
    for m in EMAIL.finditer(line):
        if any(m.start() < i.end() and i.start() < m.end() for i in ids):
            continue  # a WhatsApp id looks like an address; it is reported as a phone number
        address = m.group()
        if address in PLACEHOLDER_ADDRESSES or address.split("@")[1].lower() in PLACEHOLDER_DOMAINS:
            continue
        found.append((m.start(), "e-mail", address))
    for m in PHONE.finditer(line):
        found.append((m.start(), "phone", m.group()))
    for pattern in deny:
        for m in pattern.finditer(line):
            found.append((m.start(), "name", m.group()))
    return [(kind, match) for _, kind, match in sorted(found) if match not in allow]


def scan_text(text: str, deny: list[re.Pattern], allow: set[str], path: str = "") -> list[Hit]:
    return [Hit(path, n, kind, match)
            for n, line in enumerate(text.splitlines(), start=1)
            for kind, match in scan_line(line, deny, allow)]


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=repo, check=True, capture_output=True).stdout


def skipped(path: str) -> bool:
    return any(part in path for part in SKIPPED)


def scan_all(repo: Path, deny: list[re.Pattern], allow: set[str]) -> list[Hit]:
    hits: list[Hit] = []
    for name in git(repo, "ls-files", "-z").decode("utf-8").split("\0"):
        file = repo / name
        if not name or skipped(name) or not file.is_file():
            continue
        data = file.read_bytes()
        if b"\0" in data[:8192]:
            continue  # binary
        hits += scan_text(data.decode("utf-8", errors="replace"), deny, allow, name)
    return hits


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")


def scan_staged(repo: Path, deny: list[re.Pattern], allow: set[str]) -> list[Hit]:
    """Only the lines the staged changes add: old content does not block new work."""
    diff = git(repo, "diff", "--cached", "-U0", "--no-color", "--diff-filter=ACMR").decode("utf-8", errors="replace")
    hits: list[Hit] = []
    path, number = "", 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
        elif (m := HUNK.match(line)):
            number = int(m.group(1))
        elif line.startswith("+") and path:
            if not skipped(path):
                hits += [Hit(path, number, kind, match) for kind, match in scan_line(line[1:], deny, allow)]
            number += 1
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="scan every tracked file instead of the staged changes")
    args = parser.parse_args()
    repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    deny, allow = load_deny(), load_allow()
    hits = scan_all(repo, deny, allow) if args.all else scan_staged(repo, deny, allow)
    for h in hits:
        print(f"{h.path}:{h.line}: {h.kind}: {h.match}")
    if hits:
        print(f"\nprivacy-check: {len(hits)} private detail(s). This repository is public: put the detail in the "
              "private file and refer to it, or use a placeholder. A made-up value for a test goes in "
              "tools/privacy-check/allow.txt.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

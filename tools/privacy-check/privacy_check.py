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
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

DENY_FILE = Path(os.environ.get("PRIVACY_DENY_FILE", "~/Documents/GitHub/kaza/ai-private/deny.txt")).expanduser()
ALLOW_FILE = Path(__file__).with_name("allow.txt")

LOCAL = r"[\w.%+-]"  # the part of an address before the @
LABEL = r"(?:[^\W_]|-)+"  # one part of a domain: letters and digits of any script, hyphens
# The lookbehind makes a match start where its run of characters starts, so a long line without an @ is read once.
EMAIL = re.compile(rf"(?<!{LOCAL}){LOCAL}+@{LABEL}(?:\.{LABEL})*\.[^\W\d_]{{2,}}")
WHATSAPP_ID = re.compile(r"\d{6,}(?::\d+)?@(?:s\.whatsapp\.net|g\.us|lid)(?![\w-])")
PHONE = re.compile(r"(?<![\w+])\+\d{1,4}(?:[ .\-]?\(?\d{1,14}\)?){1,8}")
PHONE_PART = re.compile(r"^\+\d{1,4}|[ .\-]?\(?\d{1,14}\)?")
# Addresses that are placeholders by convention, in any file.
PLACEHOLDER_DOMAINS = {"example.com", "example.org", "example.net"}
PLACEHOLDER_ADDRESSES = {"git@github.com", "noreply@anthropic.com"}
EDGE = r"[^\W_]"  # a letter or digit: a term next to one is part of a longer word


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str  # "name" (deny list), "e-mail", "phone"
    match: str


def nfc(text: str) -> str:
    """One spelling for letters with accents, however they were typed."""
    return unicodedata.normalize("NFC", text)


def parse_deny(text: str) -> list[re.Pattern]:
    """One term per line; `#` starts a comment line; `re:<pattern>` is a regular expression used as written.
    A plain term matches in any case, as a whole word (a hyphen, slash or underscore next to it is a word edge)."""
    patterns = []
    for raw in nfc(text).splitlines():
        term = raw.strip()
        if not term or term.startswith("#"):
            continue
        if term.startswith("re:"):
            patterns.append(re.compile(term[3:]))
        else:
            patterns.append(re.compile(f"(?<!{EDGE}){re.escape(term)}(?!{EDGE})", re.IGNORECASE))
    return patterns


def parse_allow(text: str) -> set[str]:
    return {line.strip() for line in nfc(text).splitlines() if line.strip() and not line.strip().startswith("#")}


def load_deny(path: Path = DENY_FILE) -> list[re.Pattern]:
    if not path.exists():
        sys.exit(f"privacy-check: deny list not found at {path}. Clone the private repository there, or set "
                 "PRIVACY_DENY_FILE. Without it the check cannot know which names are private.")
    return parse_deny(path.read_text(encoding="utf-8"))


def load_allow(path: Path = ALLOW_FILE) -> set[str]:
    return parse_allow(path.read_text(encoding="utf-8")) if path.exists() else set()


def phone_numbers(line: str) -> list[tuple[int, str]]:
    """[(position, number)]: 8 to 15 digits after a +, in groups. Digits that follow a complete number (a year, a
    time) are left off instead of making it too long to be one."""
    found = []
    for m in PHONE.finditer(line):
        number, digits = "", 0
        for part in PHONE_PART.findall(m.group()):
            count = sum(c.isdigit() for c in part)
            if digits + count > 15:
                break
            number, digits = number + part, digits + count
        if digits >= 8:
            found.append((m.start(), number))
    return found


def scan_line(line: str, deny: list[re.Pattern], allow: set[str]) -> list[tuple[str, str]]:
    """[(kind, match)] for one line, left to right."""
    line = nfc(line)
    found: list[tuple[int, str, str]] = []
    ids = list(WHATSAPP_ID.finditer(line))
    for m in ids:
        found.append((m.start(), "phone", m.group()))
    for m in EMAIL.finditer(line):
        if any(i.start() >= m.start() and i.end() == m.end() for i in ids):
            continue  # a WhatsApp id looks like an address; it is reported once, as a phone number
        address = m.group()
        if address in PLACEHOLDER_ADDRESSES or address.split("@")[1].lower() in PLACEHOLDER_DOMAINS:
            continue
        found.append((m.start(), "e-mail", address))
    for start, number in phone_numbers(line):
        found.append((start, "phone", number))
    for pattern in deny:
        for m in pattern.finditer(line):
            found.append((m.start(), "name", m.group()))
    return [(kind, match) for _, kind, match in sorted(found) if match not in allow]


def scan_text(text: str, deny: list[re.Pattern], allow: set[str], path: str = "") -> list[Hit]:
    # Only a line feed ends a line: text after a bare carriage return stays on its line and is scanned with it.
    return [Hit(path, n, kind, match)
            for n, line in enumerate(text.split("\n"), start=1)
            for kind, match in scan_line(line.rstrip("\r"), deny, allow)]


def git(repo: Path, *args: str) -> bytes:
    # --literal-pathspecs: a file name is a file name, never a pattern.
    return subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, check=True, capture_output=True).stdout


def names(listing: bytes) -> list[str]:
    """File names from a NUL-separated git listing, whatever bytes they hold."""
    return [os.fsdecode(name) for name in listing.split(b"\0") if name]


def skipped(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return "node_modules" in parts or (bool(parts) and parts[-1] == "package-lock.json")


def scan_all(repo: Path, deny: list[re.Pattern], allow: set[str]) -> list[Hit]:
    hits: list[Hit] = []
    for name in names(git(repo, "ls-files", "-z")):
        file = repo / name
        if skipped(name) or not file.is_file():
            continue
        data = file.read_bytes()
        if b"\0" in data[:8192]:
            continue  # binary
        hits += scan_text(data.decode("utf-8", errors="replace"), deny, allow, name)
    return hits


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")
DIFF = ("diff", "--cached", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color")


def added_lines(repo: Path, path: str) -> list[tuple[int, str]]:
    """[(line number, text)] of the lines the index adds to one file. The diff is asked for one file at a time and
    its file headers are never read, so git's prefix settings, quoted names and content that looks like a header
    cannot hide a line: after the first hunk header every line starting with + is an added line."""
    diff = git(repo, *DIFF, "-U0", "--", path).decode("utf-8", errors="replace")
    added, number, in_hunk = [], 0, False
    for line in diff.split("\n"):
        if line.startswith("@@ ") and (m := HUNK.match(line)):
            number, in_hunk = int(m.group(1)), True
        elif in_hunk and line.startswith("+"):
            added.append((number, line[1:].rstrip("\r")))
            number += 1
    return added


def scan_staged(repo: Path, deny: list[re.Pattern], allow: set[str]) -> list[Hit]:
    """Only the lines the staged changes add: old content does not block new work. A renamed file counts as new."""
    hits: list[Hit] = []
    for path in names(git(repo, *DIFF, "--name-only", "-z", "--diff-filter=ACMT")):
        if skipped(path):
            continue
        for number, line in added_lines(repo, path):
            hits += [Hit(path, number, kind, match) for kind, match in scan_line(line, deny, allow)]
    return hits


def staged_allow(repo: Path, path: str) -> set[str]:
    """The allow list as the commit will contain it: a value allowed only in the working tree does not count."""
    shown = subprocess.run(["git", "--literal-pathspecs", "cat-file", "blob", f":{path}"], cwd=repo, capture_output=True)
    return parse_allow(shown.stdout.decode("utf-8", errors="replace")) if shown.returncode == 0 else set()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="scan every tracked file instead of the staged changes")
    args = parser.parse_args()
    repo = Path(os.fsdecode(git(Path.cwd(), "rev-parse", "--show-toplevel")).strip())
    deny = load_deny()
    if args.all:
        hits = scan_all(repo, deny, load_allow())
    else:
        own = ALLOW_FILE.resolve()
        inside = repo.resolve() in own.parents
        allow = staged_allow(repo, own.relative_to(repo.resolve()).as_posix()) if inside else load_allow()
        hits = scan_staged(repo, deny, allow)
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

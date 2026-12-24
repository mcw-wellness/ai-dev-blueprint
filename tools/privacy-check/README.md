# privacy-check: private details stay out of this public repository

## What it does

Stops a commit that adds one of these to a file of this repository:

- an e-mail address (placeholders such as `a@example.com` pass),
- a phone number in international form (`+43 …`) or a WhatsApp id (`<digits>@s.whatsapp.net`),
- a name from the private deny list: companies, products, people, account IDs, phone numbers in digits-only form.

The deny list is not here, because it names exactly what must stay out. It is `deny.txt` in the private repository
(`~/Documents/GitHub/kaza/ai-private/`; another place: environment variable `PRIVACY_DENY_FILE`). Without it the check
stops with a message instead of passing: it cannot know which names are private.

```bash
python3 tools/privacy-check/privacy_check.py          # the staged changes: only the lines a commit adds
python3 tools/privacy-check/privacy_check.py --all    # every tracked file
```

It prints `file:line: kind: match` and ends with exit code 1 when it found something.

## Switching it on (once per clone)

```bash
git config core.hooksPath .githooks
```

From then on `.githooks/pre-commit` runs the check before every commit.

## When it stops a commit

- A real detail: put it into the private file and refer to it („the private mailbox", „the business account",
  „a client").
- A made-up value a test or an example needs (a fake number, a fake address): add it to `allow.txt` here, one per
  line, exact.
- A new name that must never show up here: add it to `deny.txt` in the private repository.

## The lists

| File | Where | Format |
|---|---|---|
| `deny.txt` | private repository | one term per line, any case, whole words (a hyphen, slash or underscore next to a term counts as a word edge); `re:<pattern>` is a regular expression used as written; `#` starts a comment line |
| `allow.txt` | this folder | exact strings that may appear |

`package-lock.json` and `node_modules/` are not scanned. `--all` skips binary files.

## Known state (2026-12-24)

`--all` is clean except for `tools/agent-tooling/`, a plugin by another author whose examples carry names from its own
history. The commit check looks only at added lines, so that folder does not block other work.

Tests: `python3 -m unittest test_privacy_check.py` in this folder.

Why (Almir 2026-12-24): „this is a public repo … something definitely should remain private, phone numbers and things
like that".

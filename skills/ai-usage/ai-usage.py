#!/usr/bin/env python3
"""ai-usage — remaining Claude Code / Codex quota for every local profile.

Profiles: ~/.claude, ~/.claude-*  (credentials in macOS Keychain)
          the accounts of claude-swap (`cswap list --json`), which keeps their tokens fresh; a profile
          folder signed in to one of them is not read itself
          ~/.codex   (credentials in ~/.codex/auth.json; the only Codex home)

Read-only: never refreshes or rewrites tokens (that would rotate them out
from under the CLI). An expired access token is reported, not fixed —
start the CLI in that profile once and re-run.

Uses unofficial endpoints (the same ones /usage and CodexBar use):
  GET https://api.anthropic.com/api/oauth/usage
  GET https://chatgpt.com/backend-api/wham/usage
"""
import base64
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
RED, YEL, GRN, DIM, BOLD, RST = "\033[31m", "\033[33m", "\033[32m", "\033[2m", "\033[1m", "\033[0m"
if not sys.stdout.isatty():
    RED = YEL = GRN = DIM = BOLD = RST = ""


class ProfileError(Exception):
    pass


# ---------- formatting ----------

def ago_or_in(ts: float) -> str:
    d = ts - time.time()
    s = abs(d)
    txt = f"{int(s // 86400)}d {int(s % 86400 // 3600)}h" if s >= 86400 else \
          f"{int(s // 3600)}h {int(s % 3600 // 60)}m" if s >= 3600 else f"{int(s // 60)}m"
    return f"in {txt}" if d >= 0 else f"{txt} ago"


def when(ts: float) -> str:
    local = datetime.fromtimestamp(ts)
    fmt = "%H:%M" if local.date() == datetime.now().date() else "%a %d %b %H:%M"
    return f"{local.strftime(fmt)} ({ago_or_in(ts)})"


def bar(pct: float) -> str:
    color = RED if pct >= 90 else YEL if pct >= 70 else GRN
    filled = round(pct / 10)
    return f"{color}{'█' * filled}{'░' * (10 - filled)} {pct:3.0f}% used{RST}"


def iso(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def http_get(url: str, headers: dict):
    """(200, the JSON body) or (the error status, the start of its text)."""
    req = urllib.request.Request(url, headers={"User-Agent": "ai-usage", **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200].decode(errors="replace")


USAGE_FILE = HOME / ".cache" / "ai-usage" / "usage.json"
MIN_GAP_S = 600


def ask_once(key, ask, clock=time.time, file=USAGE_FILE, min_gap=MIN_GAP_S):
    """The one way to the usage servers. One file for every caller and every open window: an account (key) is asked
    at most once per 10 minutes, and its last response is stored there, a 429 or other error status too, so a
    refused account is left alone as well (Almir 2026-12-13, after the status band of every window ran into 429).
    ask() → (status, body); no answer at all (timeout, no network, not JSON) is stored as status 0, because the
    server may have been asked.

    Returns (the last known numbers, mark). mark is None when they are the last response, and e.g. '429, from 10:08'
    when a later ask was refused: the refusal is stored next to the numbers of 10:08, not over them, and every
    caller shows the mark (Almir 2026-12-13: "they show last known information"). An account that never answered
    raises."""
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(file.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # whoever waits here reads what the first one stored
        now = clock()  # after the wait for the lock
        saved = json.loads(file.read_text()) if file.exists() else {}
        last = saved.get(key)
        if last is None or now - last["at"] >= min_gap:
            try:
                status, answer = ask()
            except (OSError, ValueError) as e:  # stored, and shown as the mark or raised below: not swallowed
                status, answer = 0, f"no answer: {type(e).__name__}: {e}"
            last = {k: v for k, v in (last or {}).items() if k in ("good_at", "body")} | {"at": now, "status": status}
            last |= {"good_at": now, "body": answer} if status == 200 else {"error": answer}
            saved[key] = last
            tmp = file.with_suffix(".tmp")
            tmp.write_text(json.dumps(saved))
            tmp.replace(file)
    if last["status"] == 200:
        return last["body"], None
    hhmm = lambda ts: datetime.fromtimestamp(ts).strftime("%H:%M")
    if "body" not in last:
        raise ProfileError(f"HTTP {last['status']} for {key}: {last['error']} "
                           f"(asked {hhmm(last['at'])}, next ask from {hhmm(last['at'] + min_gap)})")
    return last["body"], f"{last['status'] or 'no answer'}, from {hhmm(last['good_at'])}"


def jwt(token: str) -> dict:
    p = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))


# ---------- Claude ----------

def claude_profiles():
    dirs = [HOME / ".claude"] + sorted(p for p in HOME.glob(".claude-*") if p.is_dir())
    return dirs


def keychain_oauth(d: Path):
    """The profile's OAuth record from the Keychain, or None when it has no login."""
    default = d == HOME / ".claude"
    service = "Claude Code-credentials" if default else \
        "Claude Code-credentials-" + hashlib.sha256(str(d).encode()).hexdigest()[:8]
    r = subprocess.run(["security", "find-generic-password", "-s", service, "-w"],
                       capture_output=True, text=True)
    return json.loads(r.stdout)["claudeAiOauth"] if r.returncode == 0 else None


def oauth_account(d: Path) -> dict:
    cfg = HOME / ".claude.json" if d == HOME / ".claude" else d / ".claude.json"
    return (json.loads(cfg.read_text()).get("oauthAccount") or {}) if cfg.exists() else {}


def claude_usage(d: Path, o: dict):
    """(usage, mark) as ask_once returns them. Keyed by account: two profiles on one account share one limit, so
    also one ask."""
    key = "claude:" + (oauth_account(d).get("accountUuid") or d.name)
    return ask_once(key, lambda: http_get(
        "https://api.anthropic.com/api/oauth/usage",
        {"Authorization": f"Bearer {o['accessToken']}", "anthropic-beta": "oauth-2025-04-20"}))


def weekly_percent(d: Path):
    """(% of the account-wide weekly limit used, mark). The % is None when the profile can't be read right now
    (no login, or an access token that only the CLI itself may refresh); the mark is ask_once's."""
    o = keychain_oauth(d)
    if not o or not o.get("expiresAt") or o["expiresAt"] / 1000 < time.time():
        return None, None
    u, stale = claude_usage(d, o)
    return next((lim["percent"] for lim in u.get("limits") or [] if lim.get("kind") == "weekly_all"), None), stale


def weekly_line(readings) -> str:
    """[(profile, percent | None, mark | None)] → 'wk: vox 42% · tux 88% ⚠️ (429, from 10:08) · almir ?'. Profiles
    without a login are left out by the caller; None means logged in but unreadable now."""
    parts = []
    for name, pct, stale in readings:
        if pct is None:
            parts.append(f"{name} ?")
        else:
            parts.append(f"{name} {pct:.0f}%" + (" ⚠️" if pct >= 80 else "") + (f" ({stale})" if stale else ""))
    return "wk: " + " · ".join(parts) if parts else ""


def any_limit_full(usage: dict) -> bool:
    """One of the account's limits (5-hour, weekly, weekly per model) is used up."""
    return any(lim["percent"] >= 100 for lim in usage.get("limits") or [])


def switch_hint(rows, current):
    """rows: [{profile, org, account, session (5-hour % or None), stale (ask_once's mark), full}] → the current
    profile's 5-hour % with its mark, and the freshest profile to /switch to: any company (Almir 2026-12-10: they
    all belong together), another account (two profiles on one account share one limit), readable, fresher than
    the current one, and with no limit used up (Almir 2026-12-13: example2 was offered at 5-hour 0% with its
    weekly limit at 100%)."""
    me = next((r for r in rows if r["profile"] == current), None)
    hint = {"profile": current, "session": me["session"] if me else None, "stale": me["stale"] if me else None,
            "switch_to": None, "switch_session": None}
    if me is None:
        return hint
    options = [r for r in rows if r["account"] != me["account"] and not r["full"]
               and r["session"] is not None and (me["session"] is None or r["session"] < me["session"])]
    if options:
        best = min(options, key=lambda r: r["session"])
        hint |= {"switch_to": best["profile"], "switch_session": best["session"]}
    return hint


def session_row(d: Path):
    """One profile for switch_hint: its organization, account and 5-hour % (None when unreadable now)."""
    acct = oauth_account(d)
    o = keychain_oauth(d)
    session, stale, full = None, None, False
    if o and o.get("expiresAt") and o["expiresAt"] / 1000 > time.time():
        u, stale = claude_usage(d, o)
        session = next((lim["percent"] for lim in u.get("limits") or [] if lim.get("kind") == "session"), None)
        full = any_limit_full(u)
    return {"profile": profile_name(d), "org": acct.get("organizationUuid"), "account": acct.get("accountUuid"),
            "session": session, "stale": stale, "full": full}


def claude_report(d: Path) -> list[str]:
    default = d == HOME / ".claude"
    service = "Claude Code-credentials" if default else \
        "Claude Code-credentials-" + hashlib.sha256(str(d).encode()).hexdigest()[:8]
    acct = oauth_account(d)
    email = acct.get("emailAddress", "?")
    org = acct.get("organizationName", "")

    r = subprocess.run(["security", "find-generic-password", "-s", service, "-w"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return [f"{DIM}not logged in (no Keychain item '{service}'){RST}"]
    o = json.loads(r.stdout)["claudeAiOauth"]

    out = [f"{email}  {DIM}{org} · {o.get('subscriptionType')} · {o.get('rateLimitTier')}{RST}"]
    if o.get("refreshTokenExpiresAt"):
        out.append(f"login expires   {when(o['refreshTokenExpiresAt'] / 1000)}")
    if not o.get("expiresAt"):
        out.append(f"{YEL}no valid login (expiresAt=0) — run claude in this profile and /login{RST}")
        return out
    if o["expiresAt"] / 1000 < time.time():
        out.append(f"{YEL}access token expired {ago_or_in(o['expiresAt'] / 1000)} — "
                   f"run claude in this profile once, then re-run{RST}")
        return out

    u, stale = claude_usage(d, o)
    if stale:
        out.append(f"{YEL}last known numbers ({stale}){RST}")
    for lim in u.get("limits") or []:
        model = ((lim.get("scope") or {}).get("model") or {}).get("display_name")
        label = {"session": "session (5h)", "weekly_all": "weekly (all)"}.get(lim["kind"], lim["kind"])
        if model:
            label = f"weekly {model}"
        reset = f"resets {when(iso(lim['resets_at']))}" if lim.get("resets_at") else ""
        out.append(f"{label:<15} {bar(lim['percent'])}  {reset}")
    ex = u.get("extra_usage") or {}
    if ex.get("is_enabled"):
        div = 10 ** ex.get("decimal_places", 2)
        out.append(f"{'extra usage':<15} {ex['used_credits'] / div:.2f} / "
                   f"{ex['monthly_limit'] / div:.2f} {ex.get('currency', '')} this month")
    return out


# ---------- claude-swap ----------

def swap_accounts() -> list[dict]:
    """The accounts claude-swap manages, with the usage it keeps for them; none where it is not installed."""
    if not shutil.which("cswap"):
        return []
    r = subprocess.run(["cswap", "list", "--json"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise ProfileError(f"cswap list --json failed ({r.returncode}): {r.stderr.strip()[:200]}")
    return json.loads(r.stdout)["accounts"]


def swap_report(a: dict) -> list[str]:
    """One claude-swap account, in the lines of claude_report (Almir 2026-12-25: its old profile folder showed
    'access token expired' the morning after he had logged in, because only claude-swap renews the token)."""
    plan = a.get("plan") or {}
    marks = (" · active" if a.get("active") else "") + (" · held out of the rotation" if a.get("disabled") else "")
    out = [f"{a['email']}  {DIM}{a.get('organizationName', '')} · {plan.get('label')} · {plan.get('tier')}{marks}{RST}"]
    if a.get("loginExpiresAt"):
        out.append(f"login expires   {when(iso(a['loginExpiresAt']))}")
    status = a.get("usageStatus")
    u = a.get("usage") or a.get("lastGoodUsage")
    if not u:
        return out + [f"{YEL}no numbers (claude-swap: usage {status}){RST}"]
    if status != "ok":
        out.append(f"{YEL}last known numbers (claude-swap: usage {status}){RST}")
    limits = [(label, u[key]) for label, key in (("session (5h)", "fiveHour"), ("weekly (all)", "sevenDay"))
              if u.get(key)] + [(f"weekly {lim['name']}", lim) for lim in u.get("scoped") or []]
    for label, lim in limits:
        if lim.get("pct") is None:
            out.append(f"{label:<15} no number")
            continue
        reset = f"resets {when(iso(lim['resetsAt']))}" if lim.get("resetsAt") else ""
        out.append(f"{label:<15} {bar(lim['pct'])}  {reset}".rstrip())
    if u.get("spend"):
        out.append(f"{'extra usage':<15} {u['spend']['used']:.2f} / {u['spend']['limit']:.2f} {u['spend']['currency']}")
    if u.get("rejected"):
        until = u["rejected"].get("resetsAt")
        out.append(f"{RED}REFUSED by the server{' until ' + when(iso(until)) if until else ''}{RST}")
    return out


def outside_swap(folders, accounts) -> list:
    """[(profile folder, its address, its organization)] → the folders ai-usage reads itself: those not on a
    claude-swap account. An account is an address in an organization, as in claude-swap."""
    swapped = {(a["email"], a.get("organizationUuid")) for a in accounts}
    return [folder for folder, email, org in folders if (email, org) not in swapped]


# ---------- Codex ----------

def codex_profiles():
    return [HOME / ".codex"]


def codex_window(name: str, w: dict) -> str:
    hours = w["limit_window_seconds"] / 3600
    label = f"{name} ({hours:.0f}h)" if hours < 24 else f"{name} ({hours / 24:.0f}d)"
    return f"{label:<15} {bar(w['used_percent'])}  resets {when(w['reset_at'])}"


def codex_report(d: Path) -> list[str]:
    f = d / "auth.json"
    if not f.exists():
        return [f"{DIM}not logged in (no auth.json) — run: codex login{RST}"]
    a = json.loads(f.read_text())
    tok = a.get("tokens") or {}
    if not tok:
        return [f"{DIM}API-key mode, no ChatGPT login{RST}"]
    idt = jwt(tok["id_token"])
    auth = idt.get("https://api.openai.com/auth", {})
    out = [f"{idt.get('email', '?')}  {DIM}{auth.get('chatgpt_plan_type', '?')}{RST}"]
    access_exp = jwt(tok["access_token"])["exp"]
    out.append(f"{'login token':<15} expires {when(access_exp)}  {DIM}"
               f"(last refresh {ago_or_in(iso(a['last_refresh']))}; codex refreshes it on use){RST}")
    if access_exp < time.time():
        out.append(f"{YEL}access token expired — run codex in this profile once, then re-run{RST}")
        return out

    key = f"codex:{tok.get('account_id') or d.name}:{idt.get('email', '')}"
    u, stale = ask_once(key, lambda: http_get(
        "https://chatgpt.com/backend-api/wham/usage",
        {"Authorization": f"Bearer {tok['access_token']}", "chatgpt-account-id": tok.get("account_id", "")}))
    if stale:
        out.append(f"{YEL}last known numbers ({stale}){RST}")
    rl = u.get("rate_limit") or {}
    for name, key in (("primary", "primary_window"), ("secondary", "secondary_window")):
        if rl.get(key):
            out.append(codex_window(name, rl[key]))
    for extra in u.get("additional_rate_limits") or []:
        out.append(f"{DIM}{json.dumps(extra)[:120]}{RST}")
    if rl.get("limit_reached"):
        out.append(f"{RED}LIMIT REACHED{RST}")
    c = u.get("credits") or {}
    if c.get("has_credits"):
        out.append(f"{'credits':<15} balance {float(c['balance']):,.0f}")
    resets = (u.get("rate_limit_reset_credits") or {}).get("available_count")
    if resets:
        out.append(f"{'limit resets':<15} {resets} manual reset(s) available")
    return out


# ---------- main ----------

def run(fn):
    try:
        return fn(), None
    except Exception as e:  # reported per profile below and fails the exit code
        return None, f"{type(e).__name__}: {e}"


def profile_name(d: Path) -> str:
    return d.name.split("-", 1)[1] if "-" in d.name else "default"


def main_weekly():
    """One line for the status line: each logged-in Claude profile's weekly %."""
    dirs = [d for d in claude_profiles() if (keychain_oauth(d) or {}).get("expiresAt")]  # logged in at all
    with ThreadPoolExecutor(max(1, len(dirs))) as ex:
        pcts = list(ex.map(weekly_percent, dirs))
    print(weekly_line([(profile_name(d), pct, stale) for d, (pct, stale) in zip(dirs, pcts)]))


def fetch_rows():
    dirs = [d for d in claude_profiles() if (keychain_oauth(d) or {}).get("expiresAt")]
    with ThreadPoolExecutor(max(1, len(dirs))) as ex:
        return list(ex.map(session_row, dirs))


def main_switch_hint(current):
    """JSON for the switch-local band: this profile's 5-hour % and the freshest profile to switch to."""
    print(json.dumps(switch_hint(fetch_rows(), current)))


def main():
    if sys.argv[1:] == ["--weekly-line"]:
        return main_weekly()
    if sys.argv[1:2] == ["--switch-hint"]:
        # The profile this Claude runs on: an argument, else its CLAUDE_CONFIG_DIR (absent = default).
        here = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
        return main_switch_hint(sys.argv[2] if len(sys.argv) > 2 else profile_name(here))
    # claude-swap failing must not take the other accounts' numbers with it: every folder is read then, and the
    # failure is an ERROR line of its own that fails the exit code.
    accounts, swap_error = run(swap_accounts)
    folders = []
    for d in claude_profiles():
        acct, _ = run(lambda d=d: oauth_account(d))  # an unreadable folder stays in: claude_report reports it
        folders.append((d, (acct or {}).get("emailAddress"), (acct or {}).get("organizationUuid")))
    jobs = [("CLAUDE", profile_name(d), lambda d=d: claude_report(d)) for d in outside_swap(folders, accounts or [])] + \
           [("CLAUDE-SWAP", a.get("alias") or str(a["number"]), lambda a=a: swap_report(a)) for a in accounts or []] + \
           ([("CLAUDE-SWAP", "cswap", lambda: (_ for _ in ()).throw(ProfileError(swap_error)))] if swap_error else []) + \
           [("CODEX", profile_name(d), lambda d=d: codex_report(d)) for d in codex_profiles()]
    with ThreadPoolExecutor(len(jobs)) as ex:
        results = list(ex.map(lambda j: run(j[2]), jobs))

    print(f"{DIM}{datetime.now().strftime('%a %d %b %H:%M')}{RST}")
    failed, section = False, None
    for (prod, name, _), (lines, err) in zip(jobs, results):
        if prod != section:
            section = prod
            print(f"\n{BOLD}{prod}{RST}")
        print(f"  {BOLD}{name:<12}{RST}", end="")
        if err:
            failed = True
            print(f"{RED}ERROR {err}{RST}")
            continue
        print(lines[0])
        for line in lines[1:]:
            print(f"  {'':<12}  {line}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Move the running Claude session to another profile, in this same Terminal window.

`switch.py <profile>`   (run by /switch, inside the session) leaves a request for this terminal tab
                        and ends Claude.
`switch.py --browser`   (run by /browser) the same, onto the profile named in ~/.claude/browser-profile: the
                        account the Chrome extension is signed in to. The active profile is left alone, so
                        plain `claude` keeps opening what it opened before.
`switch.py --back`      (run by /back) restarts the window on the profile it was on before /browser, without
                        the browser, and also leaves the active profile alone.
`switch.py resume <f>`  (run by tools/claude-router/claude-session once Claude has exited) copies the
                        now-complete transcript into the target profile, makes it the active profile
                        (not after a /browser) and resumes the conversation there. No launcher and no router: the window
                        keeps the colour it started with (Almir, 2026-12-05).
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

BLUEPRINT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BLUEPRINT / "tools" / "auto-continue"))
from auto_continue import prepare_resume  # noqa: E402

KILL_DELAY_S = 2  # lets the /switch tool call return before Claude is ended
MAX_REQUEST_AGE_S = 60  # older = left over from a tab closed mid-switch: never resume it
SESSION = BLUEPRINT / "tools" / "claude-router" / "claude-session"


def ps(field, pid):
    out = subprocess.run(["ps", "-o", f"{field}=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return out or None


def find_session(pid, parent_of, comm_of, sessions_dir: Path):
    """Walk up from `pid` to the claude process that has a session file; return that file's JSON."""
    while pid and pid > 1:
        comm = comm_of(pid) or ""
        f = sessions_dir / f"{pid}.json"
        if Path(comm).name == "claude" and f.exists():
            return json.loads(f.read_text())
        pid = parent_of(pid)
    raise SystemExit("not running inside a Claude session")


def set_active(home: Path, target):
    """Make `target` the profile the `claude` router opens from now on."""
    (home / ".claude" / "active-profile").write_text(f"{target}\n")


def activate(home: Path, req):
    """After a /switch the target is what plain `claude` opens next; after a /browser it is not."""
    if not req.get("keep_active"):
        set_active(home, req["target"])


def browser_profile(home: Path):
    """The profile whose account the Chrome extension is signed in to: one name in ~/.claude/browser-profile."""
    f = home / ".claude" / "browser-profile"
    if not f.is_file():
        raise SystemExit(f"no {f}: write the browser profile's name into it (echo <profile> > {f})")
    name = f.read_text().strip().removeprefix("claude-")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise SystemExit(f"{f} must hold one profile name and nothing else, it holds {f.read_text()!r}")
    return name


def write_request(home: Path, tty, target, sid, cwd, now=None, keep_active=False, in_place=False, chrome=False):
    """Ask the claude-session wrapper of terminal tab `tty` to resume `sid` on `target`."""
    if not tty or tty == "??":
        raise SystemExit("this Claude has no terminal tab, so nothing can restart it in place")
    f = home / ".claude" / "switch-requests" / tty
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"target": target, "sid": sid, "cwd": cwd, "keep_active": keep_active,
                             "in_place": in_place, "chrome": chrome,
                             "at": time.time() if now is None else now}))
    return f


def take_request(f: Path, now=None):
    text = f.read_text()
    f.unlink()  # one request, one restart: a broken or failed one must not fire again on the next exit
    req = json.loads(text)
    age = (time.time() if now is None else now) - req["at"]
    if age > MAX_REQUEST_AGE_S:
        raise SystemExit(f"ignored a /switch request {age:.0f} s old (to {req['target']}): "
                         "left over from a tab closed mid-switch")
    return req


def resume_command(target, sid):
    """By-hand fallback only: the target's launcher (claude-<name>, or the router for default)."""
    return ["claude" if target == "default" else f"claude-{target}", "--resume", sid]


def resume_env(env):
    """The launchers set their own profile; the old one must not leak into the new process."""
    drop = {"CLAUDE_CONFIG_DIR", "CLAUDE_INSTANCE", "CLAUDE_SESSION_WRAPPED"}
    return {k: v for k, v in env.items() if k not in drop}


def resume_exec(home: Path, target, sid, env, chrome=False):
    """claude-session + the real binary with the target's profile: no colour change, no router race."""
    env = resume_env(env)
    if target != "default":
        env |= {"CLAUDE_CONFIG_DIR": str(home / f".claude-{target}"), "CLAUDE_INSTANCE": target}
    cmd = [str(SESSION), str(home / ".local" / "bin" / "claude"),
           "--dangerously-skip-permissions", "--verbose", *(["--chrome"] if chrome else []), "--resume", sid]
    return cmd, env


def current_profile():
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
    return config, (config.name.removeprefix(".claude-") if config.name != ".claude" else "default")


def this_session(config: Path):
    return find_session(os.getppid(), lambda p: int(ps("ppid", p) or 0), lambda p: ps("comm", p),
                        config / "sessions")


def origin_file(home: Path, sid):
    """Where /browser writes down the profile a window came from, for /back."""
    return home / ".claude" / "browser-origin" / sid


def back():
    config, current = current_profile()
    f = origin_file(Path.home(), this_session(config)["sessionId"])
    if not f.is_file():
        raise SystemExit("this window did not come here through /browser, so there is no way back on record: "
                         "use /switch <profile>")
    request(f.read_text().strip(), keep_active=True)  # the record goes once the restart has happened (resume)


def forget_origin(home: Path, req):
    """A window that has left the browser profile (a /back, or a /switch elsewhere) has no way back any more."""
    if not req.get("chrome"):
        origin_file(home, req["sid"]).unlink(missing_ok=True)


def request(target, keep_active=False, chrome=False):
    config, current = current_profile()
    in_place = target == current
    if in_place and not chrome:
        raise SystemExit(f"this session is already on {target}")
    target_dir = Path.home() / (".claude" if target == "default" else f".claude-{target}")
    if not target_dir.is_dir():
        raise SystemExit(f"no profile {target_dir}")
    s = this_session(config)
    # /browser on the browser profile: a window started without the browser (a profile where Claude in Chrome was
    # never switched on) is restarted in place with it (Almir 2026-12-24: the first /browser landed without it).
    if in_place and "--chrome" in (ps("args", s["pid"]) or "").split():
        raise SystemExit(f"this session is already on {target} with the browser switched on")
    if os.environ.get("CLAUDE_SESSION_WRAPPED") != "1":
        if in_place:
            raise SystemExit("this window's Claude was not started through claude-session, so nothing would "
                             "restart it. Type /exit, then run:\n  "
                             f"cd {shlex.quote(s['cwd'])} && claude-{target} --chrome --resume {s['sessionId']}")
        prepare_resume(Path.home(), target, s["sessionId"])  # copied now, so the by-hand resume finds it
        activate(Path.home(), {"target": target, "keep_active": keep_active})
        raise SystemExit("this window's Claude was not started through claude-session, so nothing would "
                         "restart it. The conversation is already copied. Type /exit, then run:\n  "
                         f"cd {shlex.quote(s['cwd'])} && " + shlex.join(resume_command(target, s["sessionId"])))
    os.kill(s["pid"], 0)  # fails loud now if we may not signal Claude, instead of silently later
    if chrome and not in_place:  # /browser from another profile: /back returns there. Before the request: no
        f = origin_file(Path.home(), s["sessionId"])  # restart may be queued without its way back
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{current}\n")
    write_request(Path.home(), ps("tty", s["pid"]), target, s["sessionId"], s["cwd"], keep_active=keep_active,
                  in_place=in_place, chrome=chrome)
    subprocess.Popen(["/bin/sh", "-c", f"sleep {KILL_DELAY_S}; kill -TERM {s['pid']}"],
                     start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"restarting this window on {target} in {KILL_DELAY_S} s")


def resume(req_file):
    req = take_request(Path(req_file))
    if not req.get("in_place"):
        prepare_resume(Path.home(), req["target"], req["sid"], move=True)  # Claude has ended: move the chat over
    activate(Path.home(), req)
    forget_origin(Path.home(), req)
    os.chdir(req["cwd"])
    # A /browser restart always starts with the browser, whatever the profile's own setting is.
    cmd, env = resume_exec(Path.home(), req["target"], req["sid"], os.environ, chrome=bool(req.get("chrome")))
    os.execve(cmd[0], cmd, env)


def main(argv):
    if len(argv) == 2 and argv[0] == "resume":
        resume(argv[1])
    elif argv == ["--browser"]:
        request(browser_profile(Path.home()), keep_active=True, chrome=True)
    elif argv == ["--back"]:
        back()
    elif len(argv) == 1:
        request(argv[0].removeprefix("claude-"))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

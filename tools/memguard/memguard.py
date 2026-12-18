#!/usr/bin/env python3
"""memguard: one Gradle build at a time, only with enough free memory; a watcher kills builds under memory pressure.

Spec: README.md next to this file.
"""
import argparse
import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

HOME = Path.home()
NORMAL, WARNING, CRITICAL = 1, 2, 4
PRESSURE = {NORMAL: "normal", WARNING: "warning", CRITICAL: "critical"}
TEST_RUNNER = "node (vitest"  # the process title of a vitest main process and of each of its workers
BUILD_MARKS = {
    "org.gradle.launcher.daemon.bootstrap.GradleDaemon": "GradleDaemon",
    "org.jetbrains.kotlin.daemon.KotlinCompileDaemon": "KotlinCompileDaemon",
}


def sysctl(name):
    return int(subprocess.run(["sysctl", "-n", name], check=True, capture_output=True, text=True).stdout)


def read_memory():
    return sysctl("kern.memorystatus_level"), sysctl("kern.memorystatus_vm_pressure_level")


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def parse_builds(ps_text):
    """(pid, rss_kb, name) of Gradle and Kotlin build JVMs: the program is java and the daemon class is an argument
    of its own. A program that only mentions the class name (an editor, a grep) is not a build."""
    out = []
    for line in ps_text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3:
            continue
        if parts[2].startswith(TEST_RUNNER):
            out.append((int(parts[0]), int(parts[1]), "vitest"))
            continue
        program = parts[2].split(" -", 1)[0]
        if program != "java" and not program.endswith("/java"):
            continue
        words = parts[2].split()
        for mark, name in BUILD_MARKS.items():
            if mark in words:
                out.append((int(parts[0]), int(parts[1]), name))
    return out


def parse_waiting(ps_text):
    """Pids of builds that wait at the gate right now (they run `memguard acquire --pid N`)."""
    return {int(m) for m in re.findall(r"memguard acquire --pid (\d+)", ps_text)}


def parse_young(ps_text, limit_s=30):
    """Pids that started less than limit_s ago, from `ps -o pid=,etime=` ([[dd-]hh:]mm:ss)."""
    out = set()
    for line in ps_text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        days, _, clock = parts[1].rpartition("-")
        nums = [int(x) for x in clock.split(":")]
        secs = int(days or 0) * 86400 + sum(n * 60 ** i for i, n in enumerate(reversed(nums)))
        if secs < limit_s:
            out.add(int(parts[0]))
    return out


def list_young():
    return parse_young(subprocess.run(["ps", "-xo", "pid=,etime="], check=True, capture_output=True, text=True).stdout)


def own_processes():
    # Without -a: this user's processes only. Another user's build is not ours to kill.
    return subprocess.run(["ps", "-xo", "pid=,rss=,command="], check=True, capture_output=True, text=True).stdout


def list_builds():
    return parse_builds(own_processes())


def list_waiting():
    return parse_waiting(own_processes())


def kill_pid(pid):
    """True when the kill was delivered, False when the process had already ended by itself."""
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return False
    return True


def notify_mac(text):
    r = subprocess.run(
        ["osascript", "-e", f'display notification {json.dumps(text)} with title "memguard"'],
        capture_output=True, text=True,
    )
    return None if r.returncode == 0 else (r.stderr.strip() or f"osascript exit {r.returncode}")


def say_stderr(text):
    print(f"memguard: {text}", file=sys.stderr, flush=True)


def setting(name, default):
    """An integer from the environment. Empty counts as unset: a Gradle daemon passes a variable that the
    previous build had and this one has not as an empty string."""
    return int(os.environ.get(name) or default)


@dataclass
class Env:
    slot: Path = HOME / ".cache/memguard/slot.json"
    log: Path = HOME / "Library/Logs/memguard.log"
    min_free: int = setting("MEMGUARD_MIN_FREE", 25)
    wait_s: int = setting("MEMGUARD_WAIT_S", 1800)
    stale_s: int = setting("MEMGUARD_STALE_S", 5400)
    poll_s: int = 10
    grace_s: int = setting("MEMGUARD_GRACE_S", 120)
    memory: Callable = read_memory
    alive: Callable = pid_alive
    builds: Callable = list_builds
    waiting: Callable = list_waiting
    young: Callable = list_young
    kill: Callable = kill_pid
    sleep: Callable = time.sleep
    clock: Callable = time.time
    say: Callable = say_stderr
    notify: Callable = notify_mac


def log(e, text):
    e.log.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.clock()))
    with e.log.open("a") as f:
        f.write(f"{stamp} {text}\n")


@contextlib.contextmanager
def locked(e):
    """One process at a time reads-and-changes the slot, so two builds cannot both take it."""
    e.slot.parent.mkdir(parents=True, exist_ok=True)
    with open(e.slot.parent / "lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _holder(e):
    """The slot's content while it is held by a live, not stale build; else None (and a dead, stale or unreadable
    file is removed). Only inside locked(e); holder(e) is the locked form."""
    try:
        text = e.slot.read_text()
    except FileNotFoundError:
        return None
    try:
        h = json.loads(text)
        h["pid"], h["label"], h["since"]
    except (ValueError, KeyError, TypeError):
        log(e, f"unreadable slot file removed: {text[:80]!r}")
        e.slot.unlink(missing_ok=True)
        return None
    if not e.alive(h["pid"]):
        e.slot.unlink(missing_ok=True)
        return None
    age = e.clock() - h["since"]
    if age > e.stale_s:
        log(e, f"stale slot taken over: pid {h['pid']} ({h['label']}) held it for {int(age)} s")
        e.slot.unlink(missing_ok=True)
        return None
    return h


def holder(e):
    with locked(e):
        return _holder(e)


def take(e, pid, label):
    with locked(e):
        h = _holder(e)
        if h and h["pid"] != pid:
            return False
        part = e.slot.with_suffix(".part")
        part.write_text(json.dumps({"pid": pid, "label": label, "since": e.clock()}))
        os.replace(part, e.slot)  # whole file or none: a reader never sees a half-written slot
        return True


# Almir 2026-12-18: a build waited 11 minutes behind another session while a second Mac stood idle.
TIP_AFTER_S = 120
TIP = ("tip: this Mac is busy. Another Mac can build over SSH: see the table 'SSH to Almir's other machines' in "
       "ai-dev-blueprint/setup.md and the note next to its key (~/.ssh/<key>.README.md)")


def acquire(e, pid, label):
    start, last_said, tipped = e.clock(), None, False
    while True:
        free, pressure = e.memory()
        h = holder(e)
        if h and h["pid"] != pid:
            why = f"another build holds the slot: pid {h['pid']} ({h['label']})"
        elif free < e.min_free:
            why = f"only {free} % of memory is free (needs {e.min_free} %)"
        elif pressure > NORMAL:
            why = f"memory pressure is {PRESSURE.get(pressure, pressure)}"
        elif take(e, pid, label):
            if last_said is not None:
                e.say(f"starting {label} after {int(e.clock() - start)} s")
            return 0
        else:
            why = "another build took the slot first"
        waited = e.clock() - start
        if waited >= e.wait_s:
            e.say(f"gave up after {int(waited)} s, {label} was not started: {why}")
            log(e, f"gave up: pid {pid} ({label}) after {int(waited)} s: {why}")
            return 1
        if last_said is None or e.clock() - last_said >= 30:
            e.say(f"{label} waits: {why}")
            last_said = e.clock()
        if not tipped and waited >= TIP_AFTER_S:
            e.say(TIP)
            tipped = True
        e.sleep(e.poll_s)


def release(e, pid):
    with locked(e):
        h = _holder(e)
        if h and h["pid"] == pid:
            e.slot.unlink(missing_ok=True)


@dataclass
class WatchState:
    since: Optional[float] = None  # when the pressure left normal
    killed: set = field(default_factory=set)


def end(e, pid, rss_kb, name, what, free, pressure):
    if not e.kill(pid):
        return  # it ended by itself between the listing and the kill
    size = f", {rss_kb / 1048576:.1f} GB" if rss_kb else ""
    text = f"memory pressure {PRESSURE.get(pressure, pressure)}, {free} % free: killed {what}, {name} pid {pid}{size}"
    log(e, text)
    failed = e.notify(text)
    if failed:
        log(e, f"the notification could not be shown: {failed}")


def watch_step(e, st):
    free, pressure = e.memory()
    if pressure <= NORMAL:
        st.since = None
        return
    if st.since is None:
        st.since = e.clock()
    everything = pressure >= CRITICAL or e.clock() - st.since >= e.grace_s
    spared = e.waiting() | e.young()  # at the gate, or too new to have reached it
    for pid, rss_kb, name in e.builds():
        h = holder(e)  # read again for every kill: a build admitted a moment ago must not be taken for idle
        keep = h["pid"] if h else None
        if name == "vitest":
            if pressure >= CRITICAL:
                end(e, pid, rss_kb, name, "a test runner", free, pressure)
            continue
        if not everything:
            if pid == keep or pid in spared:
                continue
            if name == "KotlinCompileDaemon" and keep is not None:
                continue  # it may be the running build's compiler; we cannot tell whose it is
        end(e, pid, rss_kb, name, "the running build" if pid == keep else "an idle build process", free, pressure)
    if everything:
        h = holder(e)
        if h:
            if e.alive(h["pid"]):  # a build that runs outside a daemon (--no-daemon) is in no listing
                end(e, h["pid"], 0, "Gradle", "the running build", free, pressure)
            release(e, h["pid"])


def watch(e):
    st = WatchState()
    log(e, "watcher started")
    while True:
        watch_step(e, st)
        e.sleep(5)


def status(e):
    free, pressure = e.memory()
    h = holder(e)
    print(f"memory free: {free} %   pressure: {PRESSURE.get(pressure, pressure)}")
    print(f"slot: pid {h['pid']} ({h['label']}), {int(e.clock() - h['since'])} s" if h else "slot: free")
    for pid, rss_kb, name in e.builds():
        print(f"  {name} pid {pid}: {rss_kb / 1048576:.1f} GB")


def main(argv=None):
    p = argparse.ArgumentParser(prog="memguard", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("acquire")
    a.add_argument("--pid", type=int, required=True)
    a.add_argument("--label", default="build")
    r = sub.add_parser("release")
    r.add_argument("--pid", type=int, required=True)
    sub.add_parser("watch")
    sub.add_parser("status")
    args = p.parse_args(argv)
    e = Env()
    if args.cmd == "acquire":
        return acquire(e, args.pid, args.label)
    if args.cmd == "release":
        return release(e, args.pid)
    if args.cmd == "watch":
        return watch(e)
    return status(e)


if __name__ == "__main__":
    sys.exit(main())

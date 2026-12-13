#!/usr/bin/env python3
"""memguard: one Gradle build at a time, only with enough free memory; a watcher kills builds under memory pressure.

Spec: README.md next to this file.
"""
import argparse
import json
import os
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
    out = []
    for line in ps_text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3:
            continue
        for mark, name in BUILD_MARKS.items():
            if mark in parts[2]:
                out.append((int(parts[0]), int(parts[1]), name))
    return out


def list_builds():
    ps = subprocess.run(["ps", "-axo", "pid=,rss=,command="], check=True, capture_output=True, text=True).stdout
    return parse_builds(ps)


def kill_pid(pid):
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # it ended between the listing and the kill, which is the outcome we wanted


def notify_mac(text):
    subprocess.run(["osascript", "-e", f'display notification {json.dumps(text)} with title "memguard"'], check=False)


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
    grace_s: int = 15
    memory: Callable = read_memory
    alive: Callable = pid_alive
    builds: Callable = list_builds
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


def holder(e):
    """The slot's content while it is held by a live, not stale build; else None (and a dead or stale file is removed)."""
    try:
        h = json.loads(e.slot.read_text())
    except FileNotFoundError:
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


def take(e, pid, label):
    h = holder(e)
    if h and h["pid"] != pid:
        return False
    e.slot.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"pid": pid, "label": label, "since": e.clock()})
    if h:
        e.slot.write_text(body)
        return True
    try:
        fd = os.open(e.slot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False  # another build took it between our check and our write
    with os.fdopen(fd, "w") as f:
        f.write(body)
    return True


def acquire(e, pid, label):
    start, last_said = e.clock(), None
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
        e.sleep(e.poll_s)


def release(e, pid):
    try:
        h = json.loads(e.slot.read_text())
    except FileNotFoundError:
        return
    if h["pid"] == pid:
        e.slot.unlink(missing_ok=True)


@dataclass
class WatchState:
    since: Optional[float] = None  # when the pressure left normal
    killed: set = field(default_factory=set)


def watch_step(e, st):
    free, pressure = e.memory()
    if pressure <= NORMAL:
        st.since = None
        return
    if st.since is None:
        st.since = e.clock()
    h = holder(e)
    keep = h["pid"] if h else None
    everything = pressure >= CRITICAL or e.clock() - st.since >= e.grace_s
    for pid, rss_kb, name in e.builds():
        if pid == keep and not everything:
            continue
        e.kill(pid)
        what = "the running build" if pid == keep else "an idle build process"
        text = f"memory pressure {PRESSURE.get(pressure, pressure)}, {free} % free: killed {what}, {name} pid {pid}, {rss_kb / 1048576:.1f} GB"
        log(e, text)
        e.notify(text)
    if everything and h:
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

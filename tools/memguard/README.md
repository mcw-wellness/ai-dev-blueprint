# memguard: builds must not take the Mac down

**Why (Almir 2026-12-13):** the Mac restarted itself on 12-12 and 12-13 (`watchdog timeout: no checkins from
watchdogd`, "LOW swap space"). The low-memory reports showed 7–9 GB in Gradle build processes started by several
Claude sessions at once, on a 24 GB machine. „The runners should check memory and cpu … and should stop."

## What it does

| Part | Behaviour |
|---|---|
| **Gate** (before every Gradle build, any repo, any session) | A build starts only when (a) no other Gradle build holds the slot and (b) at least `MEMGUARD_MIN_FREE` % of memory is free (default 25 %, 6 GB of 24) and the Mac reports normal memory pressure. Otherwise it waits and prints why every 30 s. After `MEMGUARD_WAIT_S` (default 1800 s) it fails the build with a clear message. |
| **Watcher** (always running, launchd) | Every 5 s it reads the Mac's memory pressure. At **warning** it kills every Gradle and Kotlin build process that does not hold the slot (the idle ones). If the pressure is still not normal 15 s later, or it is **critical**, it also kills the build that holds the slot. Every kill is written to `~/Library/Logs/memguard.log` and shown as a macOS notification. |
| **Idle builds go away** | `~/.gradle/gradle.properties` sets `org.gradle.daemon.idletimeout=120000`: a Gradle process exits 2 minutes after its last build instead of 3 hours. |

CPU is not checked: a busy CPU slows the Mac but does not restart it, and one build at a time already caps it.

## Rules

- The slot is a file, `~/.cache/memguard/slot.json` (`pid`, `label`, `since`). It is free when the file is missing,
  its `pid` is no longer alive, or it is older than `MEMGUARD_STALE_S` (default 5400 s); a stale take-over is logged.
- A killed build fails loudly (Gradle reports the lost daemon); nothing is retried by memguard.
- `MEMGUARD_OFF=1` in the environment skips the gate for that build. The watcher has no off switch but
  `launchctl bootout gui/$UID/com.almir.memguard`.
- Memory is read from `kern.memorystatus_level` (free %) and `kern.memorystatus_vm_pressure_level`
  (1 normal, 2 warning, 4 critical). macOS only.

## Commands

```bash
memguard status                       # free %, pressure, who holds the slot, build processes and their size
memguard acquire --pid <pid> --label <text>   # used by the Gradle hook; blocks until the build may start
memguard release --pid <pid>
memguard watch                        # the launchd job
tools/memguard/install.sh             # copies memguard to ~/bin (run again after a change), Gradle hook, idle timeout, launchd job
```

## Files

- `memguard.py`, `test_memguard.py` (`python3 -m unittest` in this folder)
- `memguard.init.gradle` → `~/.gradle/init.d/memguard.init.gradle` (symlink): calls `acquire` before a build and
  `release` when it ends. Included builds and `buildSrc` are not gated a second time.
- `com.almir.memguard.plist` → `~/Library/LaunchAgents/`

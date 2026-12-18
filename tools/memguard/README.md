# memguard: builds must not take the Mac down

**Why (Almir 2026-12-13):** the Mac restarted itself on 12-12 and 12-13 (`watchdog timeout: no checkins from
watchdogd`, "LOW swap space"). The low-memory reports showed 7–9 GB in Gradle build processes started by several
Claude sessions at once, on a 24 GB machine. „The runners should check memory and cpu … and should stop."

## What it does

| Part | Behaviour |
|---|---|
| **Gate** (before every Gradle build, any repo, any session) | A build starts only when (a) no other Gradle build holds the slot and (b) at least `MEMGUARD_MIN_FREE` % of memory is free (default 25 %, 6 GB of 24) and the Mac reports normal memory pressure. Otherwise it waits and prints why every 30 s. After `MEMGUARD_WAIT_S` (default 1800 s) it fails the build with a clear message. |
| **Watcher** (always running, launchd) | Every 5 s it reads the Mac's memory pressure. At **warning** it kills this user's idle Gradle processes: not the build that holds the slot, not a build that waits at the gate or started less than 30 s ago (it has not reached the gate yet), and no Kotlin compiler while a build holds the slot (it may be that build's). If the pressure is still not normal 120 s later (`MEMGUARD_GRACE_S`; 15 s until 2026-12-17, raised by Almir after it killed builds at 45–50 % free), or it is **critical**, it kills every Gradle and Kotlin build process including the one that holds the slot, and frees the slot. At **critical** it also kills this user's vitest test runners (`node (vitest …)`): on 12-13 at 15:51 two parallel browser test runs held 17 GB. Every kill is written to `~/Library/Logs/memguard.log` and shown as a macOS notification. |
| **Idle builds go away** | `~/.gradle/gradle.properties` sets `org.gradle.daemon.idletimeout=120000`: a Gradle process exits 2 minutes after its last build instead of 3 hours. |

A build that has waited 2 minutes at the gate prints one tip: another Mac can build over SSH (the table „SSH to
Almir's other machines" in [setup.md](../../setup.md), the note next to the key). Almir 2026-12-18, after a build
waited 11 minutes behind another session: „this memory watcher should … remind you that … you could try building
over SSH on another Mac".

CPU is not checked: a busy CPU slows the Mac but does not restart it, and one build at a time already caps it.

## Rules

- The slot is a file, `~/.cache/memguard/slot.json` (`pid`, `label`, `since`). It is free when the file is missing,
  its `pid` is no longer alive, or it is older than `MEMGUARD_STALE_S` (default 5400 s); a stale take-over is logged.
- A killed build fails loudly (Gradle reports the lost daemon); nothing is retried by memguard.
- `MEMGUARD_OFF=1` in the environment skips the gate for that build. The watcher has no off switch but
  `launchctl bootout gui/$UID/com.almir.memguard`.
- Memory is read from `kern.memorystatus_level` (free %) and `kern.memorystatus_vm_pressure_level`
  (1 normal, 2 warning, 4 critical). macOS only.

## Known limits

- **A Gradle task that starts another Gradle build** (`./gradlew` inside a task) waits for its own parent and fails
  after `MEMGUARD_WAIT_S`. Start the inner build with `MEMGUARD_OFF=1`.
- **Configuration cache** (`org.gradle.configuration-cache=true`): Gradle refuses the hook's process call and its
  build-finished callback. No repo on this Mac had it on (2026-12-13); a repo that turns it on needs another hook.
- **Another Gradle user home** (`GRADLE_USER_HOME`, an Android Studio setting) does not load the hook or the idle
  timeout. The watcher still sees and kills those builds.
- A build killed by the watcher is not restarted.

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

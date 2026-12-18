import json
import os
import tempfile
import unittest
from pathlib import Path

import memguard as mg


class Fake:
    """A fake Mac: memory readings by time, live pids, build processes, a clock that sleep() moves."""

    def __init__(self, readings, alive=(), builds=()):
        self.readings = list(readings)  # (free_pct, pressure), the last one repeats
        self.alive = set(alive)
        self.builds = list(builds)  # (pid, rss_kb, name)
        self.now = 1000.0
        self.killed = []
        self.waiting = set()
        self.young = set()
        self.gone = set()  # pids that end between the listing and the kill
        self.lines = []
        self.dir = Path(tempfile.mkdtemp())

    def env(self, **kw):
        e = mg.Env(
            slot=self.dir / "slot.json",
            log=self.dir / "memguard.log",
            memory=self.memory,
            alive=lambda pid: pid in self.alive,
            builds=lambda: [b for b in self.builds if b[0] not in self.killed],
            waiting=lambda: set(self.waiting),
            young=lambda: set(self.young),
            kill=self.kill,
            sleep=self.sleep,
            clock=lambda: self.now,
            say=self.lines.append,
            notify=lambda text: None,
        )
        for k, v in kw.items():
            setattr(e, k, v)
        return e

    def memory(self):
        return self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]

    def kill(self, pid):
        if pid in self.gone:
            return False
        self.killed.append(pid)
        self.alive.discard(pid)
        return True

    def sleep(self, s):
        self.now += s


class Acquire(unittest.TestCase):
    def test_free_slot_and_enough_memory_starts_at_once(self):
        f = Fake([(60, 1)], alive={7})
        e = f.env()
        self.assertEqual(mg.acquire(e, 7, "kiosk"), 0)
        self.assertEqual(json.loads(e.slot.read_text())["pid"], 7)
        self.assertEqual(f.now, 1000.0)

    def test_waits_while_memory_is_low_then_starts(self):
        f = Fake([(10, 1), (10, 1), (40, 1)], alive={7})
        self.assertEqual(mg.acquire(f.env(), 7, "kiosk"), 0)
        self.assertGreater(f.now, 1000.0)
        self.assertTrue(any("10 %" in l for l in f.lines))

    def test_waits_while_pressure_is_not_normal(self):
        f = Fake([(60, 2), (60, 1)], alive={7})
        self.assertEqual(mg.acquire(f.env(), 7, "kiosk"), 0)
        self.assertGreater(f.now, 1000.0)

    def test_a_long_wait_points_once_to_building_on_another_mac(self):
        f = Fake([(10, 1)] * 40 + [(40, 1)], alive={7})
        self.assertEqual(mg.acquire(f.env(poll_s=5), 7, "kiosk"), 0)
        tips = [l for l in f.lines if "Another Mac can build" in l]
        self.assertEqual(len(tips), 1)
        self.assertIn("setup.md", tips[0])

    def test_a_short_wait_gives_no_tip(self):
        f = Fake([(10, 1), (10, 1), (40, 1)], alive={7})
        mg.acquire(f.env(poll_s=5), 7, "kiosk")
        self.assertFalse(any("Another Mac can build" in l for l in f.lines))

    def test_waits_for_another_live_holder(self):
        f = Fake([(60, 1)], alive={7, 8})
        e = f.env()
        mg.acquire(e, 8, "sdk")
        orig = f.sleep

        def sleep_then_finish(s):
            orig(s)
            mg.release(e, 8)

        e.sleep = sleep_then_finish
        self.assertEqual(mg.acquire(e, 7, "kiosk"), 0)
        self.assertEqual(json.loads(e.slot.read_text())["pid"], 7)
        self.assertTrue(any("sdk" in l for l in f.lines))

    def test_takes_over_from_a_dead_holder(self):
        f = Fake([(60, 1)], alive={7})
        e = f.env()
        e.slot.write_text(json.dumps({"pid": 99, "label": "gone", "since": 990}))
        self.assertEqual(mg.acquire(e, 7, "kiosk"), 0)
        self.assertEqual(f.now, 1000.0)

    def test_takes_over_from_a_stale_holder_and_logs_it(self):
        f = Fake([(60, 1)], alive={7, 8})
        e = f.env()
        e.slot.write_text(json.dumps({"pid": 8, "label": "old", "since": 1000 - 6000}))
        self.assertEqual(mg.acquire(e, 7, "kiosk"), 0)
        self.assertIn("stale", e.log.read_text())

    def test_same_pid_acquires_again(self):
        f = Fake([(60, 1)], alive={7})
        e = f.env()
        mg.acquire(e, 7, "a")
        self.assertEqual(mg.acquire(e, 7, "b"), 0)
        self.assertEqual(f.now, 1000.0)

    def test_gives_up_loudly_after_the_wait_limit(self):
        f = Fake([(5, 1)], alive={7})
        e = f.env(wait_s=120)
        self.assertEqual(mg.acquire(e, 7, "kiosk"), 1)
        self.assertFalse(e.slot.exists())
        self.assertTrue(any("gave up" in l for l in f.lines))

    def test_two_builds_cannot_both_take_a_free_slot(self):
        f = Fake([(60, 1)], alive={7, 8})
        e = f.env()
        self.assertTrue(mg.take(e, 7, "a"))
        self.assertFalse(mg.take(e, 8, "b"))


    def test_an_unreadable_slot_file_is_removed_and_logged(self):
        f = Fake([(60, 1)], alive={7})
        e = f.env()
        e.slot.write_text("")
        self.assertEqual(mg.acquire(e, 7, "kiosk"), 0)
        self.assertIn("unreadable", e.log.read_text())

    def test_a_late_starter_cannot_remove_a_fresh_holder(self):
        # B took over from a dead holder; A, which saw the same dead holder, must now see B and wait.
        f = Fake([(60, 1)], alive={7, 8})
        e = f.env()
        e.slot.write_text(json.dumps({"pid": 99, "label": "gone", "since": 990}))
        self.assertTrue(mg.take(e, 8, "b"))
        self.assertFalse(mg.take(e, 7, "a"))
        self.assertEqual(json.loads(e.slot.read_text())["pid"], 8)


class Release(unittest.TestCase):
    def test_release_frees_only_the_holders_slot(self):
        f = Fake([(60, 1)], alive={7, 8})
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        mg.release(e, 8)
        self.assertTrue(e.slot.exists())
        mg.release(e, 7)
        self.assertFalse(e.slot.exists())

    def test_release_without_a_slot_is_fine(self):
        mg.release(Fake([(60, 1)]).env(), 7)


class Watch(unittest.TestCase):
    def setUp(self):
        self.builds = [(7, 2_000_000, "GradleDaemon"), (8, 1_500_000, "GradleDaemon"), (9, 900_000, "KotlinCompileDaemon")]

    def test_normal_pressure_kills_nothing(self):
        f = Fake([(60, 1)], alive={7, 8, 9}, builds=self.builds)
        mg.watch_step(f.env(), mg.WatchState())
        self.assertEqual(f.killed, [])

    def test_warning_kills_idle_gradle_but_not_the_holder_or_its_compiler(self):
        f = Fake([(60, 1), (8, 2)], alive={7, 8, 9}, builds=self.builds)
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(f.killed, [8])  # 9 is a Kotlin compiler that may belong to the running build
        self.assertIn("warning", e.log.read_text())

    def test_warning_without_a_holder_kills_kotlin_too(self):
        f = Fake([(8, 2)], alive={7, 8, 9}, builds=self.builds)
        mg.watch_step(f.env(), mg.WatchState())
        self.assertEqual(sorted(f.killed), [7, 8, 9])

    def test_warning_spares_a_build_that_waits_at_the_gate(self):
        f = Fake([(60, 1), (8, 2)], alive={7, 8, 9}, builds=self.builds)
        f.waiting = {8}
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(f.killed, [])

    def test_warning_spares_a_build_process_that_just_started(self):
        # It has not reached the gate yet; the gate will hold it. At critical it goes like everything else.
        f = Fake([(8, 2)], alive={8}, builds=self.builds[1:2])
        f.young = {8}
        e = f.env()
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(f.killed, [])
        f.readings = [(3, 4)]
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(f.killed, [8])

    def test_a_holder_that_is_not_a_listed_daemon_is_killed_before_its_slot_is_freed(self):
        f = Fake([(60, 1), (3, 4)], alive={5, 8}, builds=self.builds[1:2])  # 5 runs with --no-daemon
        e = f.env()
        mg.acquire(e, 5, "no-daemon build")
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(sorted(f.killed), [5, 8])
        self.assertFalse(e.slot.exists())

    def test_a_process_that_ended_by_itself_is_not_reported_as_killed(self):
        f = Fake([(8, 2)], alive={8}, builds=self.builds[1:2])
        f.gone = {8}
        e = f.env()
        mg.watch_step(e, mg.WatchState())
        self.assertFalse(e.log.exists() and "killed" in e.log.read_text())

    def test_warning_that_stays_120_s_kills_the_holder_too(self):
        f = Fake([(60, 1), (8, 2)], alive={7, 8, 9}, builds=self.builds)
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        st = mg.WatchState()
        mg.watch_step(e, st)
        f.sleep(5)
        mg.watch_step(e, st)
        f.sleep(100)
        mg.watch_step(e, st)
        self.assertNotIn(7, f.killed)  # 105 s of warning: the running build survives (it was 15 s before 2026-12-17)
        f.sleep(15)
        mg.watch_step(e, st)
        self.assertIn(7, f.killed)
        self.assertFalse(e.slot.exists())

    def test_critical_kills_everything_at_once(self):
        f = Fake([(60, 1), (3, 4)], alive={7, 8, 9}, builds=self.builds)
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(sorted(f.killed), [7, 8, 9])

    def test_test_runners_are_killed_only_at_critical(self):
        tests = [(21, 2_000_000, "vitest"), (22, 1_000_000, "vitest")]
        f = Fake([(20, 2)], alive={21, 22}, builds=tests)
        e, st = f.env(), mg.WatchState()
        mg.watch_step(e, st)
        f.sleep(60)
        mg.watch_step(e, st)  # warning for a minute: test runners stay
        self.assertEqual(f.killed, [])
        f.readings = [(5, 4)]
        mg.watch_step(e, st)
        self.assertEqual(sorted(f.killed), [21, 22])
        self.assertIn("test runner", e.log.read_text())

    def test_back_to_normal_resets_the_timer(self):
        f = Fake([(8, 2), (60, 1), (8, 2)], alive={7}, builds=self.builds[:1])
        e = f.env()
        e.slot.write_text(json.dumps({"pid": 7, "label": "kiosk", "since": 1000}))
        st = mg.WatchState()
        mg.watch_step(e, st)
        f.sleep(20)
        mg.watch_step(e, st)  # normal
        f.sleep(5)
        mg.watch_step(e, st)  # warning again, fresh
        self.assertEqual(f.killed, [])


class Settings(unittest.TestCase):
    def test_empty_variable_counts_as_unset(self):
        os.environ["MEMGUARD_TEST_X"] = ""
        self.assertEqual(mg.setting("MEMGUARD_TEST_X", 25), 25)
        os.environ["MEMGUARD_TEST_X"] = "40"
        self.assertEqual(mg.setting("MEMGUARD_TEST_X", 25), 40)
        del os.environ["MEMGUARD_TEST_X"]
        self.assertEqual(mg.setting("MEMGUARD_TEST_X", 25), 25)


class Parse(unittest.TestCase):
    def test_build_processes_are_found_in_ps_output(self):
        ps = (
            "  101 2048000 /jbr/bin/java -Xmx2048m org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.11.1\n"
            "  102  900000 /jbr/bin/java -cp x org.jetbrains.kotlin.daemon.KotlinCompileDaemon --daemon-runFilesPath\n"
            "  103  500000 /Applications/Studio.app/Contents/MacOS/studio\n"
            "  104   64000 /jbr/bin/java -Xmx64m -Dorg.gradle.appname=gradlew -jar gradle-wrapper.jar assemble\n"
        )
        self.assertEqual(mg.parse_builds(ps), [(101, 2048000, "GradleDaemon"), (102, 900000, "KotlinCompileDaemon")])

    def test_java_in_a_path_with_a_space_is_found(self):
        ps = "  7 300000 /Applications/Android Studio.app/Contents/jbr/Contents/Home/bin/java -Xmx2g org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.11.1\n"
        self.assertEqual(mg.parse_builds(ps), [(7, 300000, "GradleDaemon")])

    def test_a_program_that_only_mentions_the_name_is_not_a_build(self):
        ps = (
            "  201 90000 vim +/org.gradle.launcher.daemon.bootstrap.GradleDaemon build.log\n"
            "  202 90000 grep -r org.gradle.launcher.daemon.bootstrap.GradleDaemon .\n"
        )
        self.assertEqual(mg.parse_builds(ps), [])

    def test_vitest_test_runners_are_found(self):
        ps = "  401 400000 node (vitest 6)\n  402 90000 node (vitest)\n  403 90000 node /x/node_modules/.bin/astro build\n"
        self.assertEqual(mg.parse_builds(ps), [(401, 400000, "vitest"), (402, 90000, "vitest")])

    def test_processes_younger_than_30_s_are_found(self):
        ps = "  501 00:05 java\n  502 00:45 java\n  503 01:02:03 java\n  504 2-00:00:01 java\n  505 00:29 node\n"
        self.assertEqual(mg.parse_young(ps), {501, 505})

    def test_builds_waiting_at_the_gate_are_found(self):
        ps = (
            "  301 20000 /usr/bin/python3 /Users/x/bin/memguard acquire --pid 101 --label /repo assemble\n"
            "  302 20000 /usr/bin/python3 /Users/x/bin/memguard watch\n"
        )
        self.assertEqual(mg.parse_waiting(ps), {101})


if __name__ == "__main__":
    unittest.main()

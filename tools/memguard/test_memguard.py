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
        self.lines = []
        self.dir = Path(tempfile.mkdtemp())

    def env(self, **kw):
        e = mg.Env(
            slot=self.dir / "slot.json",
            log=self.dir / "memguard.log",
            memory=self.memory,
            alive=lambda pid: pid in self.alive,
            builds=lambda: [b for b in self.builds if b[0] not in self.killed],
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
        self.killed.append(pid)
        self.alive.discard(pid)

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

    def test_warning_kills_the_builds_that_do_not_hold_the_slot(self):
        f = Fake([(60, 1), (8, 2)], alive={7, 8, 9}, builds=self.builds)
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(sorted(f.killed), [8, 9])
        self.assertIn("warning", e.log.read_text())

    def test_warning_that_stays_15_s_kills_the_holder_too(self):
        f = Fake([(60, 1), (8, 2)], alive={7, 8, 9}, builds=self.builds)
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        st = mg.WatchState()
        mg.watch_step(e, st)
        f.sleep(5)
        mg.watch_step(e, st)
        self.assertNotIn(7, f.killed)
        f.sleep(10)
        mg.watch_step(e, st)
        self.assertIn(7, f.killed)
        self.assertFalse(e.slot.exists())

    def test_critical_kills_everything_at_once(self):
        f = Fake([(60, 1), (3, 4)], alive={7, 8, 9}, builds=self.builds)
        e = f.env()
        mg.acquire(e, 7, "kiosk")
        mg.watch_step(e, mg.WatchState())
        self.assertEqual(sorted(f.killed), [7, 8, 9])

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


if __name__ == "__main__":
    unittest.main()

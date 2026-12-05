import json
import os
import tempfile
import unittest
from pathlib import Path

import switch


class FindSession(unittest.TestCase):
    def test_walks_up_to_the_claude_process_with_a_session_file(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "300.json").write_text('{"pid": 300, "sessionId": "s1", "cwd": "/work"}')
            parents = {100: 200, 200: 300, 300: 1}
            comms = {100: "/bin/zsh", 200: "bash", 300: "claude"}
            s = switch.find_session(100, parents.get, comms.get, Path(d))
            self.assertEqual((s["sessionId"], s["cwd"]), ("s1", "/work"))

    def test_no_claude_above_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                switch.find_session(100, {100: 1}.get, {100: "zsh"}.get, Path(d))


class Request(unittest.TestCase):
    def test_request_is_keyed_by_the_terminal_tab_and_names_target_session_and_dir(self):
        with tempfile.TemporaryDirectory() as d:
            f = switch.write_request(Path(d), "ttys001", "eventus", "s1", "/work")
            self.assertEqual(f, Path(d) / ".claude" / "switch-requests" / "ttys001")
            self.assertEqual(json.loads(f.read_text()), {"target": "eventus", "sid": "s1", "cwd": "/work"})

    def test_no_terminal_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            for tty in ("", "??"):
                with self.assertRaises(SystemExit):
                    switch.write_request(Path(d), tty, "eventus", "s1", "/work")


class ResumeCommand(unittest.TestCase):
    def test_named_profile_resumes_through_its_coloured_launcher(self):
        self.assertEqual(switch.resume_command("eventus", "s1"), ["claude-eventus", "--resume", "s1"])

    def test_default_resumes_through_the_router(self):
        self.assertEqual(switch.resume_command("default", "s1"), ["claude", "--resume", "s1"])

    def test_resume_env_drops_the_old_profile(self):
        env = switch.resume_env({"CLAUDE_CONFIG_DIR": "/x", "CLAUDE_INSTANCE": "eventus2",
                                 "CLAUDE_SESSION_WRAPPED": "1", "PATH": "/bin"})
        self.assertEqual(env, {"PATH": "/bin"})


class TakeRequest(unittest.TestCase):
    def test_reads_and_removes_the_request(self):
        with tempfile.TemporaryDirectory() as d:
            f = switch.write_request(Path(d), "ttys001", "eventus", "s1", "/work")
            self.assertEqual(switch.take_request(f), {"target": "eventus", "sid": "s1", "cwd": "/work"})
            self.assertFalse(f.exists())


class ActiveProfile(unittest.TestCase):
    def test_switch_makes_the_target_the_profile_claude_opens_next(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            switch.set_active(Path(d), "eventus2")
            self.assertEqual((Path(d) / ".claude" / "active-profile").read_text(), "eventus2\n")


if __name__ == "__main__":
    unittest.main()

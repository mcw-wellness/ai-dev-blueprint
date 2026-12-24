import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
            f = switch.write_request(Path(d), "ttys001", "example", "s1", "/work")
            self.assertEqual(f, Path(d) / ".claude" / "switch-requests" / "ttys001")
            req = json.loads(f.read_text())
            self.assertEqual({k: req[k] for k in ("target", "sid", "cwd")},
                             {"target": "example", "sid": "s1", "cwd": "/work"})
            self.assertIn("at", req)

    def test_no_terminal_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            for tty in ("", "??"):
                with self.assertRaises(SystemExit):
                    switch.write_request(Path(d), tty, "example", "s1", "/work")


class ResumeExec(unittest.TestCase):
    """Resume keeps the window's colour: claude-session + the real binary, no launcher, no router."""
    def test_named_profile_gets_its_config_dir_and_no_colour_launcher(self):
        cmd, env = switch.resume_exec(Path("/h"), "example", "s1",
                                      {"CLAUDE_CONFIG_DIR": "/h/.claude-example2", "CLAUDE_INSTANCE": "example2",
                                       "CLAUDE_SESSION_WRAPPED": "1", "PATH": "/bin"})
        self.assertEqual(cmd, [str(switch.SESSION), "/h/.local/bin/claude",
                               "--dangerously-skip-permissions", "--verbose", "--resume", "s1"])
        self.assertEqual(env, {"PATH": "/bin", "CLAUDE_CONFIG_DIR": "/h/.claude-example", "CLAUDE_INSTANCE": "example"})

    def test_default_runs_without_a_config_dir_and_skips_the_router(self):
        cmd, env = switch.resume_exec(Path("/h"), "default", "s1", {"CLAUDE_CONFIG_DIR": "/x", "PATH": "/bin"})
        self.assertEqual(cmd[1], "/h/.local/bin/claude")
        self.assertEqual(env, {"PATH": "/bin"})


class ResumeCommand(unittest.TestCase):
    """Only for the by-hand fallback (a window started before claude-session)."""
    def test_named_profile_resumes_through_its_coloured_launcher(self):
        self.assertEqual(switch.resume_command("example", "s1"), ["claude-example", "--resume", "s1"])

    def test_default_resumes_through_the_router(self):
        self.assertEqual(switch.resume_command("default", "s1"), ["claude", "--resume", "s1"])

    def test_resume_env_drops_the_old_profile(self):
        env = switch.resume_env({"CLAUDE_CONFIG_DIR": "/x", "CLAUDE_INSTANCE": "example2",
                                 "CLAUDE_SESSION_WRAPPED": "1", "PATH": "/bin"})
        self.assertEqual(env, {"PATH": "/bin"})


class TakeRequest(unittest.TestCase):
    def test_malformed_request_is_removed_before_it_fails(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "ttys001"
            f.write_text('{"target": "even')
            with self.assertRaises(ValueError):
                switch.take_request(f)
            self.assertFalse(f.exists())

    def test_stale_request_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            f = switch.write_request(Path(d), "ttys001", "example", "s1", "/work", now=1000.0)
            with self.assertRaises(SystemExit):
                switch.take_request(f, now=1000.0 + switch.MAX_REQUEST_AGE_S + 1)
            self.assertFalse(f.exists())

    def test_reads_and_removes_the_request(self):
        with tempfile.TemporaryDirectory() as d:
            f = switch.write_request(Path(d), "ttys001", "example", "s1", "/work")
            req = switch.take_request(f)
            self.assertEqual((req["target"], req["sid"], req["cwd"]), ("example", "s1", "/work"))
            self.assertFalse(f.exists())


class ActiveProfile(unittest.TestCase):
    def test_switch_makes_the_target_the_profile_claude_opens_next(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            switch.set_active(Path(d), "example2")
            self.assertEqual((Path(d) / ".claude" / "active-profile").read_text(), "example2\n")


class Browser(unittest.TestCase):
    """/browser: the same restart as /switch, onto the profile named in ~/.claude/browser-profile (the account the
    Chrome extension is signed in to), and plain `claude` keeps opening what it opened before."""
    def test_browser_profile_is_read_from_its_file(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            (Path(d) / ".claude" / "browser-profile").write_text("claude-example2\n")
            self.assertEqual(switch.browser_profile(Path(d)), "example2")

    def test_no_browser_profile_file_is_an_error_that_says_how_to_set_it(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                switch.browser_profile(Path(d))
            self.assertIn("browser-profile", str(e.exception))

    def test_a_browser_profile_file_without_one_plain_name_is_an_error_that_names_the_file(self):
        for text in ("", "\n", "example2/\n", "example2\n# note\n", "../x\n"):
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / ".claude").mkdir()
                (Path(d) / ".claude" / "browser-profile").write_text(text)
                with self.assertRaises(SystemExit) as e:
                    switch.browser_profile(Path(d))
                self.assertIn("browser-profile", str(e.exception))

    def test_the_browser_command_asks_for_the_files_profile_and_keeps_the_active_one(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            (Path(d) / ".claude" / "browser-profile").write_text("example2\n")
            with mock.patch.object(switch.Path, "home", return_value=Path(d)), \
                    mock.patch.object(switch, "request") as request:
                switch.main(["--browser"])
            request.assert_called_once_with("example2", keep_active=True, chrome=True)

    def test_a_profile_named_browser_is_still_an_ordinary_switch_target(self):
        with mock.patch.object(switch, "request") as request:
            switch.main(["browser"])
        request.assert_called_once_with("browser")

    def test_request_hands_keep_active_to_the_request_file(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".claude" / "sessions").mkdir(parents=True)
            (home / ".claude-example2").mkdir()
            session = {"pid": 300, "sessionId": "s1", "cwd": "/work"}
            env = {"CLAUDE_SESSION_WRAPPED": "1"}
            with mock.patch.object(switch.Path, "home", return_value=home), \
                    mock.patch.dict(switch.os.environ, env, clear=True), \
                    mock.patch.object(switch, "find_session", return_value=session), \
                    mock.patch.object(switch, "ps", return_value="ttys001"), \
                    mock.patch.object(switch.os, "kill"), \
                    mock.patch.object(switch.subprocess, "Popen"):
                switch.request("example2", keep_active=True)
            req = json.loads((home / ".claude" / "switch-requests" / "ttys001").read_text())
            self.assertEqual((req["target"], req["keep_active"]), ("example2", True))

    def test_a_browser_restart_starts_claude_with_the_browser_switched_on(self):
        cmd, _ = switch.resume_exec(Path("/h"), "example", "s1", {"PATH": "/bin"}, chrome=True)
        self.assertEqual(cmd[-3:], ["--chrome", "--resume", "s1"])

    def _request_on_the_browser_profile(self, home, args):
        (home / ".claude-example2" / "sessions").mkdir(parents=True)
        session = {"pid": 300, "sessionId": "s1", "cwd": "/work"}
        env = {"CLAUDE_SESSION_WRAPPED": "1", "CLAUDE_CONFIG_DIR": str(home / ".claude-example2")}
        with mock.patch.object(switch.Path, "home", return_value=home), \
                mock.patch.dict(switch.os.environ, env, clear=True), \
                mock.patch.object(switch, "find_session", return_value=session), \
                mock.patch.object(switch, "ps", side_effect=lambda f, p: args if f == "args" else "ttys001"), \
                mock.patch.object(switch.os, "kill"), \
                mock.patch.object(switch.subprocess, "Popen"):
            switch.request("example2", keep_active=True, chrome=True)

    def test_on_the_browser_profile_without_the_browser_it_restarts_in_place(self):
        with tempfile.TemporaryDirectory() as d:
            self._request_on_the_browser_profile(Path(d), "claude --verbose --resume s0")
            req = json.loads((Path(d) / ".claude" / "switch-requests" / "ttys001").read_text())
            self.assertEqual((req["target"], req["in_place"]), ("example2", True))

    def test_on_the_browser_profile_with_the_browser_on_it_says_so_and_does_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                self._request_on_the_browser_profile(Path(d), "claude --verbose --chrome --resume s0")
            self.assertIn("already", str(e.exception))
            self.assertFalse((Path(d) / ".claude" / "switch-requests").exists())

    def test_a_plain_switch_to_the_profile_it_is_on_is_still_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude-example2").mkdir()
            with mock.patch.dict(switch.os.environ, {"CLAUDE_CONFIG_DIR": str(Path(d) / ".claude-example2")}, clear=True):
                with self.assertRaises(SystemExit):
                    switch.request("example2")

    def test_request_carries_keep_active(self):
        with tempfile.TemporaryDirectory() as d:
            f = switch.write_request(Path(d), "ttys001", "example", "s1", "/work", keep_active=True, chrome=True)
            req = json.loads(f.read_text())
            self.assertEqual((req["keep_active"], req["chrome"]), (True, True))

    def test_request_without_flags_has_them_off(self):
        with tempfile.TemporaryDirectory() as d:
            f = switch.write_request(Path(d), "ttys001", "example", "s1", "/work", keep_active=True)
            self.assertTrue(json.loads(f.read_text())["keep_active"])
            self.assertFalse(json.loads(f.read_text())["chrome"])

    def test_a_browser_switch_leaves_the_active_profile_alone(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            switch.set_active(Path(d), "default")
            switch.activate(Path(d), {"target": "example2", "keep_active": True})
            self.assertEqual((Path(d) / ".claude" / "active-profile").read_text(), "default\n")

    def test_a_plain_switch_still_makes_the_target_active(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".claude").mkdir()
            switch.activate(Path(d), {"target": "example2"})
            self.assertEqual((Path(d) / ".claude" / "active-profile").read_text(), "example2\n")


class Back(unittest.TestCase):
    """/back: /browser writes down the profile the window came from; /back restarts the window there, without the
    browser flag and without touching the active profile."""
    def _run(self, home, current, call):
        (home / f".claude-{current}" / "sessions").mkdir(parents=True, exist_ok=True)
        session = {"pid": 300, "sessionId": "s1", "cwd": "/work"}
        env = {"CLAUDE_SESSION_WRAPPED": "1", "CLAUDE_CONFIG_DIR": str(home / f".claude-{current}")}
        with mock.patch.object(switch.Path, "home", return_value=home), \
                mock.patch.dict(switch.os.environ, env, clear=True), \
                mock.patch.object(switch, "find_session", return_value=session), \
                mock.patch.object(switch, "ps", side_effect=lambda f, p: "claude" if f == "args" else "ttys001"), \
                mock.patch.object(switch.os, "kill"), \
                mock.patch.object(switch.subprocess, "Popen"):
            call()
        return json.loads((home / ".claude" / "switch-requests" / "ttys001").read_text())

    def test_browser_writes_down_where_the_window_came_from(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".claude-example2").mkdir()
            self._run(home, "example", lambda: switch.request("example2", keep_active=True, chrome=True))
            self.assertEqual((home / ".claude" / "browser-origin" / "s1").read_text(), "example\n")

    def test_a_browser_restart_in_place_keeps_the_origin_it_has(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".claude" / "browser-origin").mkdir(parents=True)
            (home / ".claude" / "browser-origin" / "s1").write_text("example\n")
            self._run(home, "example2", lambda: switch.request("example2", keep_active=True, chrome=True))
            self.assertEqual((home / ".claude" / "browser-origin" / "s1").read_text(), "example\n")

    def test_back_restarts_on_the_origin_without_the_browser_and_forgets_it(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".claude-example").mkdir()
            (home / ".claude" / "browser-origin").mkdir(parents=True)
            (home / ".claude" / "browser-origin" / "s1").write_text("example\n")
            req = self._run(home, "example2", switch.back)
            self.assertEqual((req["target"], req["keep_active"], req["chrome"]), ("example", True, False))
            # still on record until the restart has happened: a failed restart must leave the way back
            self.assertTrue((home / ".claude" / "browser-origin" / "s1").exists())

    def test_the_origin_is_forgotten_once_the_window_has_left_the_browser_profile(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".claude" / "browser-origin").mkdir(parents=True)
            (home / ".claude" / "browser-origin" / "s1").write_text("example\n")
            switch.forget_origin(home, {"sid": "s1", "chrome": True})
            self.assertTrue((home / ".claude" / "browser-origin" / "s1").exists())
            switch.forget_origin(home, {"sid": "s1", "chrome": False})
            self.assertFalse((home / ".claude" / "browser-origin" / "s1").exists())
            switch.forget_origin(home, {"sid": "s1"})  # nothing on record: no error

    def test_back_in_a_window_that_never_used_browser_is_an_error_that_names_switch(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                self._run(Path(d), "example2", switch.back)
            self.assertIn("/switch", str(e.exception))

    def test_the_back_command_calls_back(self):
        with mock.patch.object(switch, "back") as back:
            switch.main(["--back"])
        back.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

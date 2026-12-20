import importlib.util
import json
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("ai_usage", Path(__file__).with_name("ai-usage.py"))
au = importlib.util.module_from_spec(spec)
spec.loader.exec_module(au)


class WeeklyLine(unittest.TestCase):
    def test_percent_per_profile_with_a_warning_from_80(self):
        self.assertEqual(au.weekly_line([("vvs", 42.4, None), ("tcp", 88, None)]), "wk: vvs 42% · tcp 88% ⚠️")

    def test_unreadable_profile_is_a_question_mark(self):
        self.assertEqual(au.weekly_line([("almir", None, None)]), "wk: almir ?")

    def test_a_refused_account_shows_its_last_known_percent_with_the_mark(self):
        self.assertEqual(au.weekly_line([("vvs", 42, None), ("tcp", 88, "429, from 10:08")]),
                         "wk: vvs 42% · tcp 88% ⚠️ (429, from 10:08)")

    def test_no_profiles_is_empty(self):
        self.assertEqual(au.weekly_line([]), "")


class Jwt(unittest.TestCase):
    def test_decodes_the_payload_of_an_unpadded_token(self):
        import base64
        payload = base64.urlsafe_b64encode(json.dumps({"email": "a@b.c", "exp": 1}).encode()).decode().rstrip("=")
        self.assertEqual(au.jwt(f"h.{payload}.sig"), {"email": "a@b.c", "exp": 1})


def row(profile, session, org="o1", account=None, stale=None, full=False):
    return {"profile": profile, "org": org, "account": account or f"acc-{profile}", "session": session,
            "stale": stale, "full": full}


class SwitchHint(unittest.TestCase):
    """Almir 2026-12-10: the current profile's 5-hour %, and from 90% one press to the freshest profile."""

    def test_freshest_profile_of_any_company(self):
        rows = [row("eventus2", 92), row("eventus", 7), row("tcp", 2, org="o2")]
        self.assertEqual(au.switch_hint(rows, "eventus2"),
                         {"profile": "eventus2", "session": 92, "stale": None, "switch_to": "tcp", "switch_session": 2})

    def test_a_profile_on_the_same_account_is_no_way_out(self):
        # default and eventus2 are both akazazic@: they share one 5-hour limit.
        rows = [row("eventus2", 95, account="a"), row("default", 95, account="a"), row("eventus", 40)]
        self.assertEqual(au.switch_hint(rows, "eventus2")["switch_to"], "eventus")

    def test_a_profile_with_a_used_up_limit_is_no_way_out(self):
        # Almir 2026-12-13: the button offered eventus2 (5-hour 0%) while its weekly limit was at 100%.
        rows = [row("vvs", 95), row("eventus2", 0, full=True), row("eventus", 40)]
        self.assertEqual(au.switch_hint(rows, "vvs")["switch_to"], "eventus")

    def test_limits_used_up_are_found_in_any_window_of_the_account(self):
        usage = {"limits": [{"kind": "session", "percent": 0}, {"kind": "weekly_all", "percent": 63},
                            {"kind": "weekly_model", "percent": 100}]}
        self.assertTrue(au.any_limit_full(usage))

    def test_limits_below_100_are_not_used_up(self):
        self.assertFalse(au.any_limit_full({"limits": [{"kind": "session", "percent": 99.4}]}))

    def test_unreadable_profiles_are_skipped(self):
        rows = [row("eventus2", 95), row("eventus", None)]
        self.assertIsNone(au.switch_hint(rows, "eventus2")["switch_to"])

    def test_no_switch_when_nothing_is_fresher(self):
        rows = [row("eventus", 20), row("eventus2", 60)]
        self.assertIsNone(au.switch_hint(rows, "eventus")["switch_to"])

    def test_a_refused_current_profile_keeps_its_last_known_percent_with_the_mark(self):
        hint = au.switch_hint([row("vvs", 66, stale="429, from 10:08"), row("tcp", 2)], "vvs")
        self.assertEqual((hint["session"], hint["stale"], hint["switch_to"]), (66, "429, from 10:08", "tcp"))

    def test_current_profile_unknown_gives_no_percent(self):
        self.assertEqual(au.switch_hint([row("eventus", 20)], "vvs"),
                         {"profile": "vvs", "session": None, "stale": None, "switch_to": None, "switch_session": None})


class AskOnce(unittest.TestCase):
    """Almir 2026-12-13: one file, the server is asked at most once per 10 minutes per account, and the last
    response is stored in it, a 429 too."""

    def setUp(self):
        import tempfile
        self.file = Path(tempfile.mkdtemp()) / "usage.json"
        self.calls = 0

    def ok(self):
        self.calls += 1
        return 200, {"n": self.calls}

    def too_many(self):
        self.calls += 1
        return 429, "rate limited"

    def test_a_second_ask_within_ten_minutes_is_answered_from_the_file(self):
        au.ask_once("claude:a", self.ok, lambda: 1000, self.file)
        body = au.ask_once("claude:a", self.ok, lambda: 1599, self.file)
        self.assertEqual((self.calls, body), (1, ({"n": 1}, None)))

    def test_after_ten_minutes_the_server_is_asked_again(self):
        au.ask_once("claude:a", self.ok, lambda: 1000, self.file)
        body = au.ask_once("claude:a", self.ok, lambda: 1600, self.file)
        self.assertEqual((self.calls, body), (2, ({"n": 2}, None)))

    def test_each_account_has_its_own_ten_minutes(self):
        au.ask_once("claude:a", self.ok, lambda: 1000, self.file)
        body = au.ask_once("claude:b", self.ok, lambda: 1001, self.file)
        self.assertEqual((self.calls, body), (2, ({"n": 2}, None)))

    def test_a_refused_account_keeps_its_last_known_numbers_with_a_mark(self):
        au.ask_once("claude:a", self.ok, lambda: 1000, self.file)
        body, stale = au.ask_once("claude:a", self.too_many, lambda: 1600, self.file)
        self.assertEqual(body, {"n": 1})
        self.assertRegex(stale, r"^429, from \d\d:\d\d$")

    def test_a_refusal_is_stored_next_to_the_last_known_numbers(self):
        au.ask_once("claude:a", self.ok, lambda: 1000, self.file)
        au.ask_once("claude:a", self.too_many, lambda: 1600, self.file)
        self.assertEqual(json.loads(self.file.read_text())["claude:a"],
                         {"at": 1600, "status": 429, "error": "rate limited", "good_at": 1000, "body": {"n": 1}})

    def test_no_answer_after_a_good_one_is_marked_as_no_answer(self):
        def unreachable():
            raise TimeoutError("timed out")
        au.ask_once("claude:a", self.ok, lambda: 1000, self.file)
        body, stale = au.ask_once("claude:a", unreachable, lambda: 1600, self.file)
        self.assertEqual(body, {"n": 1})
        self.assertRegex(stale, r"^no answer, from \d\d:\d\d$")

    def test_an_account_that_never_answered_reports_the_429(self):
        with self.assertRaisesRegex(au.ProfileError, "HTTP 429.*rate limited"):
            au.ask_once("claude:a", self.too_many, lambda: 1000, self.file)

    def test_a_429_is_stored_and_the_server_is_left_alone_for_ten_minutes(self):
        with self.assertRaises(au.ProfileError):
            au.ask_once("claude:a", self.too_many, lambda: 1000, self.file)
        with self.assertRaisesRegex(au.ProfileError, "HTTP 429"):
            au.ask_once("claude:a", self.ok, lambda: 1300, self.file)
        self.assertEqual(self.calls, 1)
        self.assertEqual(json.loads(self.file.read_text())["claude:a"],
                         {"at": 1000, "status": 429, "error": "rate limited"})

    def test_no_answer_at_all_counts_as_an_ask_too(self):
        def unreachable():
            self.calls += 1
            raise TimeoutError("timed out")
        with self.assertRaisesRegex(au.ProfileError, "no answer.*timed out"):
            au.ask_once("claude:a", unreachable, lambda: 1000, self.file)
        with self.assertRaisesRegex(au.ProfileError, "no answer"):
            au.ask_once("claude:a", self.ok, lambda: 1300, self.file)
        self.assertEqual(self.calls, 1)

    def test_the_ten_minutes_count_from_the_ask_not_from_the_wait_before_it(self):
        # A caller that waited for its turn must read the clock after the wait: the clock here is read once.
        clock = iter([1000, 1590])
        au.ask_once("claude:a", self.ok, lambda: next(clock), self.file)
        au.ask_once("claude:a", self.ok, lambda: next(clock), self.file)
        self.assertEqual(self.calls, 1)

    def test_after_a_429_the_next_ask_ten_minutes_later_can_succeed(self):
        with self.assertRaises(au.ProfileError):
            au.ask_once("claude:a", self.too_many, lambda: 1000, self.file)
        self.assertEqual(au.ask_once("claude:a", self.ok, lambda: 1600, self.file), ({"n": 2}, None))


if __name__ == "__main__":
    unittest.main()

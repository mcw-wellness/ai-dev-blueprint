import importlib.util
import json
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("ai_usage", Path(__file__).with_name("ai-usage.py"))
au = importlib.util.module_from_spec(spec)
spec.loader.exec_module(au)


class WeeklyLine(unittest.TestCase):
    def test_percent_per_profile_with_a_warning_from_80(self):
        self.assertEqual(au.weekly_line([("vox", 42.4, None), ("tux", 88, None)]), "wk: vox 42% · tux 88% ⚠️")

    def test_unreadable_profile_is_a_question_mark(self):
        self.assertEqual(au.weekly_line([("almir", None, None)]), "wk: almir ?")

    def test_a_refused_account_shows_its_last_known_percent_with_the_mark(self):
        self.assertEqual(au.weekly_line([("vox", 42, None), ("tux", 88, "429, from 10:08")]),
                         "wk: vox 42% · tux 88% ⚠️ (429, from 10:08)")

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
        rows = [row("example2", 92), row("example", 7), row("tux", 2, org="o2")]
        self.assertEqual(au.switch_hint(rows, "example2"),
                         {"profile": "example2", "session": 92, "stale": None, "switch_to": "tux", "switch_session": 2})

    def test_a_profile_on_the_same_account_is_no_way_out(self):
        # default and example2 are both akazazic@: they share one 5-hour limit.
        rows = [row("example2", 95, account="a"), row("default", 95, account="a"), row("example", 40)]
        self.assertEqual(au.switch_hint(rows, "example2")["switch_to"], "example")

    def test_a_profile_with_a_used_up_limit_is_no_way_out(self):
        # Almir 2026-12-13: the button offered example2 (5-hour 0%) while its weekly limit was at 100%.
        rows = [row("vox", 95), row("example2", 0, full=True), row("example", 40)]
        self.assertEqual(au.switch_hint(rows, "vox")["switch_to"], "example")

    def test_limits_used_up_are_found_in_any_window_of_the_account(self):
        usage = {"limits": [{"kind": "session", "percent": 0}, {"kind": "weekly_all", "percent": 63},
                            {"kind": "weekly_model", "percent": 100}]}
        self.assertTrue(au.any_limit_full(usage))

    def test_limits_below_100_are_not_used_up(self):
        self.assertFalse(au.any_limit_full({"limits": [{"kind": "session", "percent": 99.4}]}))

    def test_unreadable_profiles_are_skipped(self):
        rows = [row("example2", 95), row("example", None)]
        self.assertIsNone(au.switch_hint(rows, "example2")["switch_to"])

    def test_no_switch_when_nothing_is_fresher(self):
        rows = [row("example", 20), row("example2", 60)]
        self.assertIsNone(au.switch_hint(rows, "example")["switch_to"])

    def test_a_refused_current_profile_keeps_its_last_known_percent_with_the_mark(self):
        hint = au.switch_hint([row("vox", 66, stale="429, from 10:08"), row("tux", 2)], "vox")
        self.assertEqual((hint["session"], hint["stale"], hint["switch_to"]), (66, "429, from 10:08", "tux"))

    def test_current_profile_unknown_gives_no_percent(self):
        self.assertEqual(au.switch_hint([row("example", 20)], "vox"),
                         {"profile": "vox", "session": None, "stale": None, "switch_to": None, "switch_session": None})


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


def swap_account(**over):
    return {"number": 2, "email": "shop@example.com", "organizationName": "Shop", "organizationUuid": "org-shop",
            "alias": "shop",
            "usageStatus": "ok", "loginExpiresAt": "2030-01-23T04:36:28Z",
            "plan": {"label": "Ultra", "tier": "default_claude_max_20x"},
            "usage": {"sevenDay": {"pct": 71.0, "resetsAt": "2030-01-02T21:00:00+00:00"},
                      "scoped": [{"pct": 100.0, "resetsAt": "2030-01-02T21:00:00+00:00", "name": "Fable"}]}} | over


class SwapReport(unittest.TestCase):
    """Almir 2026-12-25: the accounts claude-swap rotates are read from claude-swap, which keeps their tokens
    fresh; their old profile folders showed 'access token expired' the morning after he had logged in."""

    def test_first_line_has_the_address_the_organization_and_the_plan_with_its_size(self):
        self.assertEqual(au.swap_report(swap_account())[0], "shop@example.com  Shop · Ultra · default_claude_max_20x")

    def test_each_limit_claude_swap_knows_is_a_line(self):
        lines = au.swap_report(swap_account())
        self.assertRegex(lines[1], r"^login expires   ")
        self.assertRegex(lines[2], r"^weekly \(all\)    .* 71% used  resets ")
        self.assertRegex(lines[3], r"^weekly Fable    .*100% used  resets ")
        self.assertEqual(len(lines), 4)

    def test_the_five_hour_limit_is_shown_when_there_is_one(self):
        usage = {"fiveHour": {"pct": 7.0, "resetsAt": "2030-01-02T21:00:00+00:00"}}
        self.assertRegex(au.swap_report(swap_account(usage=usage))[2], r"^session \(5h\)    .*  7% used  resets ")

    def test_the_active_account_and_one_held_out_of_the_rotation_are_marked(self):
        self.assertIn("· active", au.swap_report(swap_account(active=True))[0])
        self.assertIn("· held out of the rotation", au.swap_report(swap_account(disabled=True))[0])

    def test_numbers_claude_swap_could_not_refresh_are_its_last_good_ones_with_a_mark(self):
        a = swap_account(usageStatus="rate_limited", usage=None,
                         lastGoodUsage={"sevenDay": {"pct": 40.0, "resetsAt": "2030-01-02T21:00:00+00:00"}})
        lines = au.swap_report(a)
        self.assertEqual(lines[2], "last known numbers (claude-swap: usage rate_limited)")
        self.assertRegex(lines[3], r"^weekly \(all\)    .* 40% used")

    def test_an_account_without_any_numbers_says_so(self):
        lines = au.swap_report(swap_account(usageStatus="unavailable", usage=None))
        self.assertEqual(lines[2:], ["no numbers (claude-swap: usage unavailable)"])

    def test_a_window_without_a_percent_is_shown_without_one(self):
        lines = au.swap_report(swap_account(usage={"sevenDay": {"pct": None}}))
        self.assertEqual(lines[2], "weekly (all)    no number")

    def test_an_account_the_server_refuses_is_marked(self):
        usage = {"sevenDay": {"pct": 10.0}, "rejected": {"retryAfterS": 60, "resetsAt": "2030-01-02T21:00:00+00:00"}}
        self.assertRegex(au.swap_report(swap_account(usage=usage))[-1], r"^REFUSED by the server until ")

    def test_extra_usage_is_a_line(self):
        usage = {"spend": {"used": 158.77, "limit": 200.0, "pct": 79.4, "currency": "USD"}}
        self.assertEqual(au.swap_report(swap_account(usage=usage))[-1], "extra usage     158.77 / 200.00 USD")


class OutsideSwap(unittest.TestCase):
    def test_a_profile_folder_on_a_claude_swap_account_is_not_read_itself(self):
        folders = [("default", "shop@example.com", "org-shop"), ("tux", "tux@example.com", "org-tux"),
                   ("threads", None, None)]
        self.assertEqual(au.outside_swap(folders, [swap_account()]), ["tux", "threads"])

    def test_the_same_address_in_another_organization_is_another_account(self):
        self.assertEqual(au.outside_swap([("work", "shop@example.com", "org-other")], [swap_account()]), ["work"])

    def test_without_claude_swap_every_folder_is_read(self):
        self.assertEqual(au.outside_swap([("default", "shop@example.com", "org-shop")], []), ["default"])


if __name__ == "__main__":
    unittest.main()

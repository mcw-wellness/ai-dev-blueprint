import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("ai_usage", Path(__file__).with_name("ai-usage.py"))
au = importlib.util.module_from_spec(spec)
spec.loader.exec_module(au)


class WeeklyLine(unittest.TestCase):
    def test_percent_per_profile_with_a_warning_from_80(self):
        self.assertEqual(au.weekly_line([("vvs", 42.4), ("tcp", 88)]), "wk: vvs 42% · tcp 88% ⚠️")

    def test_unreadable_profile_is_a_question_mark(self):
        self.assertEqual(au.weekly_line([("almir", None)]), "wk: almir ?")

    def test_no_profiles_is_empty(self):
        self.assertEqual(au.weekly_line([]), "")


def row(profile, session, org="o1", account=None):
    return {"profile": profile, "org": org, "account": account or f"acc-{profile}", "session": session}


class SwitchHint(unittest.TestCase):
    """Almir 2026-12-10: the current profile's 5-hour %, and from 90% one press to the freshest profile."""

    def test_freshest_profile_of_any_company(self):
        rows = [row("eventus2", 92), row("eventus", 7), row("tcp", 2, org="o2")]
        self.assertEqual(au.switch_hint(rows, "eventus2"),
                         {"profile": "eventus2", "session": 92, "switch_to": "tcp", "switch_session": 2})

    def test_a_profile_on_the_same_account_is_no_way_out(self):
        # default and eventus2 are both akazazic@: they share one 5-hour limit.
        rows = [row("eventus2", 95, account="a"), row("default", 95, account="a"), row("eventus", 40)]
        self.assertEqual(au.switch_hint(rows, "eventus2")["switch_to"], "eventus")

    def test_unreadable_profiles_are_skipped(self):
        rows = [row("eventus2", 95), row("eventus", None)]
        self.assertIsNone(au.switch_hint(rows, "eventus2")["switch_to"])

    def test_no_switch_when_nothing_is_fresher(self):
        rows = [row("eventus", 20), row("eventus2", 60)]
        self.assertIsNone(au.switch_hint(rows, "eventus")["switch_to"])

    def test_current_profile_unknown_gives_no_percent(self):
        self.assertEqual(au.switch_hint([row("eventus", 20)], "vvs"),
                         {"profile": "vvs", "session": None, "switch_to": None, "switch_session": None})


class CachedRows(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.cache = Path(tempfile.mkdtemp()) / "rows.json"
        self.calls = 0

    def fetch(self):
        self.calls += 1
        return [row("eventus", self.calls)]

    def test_windows_share_one_fetch_for_two_minutes(self):
        au.cached_rows(1000, self.fetch, self.cache)
        rows = au.cached_rows(1100, self.fetch, self.cache)
        self.assertEqual((self.calls, rows[0]["session"]), (1, 1))

    def test_older_than_two_minutes_fetches_again(self):
        au.cached_rows(1000, self.fetch, self.cache)
        rows = au.cached_rows(1121, self.fetch, self.cache)
        self.assertEqual((self.calls, rows[0]["session"]), (2, 2))


if __name__ == "__main__":
    unittest.main()

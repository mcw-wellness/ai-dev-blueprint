import datetime, json, tempfile, unittest
import re
from box_status import AGENTS, at_work, average, cost, pane_name, sa_files, tokens

class Tokens(unittest.TestCase):
    def test_an_answer_written_as_several_lines_counts_once(self):
        line = lambda id, out: json.dumps({"type": "assistant", "message": {"id": id, "usage": {"output_tokens": out, "cache_read_input_tokens": 10}}})
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as f:
            f.write("\n".join([line("a", 1), line("a", 5), line("b", 7), '{"usage" cut'])); f.flush()
            total, usd, unpriced = tokens([f.name])
            self.assertEqual((total["output_tokens"], total["cache_read_input_tokens"]), (12, 20))
            self.assertEqual((usd, unpriced), (0, {None}))  # an answer without a known model is named, not counted as free


class Cost(unittest.TestCase):
    def test_each_kind_of_token_has_its_price(self):
        usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000, "cache_read_input_tokens": 1_000_000, "cache_creation_input_tokens": 2_000_000,
                 "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000}, "server_tool_use": {"web_search_requests": 100}}
        self.assertAlmostEqual(cost("claude-opus-5-6", usage), 4 + 5 + 8 + 0.20 + 20 + 1)
    def test_haiku_costs_more_with_a_long_prompt(self):
        self.assertAlmostEqual(cost("claude-haiku-5-5", {"input_tokens": 100_000}), 0.01)
        self.assertAlmostEqual(cost("claude-haiku-5-5", {"input_tokens": 200_000}), 0.10)
    def test_unknown_model_or_fast_mode_has_no_price(self):
        self.assertIsNone(cost("claude-new", {"output_tokens": 1}))
        self.assertIsNone(cost("claude-opus-5-6", {"output_tokens": 1, "speed": "fast"}))

NOW = datetime.datetime(2026, 1, 1, 0, 2, tzinfo=datetime.timezone.utc)
ROWS = [(NOW - datetime.timedelta(minutes=m), v) for m, v in ((1, 10), (2, 20), (3, 30), (4, 40), (5, 50), (9, 900))]


class Average(unittest.TestCase):
    def test_only_the_window_counts_also_over_midnight(self):
        self.assertEqual(average(ROWS, 5, NOW), 30)
    def test_too_few_samples_is_no_number(self):
        self.assertIsNone(average(ROWS, 15, NOW))

class Chats(unittest.TestCase):
    PANE = "/home/a/.local/bin/claude --dangerously-skip-permissions --append-system-prompt-file /home/a/.pm/prompts/CHECK.md --settings {} --session-id x"
    def test_a_chat_in_a_herdr_pane_is_found_like_a_headless_one(self):
        self.assertTrue(re.search(AGENTS, self.PANE))  # 2026-12-26: "Agents: 0" while two pane chats worked
        self.assertTrue(re.search(AGENTS, "claude -p --append-system-prompt-file /x/pm/TASK.md do it"))
        self.assertFalse(re.search(AGENTS, "claude --append-system-prompt-file /x/pm/PM-box.md --name PM"))
    def test_the_pane_name_comes_from_the_group_or_the_folder(self):
        self.assertEqual(pane_name("pm-VAULT-105-check-1798251095", "/w/VAULT-105", " checker"), "vault-105-check")
        self.assertEqual(pane_name("pm-PMS-45-1798251095", "/w/PMS-45", ""), "pms-45")
        self.assertEqual(pane_name(None, "/w/VID-61", " checker"), "vid-61-check")
    def test_a_pane_chat_whose_turn_ended_is_not_at_work(self):
        self.assertTrue(at_work(self.PANE, "working"))
        self.assertTrue(at_work(self.PANE, "unknown"))
        self.assertFalse(at_work(self.PANE, "done"))
        self.assertFalse(at_work(self.PANE, "idle"))
        self.assertTrue(at_work(self.PANE, None))  # herdr does not know it: shown, not hidden
        self.assertTrue(at_work("claude -p --append-system-prompt-file /x/pm/TASK.md do it", None))  # headless: runs while it lives


class Days(unittest.TestCase):
    def test_the_recorders_files_go_by_the_local_date(self):
        self.assertEqual(sa_files(datetime.datetime(2026, 12, 26, 0, 30)), ["/var/log/sa/sa25", "/var/log/sa/sa26"])


if __name__ == "__main__":
    unittest.main()

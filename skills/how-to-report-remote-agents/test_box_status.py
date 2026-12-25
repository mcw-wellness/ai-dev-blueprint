import datetime, json, tempfile, unittest
from box_status import average, cost, tokens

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

if __name__ == "__main__":
    unittest.main()

"""Tests for privacy_check: run with `python3 -m unittest test_privacy_check.py` from this folder."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import privacy_check as pc

DENY = pc.parse_deny("""
# companies
Acme Corp
acme-shop
re:owner/(?!public-repo)
4312345678
""")
ALLOW = pc.parse_allow("x@y.com\n# fake numbers used in tests\n436601234567@s.whatsapp.net\n")


def hits(text, deny=DENY, allow=ALLOW):
    return [(h.line, h.kind, h.match) for h in pc.scan_text(text, deny, allow)]


class DenyTerms(unittest.TestCase):
    def test_a_term_matches_as_a_whole_word_in_any_case(self):
        self.assertEqual(hits("we sold it to ACME corp today"), [(1, "name", "ACME corp")])

    def test_a_term_inside_a_longer_word_is_not_a_hit(self):
        self.assertEqual(hits("the acme-shopping list, macme corp"), [])

    def test_a_hyphen_or_slash_next_to_a_term_still_counts_as_a_word_edge(self):
        self.assertEqual(hits("claude-acme-shop/x"), [(1, "name", "acme-shop")])

    def test_a_regex_line_is_used_as_written(self):
        self.assertEqual(hits("see owner/secret and owner/public-repo"), [(1, "name", "owner/")])

    def test_a_number_in_the_list_is_found_in_digits_only_form(self):
        self.assertEqual(hits("wa link 4312345678"), [(1, "name", "4312345678")])

    def test_the_line_number_is_reported(self):
        self.assertEqual(hits("ok\nok\nAcme Corp"), [(3, "name", "Acme Corp")])


class BuiltIn(unittest.TestCase):
    def test_an_email_address_is_a_hit(self):
        self.assertEqual(hits("write to someone@firm.at please"), [(1, "e-mail", "someone@firm.at")])

    def test_allowed_and_placeholder_addresses_pass(self):
        self.assertEqual(hits("x@y.com git@github.com noreply@anthropic.com a@example.com <name>@example.org"), [])

    def test_a_phone_number_in_international_form_is_a_hit(self):
        self.assertEqual(hits("call +43 660 1234567 now"), [(1, "phone", "+43 660 1234567")])
        self.assertEqual(hits("call +436601234567."), [(1, "phone", "+436601234567")])

    def test_a_whatsapp_id_is_a_hit_unless_allowed(self):
        self.assertEqual(hits("to 4366099999@s.whatsapp.net"), [(1, "phone", "4366099999@s.whatsapp.net")])
        self.assertEqual(hits("to 436601234567@s.whatsapp.net"), [])

    def test_a_whatsapp_id_glued_to_a_letter_is_one_hit_not_also_an_address(self):
        self.assertEqual(hits("text\\n4366099999@s.whatsapp.net"), [(1, "phone", "4366099999@s.whatsapp.net")])
        self.assertEqual(hits("text\\n436601234567@s.whatsapp.net"), [])

    def test_versions_times_and_plus_signs_in_code_are_not_phone_numbers(self):
        self.assertEqual(hits("a +1 change, 2026-12-24 10:04, +5 messages, x+12345 (1762900000)"), [])


class Lists(unittest.TestCase):
    def test_comments_and_blank_lines_are_skipped(self):
        self.assertEqual(len(pc.parse_deny("# c\n\nOne\n  \nre:tw+o\n")), 2)

    def test_a_missing_deny_file_stops_the_check(self):
        with self.assertRaises(SystemExit) as stop:
            pc.load_deny(Path("/nonexistent/deny.txt"))
        self.assertIn("deny list not found", str(stop.exception))


class Git(unittest.TestCase):
    """--staged looks only at added lines of the index; --all at every tracked text file."""

    def repo(self):
        d = Path(tempfile.mkdtemp())
        run = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True, text=True)
        run("init", "-q")
        run("config", "user.email", "t@example.com")
        run("config", "user.name", "t")
        return d, run

    def test_staged_reports_only_added_lines(self):
        d, run = self.repo()
        (d / "a.md").write_text("Acme Corp was here\n")
        run("add", "a.md"); run("commit", "-qm", "old")
        (d / "a.md").write_text("Acme Corp was here\nnew clean line\n")
        (d / "b.md").write_text("mail someone@firm.at\n")
        run("add", ".")
        found = pc.scan_staged(d, DENY, ALLOW)
        self.assertEqual([(h.path, h.line, h.kind) for h in found], [("b.md", 1, "e-mail")])

    def test_all_reports_every_tracked_file_and_skips_binary_ones(self):
        d, run = self.repo()
        (d / "a.md").write_text("fine\nAcme Corp\n")
        (d / "pic.bin").write_bytes(b"\x00\x01Acme Corp\x00")
        run("add", ".")
        found = pc.scan_all(d, DENY, ALLOW)
        self.assertEqual([(h.path, h.line) for h in found], [("a.md", 2)])


if __name__ == "__main__":
    unittest.main()

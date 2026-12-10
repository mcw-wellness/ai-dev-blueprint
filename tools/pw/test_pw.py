import importlib.machinery
import importlib.util
import unittest
from pathlib import Path

_path = str(Path(__file__).parent / "pw")
_loader = importlib.machinery.SourceFileLoader("pw", _path)
_spec = importlib.util.spec_from_loader("pw", _loader)
pw = importlib.util.module_from_spec(_spec)
_loader.exec_module(pw)


class PasswordFromStdin(unittest.TestCase):
    def test_strips_one_trailing_newline(self):
        self.assertEqual(pw.password_from_text("abc\n"), "abc")

    def test_no_newline_is_fine(self):
        self.assertEqual(pw.password_from_text("5#mm%$+"), "5#mm%$+")

    def test_windows_newline(self):
        self.assertEqual(pw.password_from_text("abc\r\n"), "abc")

    def test_keeps_inner_and_leading_spaces(self):
        self.assertEqual(pw.password_from_text(" a b \n"), " a b ")

    def test_empty_is_loud(self):
        with self.assertRaises(SystemExit):
            pw.password_from_text("\n")


class FindItem(unittest.TestCase):
    ITEMS = [{"id": "1", "name": "hello@spaetitogo.at"}, {"id": "2", "name": "hello@spaetitogo.at-old"}]

    def test_exact_name_only(self):
        self.assertEqual(pw.find_item(self.ITEMS, "hello@spaetitogo.at")["id"], "1")

    def test_missing_is_none(self):
        self.assertIsNone(pw.find_item(self.ITEMS, "nope"))

    def test_duplicate_is_loud(self):
        with self.assertRaises(SystemExit):
            pw.find_item(self.ITEMS + [{"id": "3", "name": "hello@spaetitogo.at"}], "hello@spaetitogo.at")


class NewItem(unittest.TestCase):
    def test_login_item_with_note(self):
        item = pw.new_item("a@b.c", "secret", "what it is")
        self.assertEqual(item["type"], 1)
        self.assertEqual(item["name"], "a@b.c")
        self.assertEqual(item["notes"], "what it is")
        self.assertEqual(item["login"]["username"], "a@b.c")
        self.assertEqual(item["login"]["password"], "secret")

    def test_update_keeps_note_when_none_given(self):
        item = {"name": "a", "notes": "old", "login": {"password": "x"}}
        pw.update_item(item, "y", "")
        self.assertEqual((item["notes"], item["login"]["password"]), ("old", "y"))


if __name__ == "__main__":
    unittest.main()

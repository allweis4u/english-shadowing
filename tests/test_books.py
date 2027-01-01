"""小說書單從 library/books.json 讀；沒有或寫壞時網站照樣能開。"""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
with patch("os.makedirs"):
    from app import server


class Books(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "books.json"
            if text is not None: path.write_text(text, encoding="utf-8")
            return server.load_books(str(path))

    def test_title_and_voice(self):
        books = self.read(json.dumps({"mybook": {"title": "My Book", "voice": "am_michael"}, "other": {"title": "另一本"}}))
        self.assertEqual(books, {"mybook": ("My Book", "am_michael"), "other": ("另一本", "af_heart")})

    def test_missing_or_broken_file(self):
        for text in (None, "{", "[]", '{"mybook": {}}', '{"mybook": "My Book"}'):
            self.assertEqual(self.read(text), {})


if __name__ == "__main__":
    unittest.main()

"""自己搜尋加進來的節目：存的是 Apple 的節目編號，所以後面的流程跟精選清單完全一樣。"""
import json
import sqlite3
import unittest
from unittest.mock import patch

with patch("os.makedirs"):
    from app import server


RESULTS = {"results": [
    {"collectionId": 1222114325, "collectionName": "Up First", "artistName": "NPR",
     "primaryGenreName": "Daily News", "feedUrl": "https://feeds.npr.org/up-first",
     "artworkUrl600": "https://art/600x600bb.jpg"},
    {"collectionId": 999, "collectionName": "沒有 RSS 的", "artistName": "誰",
     "primaryGenreName": "News"},                       # 沒有 feedUrl，不該出現在結果裡
]}


class MyShowsTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.row_factory = sqlite3.Row
        self.con.execute("CREATE TABLE my_shows (id INTEGER PRIMARY KEY, added TEXT)")

        class Keep:
            """with db() as con 要能重複進出，所以不要在離開時關掉連線。"""
            def __init__(inner, con):
                inner.con = con

            def __enter__(inner):
                return inner.con

            def __exit__(inner, *_):
                inner.con.commit()
                return False

        patcher = patch.object(server, "db", lambda: Keep(self.con))
        patcher.start()
        self.addCleanup(patcher.stop)
        server._cache.clear()

    def test_search_keeps_only_shows_with_a_feed(self):
        with patch.object(server, "http_get", return_value=json.dumps(RESULTS).encode()) as get:
            found = server.search_shows("up first")
        self.assertEqual([s["id"] for s in found], [1222114325])
        self.assertEqual(found[0]["feed"], "https://feeds.npr.org/up-first")
        self.assertEqual(found[0]["art"], "https://art/300x300bb.jpg")   # 封面換成小張的
        self.assertFalse(found[0]["mine"])
        self.assertIn("term=up+first", get.call_args[0][0])
        self.assertIn("media=podcast", get.call_args[0][0])

    def test_search_marks_what_is_already_added(self):
        server.keep_show(1222114325, True)
        with patch.object(server, "http_get", return_value=json.dumps(RESULTS).encode()):
            self.assertTrue(server.search_shows("up first")[0]["mine"])

    def test_adding_and_removing(self):
        self.assertEqual(server.keep_show(290783428, True), [290783428])
        self.assertEqual(server.keep_show(290783428, True), [290783428])      # 加兩次還是一筆
        self.assertEqual(server.my_show_ids(), [290783428])
        self.assertEqual(server.keep_show(290783428, False), [])
        self.assertEqual(server.keep_show(123, False), [])                    # 移除沒加過的不會壞

    def test_it_is_a_source_like_any_other(self):
        server.keep_show(290783428, True)
        self.assertIn({"id": server.MINE, "name": "自己加的"}, server.sources())
        self.assertEqual(server._source_ids(server.MINE), [290783428])

    def test_the_list_is_not_served_from_a_stale_cache(self):
        """加完要馬上看得到，不能等目錄快取的 6 小時過期。"""
        with patch.object(server, "cached_lookup", side_effect=lambda ids, refresh=False: list(ids)):
            self.assertEqual(server.cached_shows(server.MINE), [])
            server.keep_show(290783428, True)
            self.assertEqual(server.cached_shows(server.MINE), [290783428])
            server.keep_show(290783428, False)
            self.assertEqual(server.cached_shows(server.MINE), [])


if __name__ == "__main__":
    unittest.main()

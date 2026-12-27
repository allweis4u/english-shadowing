"""首頁找節目和逐字稿搜尋是兩個網址，不能互相蓋掉。"""
import json, os, sys, threading, unittest, urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import server


class SearchRoutes(unittest.TestCase):
    def setUp(self):
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.http.server_port}{path}") as r:
            return r.read().decode()

    def test_each_search_has_its_own_address(self):
        with mock.patch.object(server, "search_shows", return_value=["節目"]), \
             mock.patch.object(server, "search_request", return_value={"hits": ["段落"]}):
            self.assertEqual(json.loads(self.get("/api/search?q=news")), {"shows": ["節目"]})
            self.assertEqual(json.loads(self.get("/api/transcripts/search?q=news")), {"hits": ["段落"]})

    def test_page_asks_the_transcript_address(self):
        self.assertIn("/api/transcripts/search?", self.get("/search"))


if __name__ == "__main__":
    unittest.main()

import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

with patch("os.makedirs"):
    from app import brief, codex_bridge, server

EID = "a" * 12
ANSWER = {"paragraphs": ["A talk about rain.", "Then sun."], "sections": [{"start": "0:01:00", "title": "Rain", "text": "It rains."},
                                                       {"start": "0:09:09", "title": "Sun", "text": "It dries."}]}
# 第二段的時間不在逐字稿裡，不能給連結
RESULT = {"paragraphs": ["A talk about rain.", "Then sun."], "sections": [{"start": 60.4, "title": "Rain", "text": "It rains."},
                                                       {"start": None, "title": "Sun", "text": "It dries."}]}


class BriefTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

        @contextmanager
        def db():
            con = sqlite3.connect(self.root / "app.db")
            con.row_factory = sqlite3.Row
            try:
                with con: yield con
            finally: con.close()
        with db() as con: brief.init(con)
        self.run = Mock(return_value=[ANSWER])
        self.briefs = brief.Briefs(db, lambda eid: str(self.root / (eid + ".json")), self.run)
        self.briefs._pool = Mock()
        mocks = patch.multiple(server, LIB=str(self.root), briefs=self.briefs, _transcription_sources={})
        mocks.start()
        self.addCleanup(mocks.stop)

    def transcript(self, text="It rains a lot in this town. " * 10):
        (self.root / (EID + ".json")).write_text(json.dumps({"title": "Rain", "duration": 120,
                                                            "segments": [{"start": 0, "text": text}, {"start": 60.4, "text": text}]}), encoding="utf-8")

    def work(self):
        write, eid = self.briefs._pool.submit.call_args.args
        write(eid)

    def call(self, method, origin=None):
        handler = object.__new__(server.Handler)
        handler.path, handler._send = "/api/brief/" + EID, Mock()
        handler.headers = {"Host": "localhost", **({"Origin": origin} if origin else {})}
        getattr(handler, method)()
        return handler._send.call_args.args

    def test_written_once_and_kept(self):
        self.transcript()
        self.assertEqual(self.call("do_GET"), (200, {"state": "idle"}))   # 只是打開不會用到 AI
        self.assertEqual(self.call("do_POST")[1], {"state": "running"})
        self.call("do_POST")
        self.assertEqual(self.briefs._pool.submit.call_count, 1)
        self.work()
        self.assertEqual(self.call("do_GET")[1], {"state": "done", **RESULT})
        self.assertEqual(self.call("do_POST")[1]["state"], "done")
        self.run.assert_called_once()

    def test_a_first_version_brief_is_written_again(self):
        self.transcript()
        with self.briefs.db() as con:
            con.execute("INSERT INTO episode_brief VALUES(?,?)", (EID, json.dumps({"state": "done", "overview": "x", "sections": []})))
        self.assertEqual(self.briefs.get(EID), {"state": "idle"})
        self.briefs.request(EID)
        self.work()
        self.assertEqual(self.briefs.get(EID)["paragraphs"], RESULT["paragraphs"])
        with patch.object(server, "codex_run", return_value=[{"overview": "x", "sections": []}]), \
                self.assertRaises(server.EngineUnavailable):
            server.write_brief([{}])

    def test_whole_episode_is_sent_unless_it_cannot_fit(self):
        doc = {"segments": [{"start": i * 4, "text": "x" * 60} for i in range(2700)]}   # 三小時
        text, times = brief.transcript(doc)
        self.assertEqual(brief.fit(text), (text, False))
        self.assertTrue("[2:59:12]" in text)
        self.assertEqual(times["0:00:16"], 16)
        self.assertTrue(brief.fit(text * 2)[1])

    def test_failure_can_be_retried(self):
        self.transcript()
        for bad in (Mock(side_effect=server.EngineUnavailable("沒有啟動")), Mock(return_value=[{"paragraphs": ["x"], "sections": []}])):
            self.briefs.run = bad
            self.briefs.request(EID)
            self.work()
            self.assertEqual(self.briefs.get(EID)["state"], "error")
        self.briefs.run = self.run
        self.assertEqual(self.briefs.request(EID), {"state": "running"})
        self.work()
        self.assertEqual(self.briefs.get(EID)["state"], "done")

    def test_waiting_episode_shows_the_publishers_intro(self):
        self.assertEqual(self.call("do_GET")[0], 404)
        server._transcription_sources[EID] = {"desc": "<p>About rain. https://x.invalid/?token=1</p>"}
        self.assertEqual(self.call("do_GET"), (200, {"state": "waiting", "intro": "About rain."}))
        self.assertEqual(self.call("do_POST")[0], 400)

    def test_only_the_local_page_may_spend_quota(self):
        self.transcript()
        self.assertEqual(self.call("do_POST", "http://evil.invalid")[0], 403)
        self.briefs._pool.submit.assert_not_called()

    def test_deleted_while_waiting_for_the_answer_leaves_nothing_behind(self):
        self.transcript()
        self.briefs.run = lambda items: (self.root / (EID + ".json")).unlink() or [ANSWER]
        self.briefs.request(EID)
        self.work()
        self.assertEqual(self.briefs.get(EID), {"state": "idle"})

    def test_old_bridge_is_named_as_the_reason(self):
        for health, error in ((b'{"ok": true}', server.EngineUnavailable), (b'{"brief": true}', ValueError)):
            reply = MagicMock(read=Mock(return_value=health))
            reply.__enter__.return_value = reply
            with patch.object(server, "codex_run", side_effect=ValueError("bad")), \
                    patch("urllib.request.urlopen", return_value=reply), self.assertRaises(error):
                server.write_brief([{}])

    @patch.object(codex_bridge, "CLAUDE", "mock-only")
    def test_bridge_checks_the_request(self):
        good = {"title": "Rain", "minutes": 2, "transcript": "It rains.", "sampled": False}
        with patch.object(codex_bridge, "run_claude", return_value=[ANSWER]) as run:
            for items in ([], [good, good], [dict(good, transcript="")], [dict(good, sampled=1)], [dict(good, extra=1)]):
                with self.assertRaises(ValueError): codex_bridge.run_codex("brief", items)
            run.assert_not_called()
            self.assertEqual(codex_bridge.run_codex("brief", [good]), [ANSWER])


if __name__ == "__main__":
    unittest.main()

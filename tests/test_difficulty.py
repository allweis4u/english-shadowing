import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import difficulty


def episode(duration=30):
    return {"duration":duration, "segments":[
        {"text":"[music] Don't miss the train when it leaves the station tonight.", "start":2, "end":8},
        {"text":"Can we bring our own carry-on bags on the train?", "start":14, "end":20},
    ]}


class MeasurementTests(unittest.TestCase):
    def test_real_duration_and_pause_adjusted_speech(self):
        metrics = difficulty._measure(episode())
        self.assertEqual((metrics["words"],metrics["wpm"],metrics["speech_wpm"]), (20,40,100))
        self.assertNotIn("music", metrics["transcript"])
        self.assertFalse(metrics["sampled"])

    def test_merge_overlapping_word_intervals(self):
        doc = episode()
        doc["segments"][0]["words"] = [
            {"w":"Hello", "s":2, "e":3.5}, {"w":"World", "s":3, "e":4},
            {"w":"Again", "s":7, "e":8}]
        self.assertEqual(difficulty._measure(doc)["speech_wpm"],round(20*60/9))

    def test_insufficient_evidence(self):
        for doc in (episode(0),episode(5),{},{"segments":[{"text":"Hi.", "start":0, "end":1}]}):
            with self.assertRaises(ValueError):
                difficulty._measure(doc)

    def test_sampling_covers_beginning_middle_end_and_measures_all_words(self):
        doc = episode()
        doc["segments"][0]["text"] = "First " + "English " * 5000 + "middle " * 1000 + "language " * 5000
        metrics = difficulty._measure(doc)
        self.assertTrue(metrics["sampled"])
        self.assertEqual(metrics["words"],11011)
        text = metrics["transcript"]
        self.assertLessEqual(len(text),65000)
        self.assertTrue(text.startswith("First "))
        self.assertIn("middle",text)
        self.assertTrue(text.endswith("train?"))
        sample, sampled = difficulty._excerpt("🌏" * 65000)
        self.assertTrue(sampled)
        self.assertLess(len(json.dumps({"transcript":sample},ensure_ascii=False).encode()),240*1024)


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = lambda eid: Path(directory.name)/(eid + ".json")
        self.write("abc")
        self.con = sqlite3.connect(":memory:",check_same_thread=False)
        self.addCleanup(self.con.close)
        self.con.row_factory = sqlite3.Row
        difficulty.init(self.con)
        difficulty.init(self.con)
        self.valid = [{"level":"B1","summary":"可先跟讀","grammar":"時間子句","pace":"停頓較多",
                       "vocabulary":"日常用字","wpm":999}]
        self.run = Mock(return_value=self.valid)
        self.a = self.analyzer()

    def analyzer(self):
        a = difficulty.Analyzer(lambda:self.con,self.path,self.run)
        self.addCleanup(a._pool.shutdown)
        return a

    def write(self, eid, duration=30):
        self.path(eid).write_text(json.dumps(episode(duration)),encoding="utf-8")

    def drain(self):
        self.a._pool.submit(lambda:None).result(timeout=5)

    def blocked_run(self):
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def run(*args):
            started.set()
            release.wait(5)
            return self.valid
        self.run.side_effect = run
        self.assertEqual(self.a.request("abc")["state"],"queued")
        self.assertTrue(started.wait(5))
        return release

    def test_queue_deduplicates_and_serializes(self):
        self.assertEqual(self.a.request("other")["state"],"missing")
        self.write("other")
        release = self.blocked_run()
        self.assertEqual(self.a.request("abc")["state"],"running")
        self.assertEqual(self.a.request("other")["state"],"queued")
        self.assertEqual(self.a.request("other")["state"],"queued")
        release.set()
        self.drain()
        self.assertEqual(self.run.call_count,2)
        self.assertEqual(self.a.status("other")["state"],"done")

    def test_cache_survives_restart_and_invalidates_on_change(self):
        self.assertEqual(self.a.status("abc")["state"],"idle")
        self.a.request("abc")
        self.drain()
        self.run.assert_called_once_with("difficulty",[difficulty._measure(episode())],240)
        result = self.a.status("abc")
        self.assertEqual((result["state"],result["level"],result["wpm"]), ("done","B1",40))
        self.assertNotIn("transcript",result)
        self.assertEqual(self.analyzer().request("abc"),result)
        with patch("builtins.open", side_effect=AssertionError("逐字稿不應重讀")):
            self.assertEqual(self.a.request("abc"),result)
        with patch.object(difficulty,"VERSION",99):
            self.assertEqual(self.a.status("abc")["state"],"idle")
        self.write("abc",120)
        self.assertEqual(self.a.status("abc")["state"],"idle")
        self.a.request("abc")
        self.drain()
        self.assertEqual(self.a.status("abc")["wpm"],10)
        self.assertEqual(self.run.call_count,2)

    def test_transcript_changed_during_analysis(self):
        release = self.blocked_run()
        self.write("abc",120)
        self.assertEqual(self.a.request("abc")["state"],"queued")
        release.set()
        self.drain()
        self.assertEqual(self.a.status("abc")["wpm"],10)

    def test_retry_only_success_is_cached(self):
        self.run.side_effect = [RuntimeError("轉接程式未啟動"), [dict(self.valid[0],level="A3")], self.valid]
        for _ in range(2):
            self.a.request("abc")
            self.drain()
            self.assertEqual(self.a.status("abc")["state"],"error")
            self.assertEqual(self.con.execute("SELECT count(*) FROM episode_difficulty").fetchone()[0],0)
        self.a.request("abc")
        self.drain()
        self.assertEqual(self.a.status("abc")["state"],"done")


if __name__ == "__main__":
    unittest.main()

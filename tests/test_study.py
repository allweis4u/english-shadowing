import sqlite3
import unittest
from datetime import date, timedelta
from unittest.mock import Mock, patch

from app import study


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.row_factory = sqlite3.Row
        self.con.executescript("""
            CREATE TABLE vocab(id TEXT PRIMARY KEY,added TEXT);
            CREATE TABLE marks(id TEXT PRIMARY KEY,added TEXT);
            INSERT INTO vocab VALUES('abc-1','1');
            INSERT INTO marks VALUES('abc-1','2');
        """)
        study.init(self.con)
        study.init(self.con)
        self.day = date(2026, 12, 31)
        clock = patch.object(study, "today", side_effect=lambda: self.day)
        clock.start()
        self.addCleanup(clock.stop)

    def grade(self, kind, grade):
        with self.con:
            return study.grade_card(self.con, dict(day=self.day.isoformat(),kind=kind,id="abc-1",grade=grade))

    def test_intervals_and_same_id_in_two_collections(self):
        self.assertEqual(self.grade("vocab","good")["due"], "2027-01-03")
        self.assertEqual(self.grade("marks","again")["due"], "2027-01-01")
        with self.assertRaises(ValueError): self.grade("marks","again")
        self.assertEqual(study.summary(self.con)["due"],0)
        self.day += timedelta(days=1)
        self.assertEqual(study.summary(self.con)["due"],1)
        self.assertEqual(self.grade("marks","hard")["due"],"2027-01-03")
        self.day += timedelta(days=2)
        self.assertEqual(self.grade("vocab","good")["due"],"2027-01-10")
        self.assertEqual(study.summary(self.con)["streak"],1)

    def test_delete_and_resave(self):
        self.grade("vocab","good")
        with self.con:
            self.con.execute("DELETE FROM vocab")
            self.con.execute("INSERT INTO vocab VALUES('abc-1','3')")
        self.assertEqual(study.summary(self.con)["due"],2)

    def test_session_deduplication_and_streak(self):
        q = dict(mode="listen",question="a11000000001:1",points=100,correct=False)
        study.activity(self.con,q)
        study.activity(self.con,dict(q,correct=True))
        study.activity(self.con,q)
        stats = study.summary(self.con)["modes"]["listen"]
        self.assertEqual((stats["total"],stats["correct"],stats["points"]), (1,1,100))
        self.day += timedelta(days=1)
        study.activity(self.con,dict(seconds=5))
        self.assertEqual(study.summary(self.con)["streak"],2)
        self.assertRaises(ValueError, study.activity, self.con, dict(seconds=500))
        self.assertRaises(ValueError, study.activity, self.con, dict(q,question="bad"))

    def test_mission_replay_counts_once_per_day_without_saving_dialogue(self):
        for passed in (False, True, False, True):
            study.record_attempt(self.con, "mission", "cafe", passed, 100 if passed else 0)
        stats = study.summary(self.con)
        self.assertEqual(stats["missions"], ["cafe"])
        self.assertEqual(stats["modes"]["mission"]["points"], 100)
        self.assertEqual(stats["modes"]["mission"]["correct"], 1)
        self.day += timedelta(days=1)
        self.assertNotIn("mission", study.summary(self.con)["modes"])
        self.assertEqual(study.summary(self.con)["missions"], ["cafe"])
        with self.assertRaises(ValueError):
            study.activity(self.con, dict(mode="mission",question="cafe",correct=True,points=100))

    def test_cache_only_complete_grammar(self):
        run = Mock(return_value=[{}])
        db = lambda: self.con
        with self.assertRaises(ValueError): study.grammar(db,"It works.",run)
        run.return_value = [dict.fromkeys(("translation","structure","pattern","tip","example","example_zh"),"ok")]
        study.grammar(db,"It works.",run)
        self.assertEqual(study.grammar(db," It  works. ",run)["tip"],"ok")
        self.assertEqual(run.call_count,2)


if __name__ == "__main__":
    unittest.main()

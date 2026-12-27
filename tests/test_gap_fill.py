import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

with patch("os.makedirs"):
    from app import server


def segment(start, end, words, text="x"):
    step = (end - start) / max(1, len(words))
    return {"start": start, "end": end, "text": text,
            "words": [{"w": " " + w, "s": round(start + i * step, 2), "e": round(start + (i + 1) * step, 2)}
                      for i, w in enumerate(words)]}


class GapDetectionTests(unittest.TestCase):
    def test_only_long_holes_count(self):
        segs = [segment(0, 3, ["a"]), segment(4, 6, ["b"]), segment(35, 37, ["c"])]
        self.assertEqual(server.transcript_gaps(segs), [(6, 35)])

    def test_no_segments_no_gaps(self):
        self.assertEqual(server.transcript_gaps([]), [])
        self.assertEqual(server.transcript_gaps([segment(0, 3, ["a"])]), [])


class WordIndexShiftTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.executescript("""
            CREATE TABLE vocab (id TEXT PRIMARY KEY, ep TEXT, title TEXT, word TEXT, sentence TEXT,
                                t REAL, wi INTEGER, wi_end INTEGER, def TEXT, added TEXT);
            CREATE TABLE marks (id TEXT PRIMARY KEY, ep TEXT, title TEXT, text TEXT, zh TEXT,
                                t REAL, wi INTEGER, added TEXT);
            CREATE TABLE translations (ep TEXT, wi INTEGER, zh TEXT, PRIMARY KEY (ep, wi));
            CREATE TABLE cards (kind TEXT, id TEXT, stage INTEGER, due TEXT, PRIMARY KEY(kind,id));
        """)
        self.ep = "a" * 12

    def rows(self, table, columns):
        return sorted(tuple(r) for r in self.con.execute(f"SELECT {columns} FROM {table}"))

    def test_words_after_the_hole_move_and_words_before_stay(self):
        for wi in (3, 10, 11):
            self.con.execute("INSERT INTO translations VALUES (?,?,?)", (self.ep, wi, f"譯{wi}"))
        self.con.execute("INSERT INTO translations VALUES (?,?,?)", ("b" * 12, 10, "別集的"))
        server._shift_word_indices(self.con, self.ep, at=10, by=5)
        self.assertEqual(self.rows("translations", "ep, wi"),
                         [("a" * 12, 3), ("a" * 12, 15), ("a" * 12, 16), ("b" * 12, 10)])

    def test_shifting_does_not_trip_over_a_row_it_has_not_moved_yet(self):
        # 由小到大逐列 UPDATE 會在 10→15 的時候撞到還沒搬的 15，所以不能那樣寫
        for wi in (10, 11, 12, 13, 14, 15):
            self.con.execute("INSERT INTO translations VALUES (?,?,?)", (self.ep, wi, str(wi)))
        server._shift_word_indices(self.con, self.ep, at=10, by=5)
        self.assertEqual([r[0] for r in self.con.execute(
            "SELECT wi FROM translations WHERE ep=? ORDER BY wi", (self.ep,))], [15, 16, 17, 18, 19, 20])

    def test_saved_word_keeps_pointing_at_the_same_word(self):
        self.con.execute("INSERT INTO vocab (id,ep,word,wi,wi_end) VALUES (?,?,?,?,?)",
                         (f"{self.ep}-40", self.ep, "surgeon", 40, None))
        self.con.execute("INSERT INTO vocab (id,ep,word,wi,wi_end) VALUES (?,?,?,?,?)",
                         (f"{self.ep}-50-52", self.ep, "come true", 50, 52))
        self.con.execute("INSERT INTO vocab (id,ep,word,wi,wi_end) VALUES (?,?,?,?,?)",
                         (f"{self.ep}-2", self.ep, "this", 2, None))
        self.con.execute("INSERT INTO marks (id,ep,text,wi) VALUES (?,?,?,?)", (f"{self.ep}-45", self.ep, "a line", 45))
        for kind, iid in (("vocab", f"{self.ep}-40"), ("vocab", f"{self.ep}-50-52"),
                          ("vocab", f"{self.ep}-2"), ("marks", f"{self.ep}-45")):
            self.con.execute("INSERT INTO cards VALUES (?,?,?,?)", (kind, iid, 3, "2026-12-31"))

        server._shift_word_indices(self.con, self.ep, at=10, by=7)

        self.assertEqual(self.rows("vocab", "id, wi, wi_end"),
                         sorted([(f"{self.ep}-2", 2, None), (f"{self.ep}-47", 47, None), (f"{self.ep}-57-59", 57, 59)]))
        self.assertEqual(self.rows("marks", "id, wi"), [(f"{self.ep}-52", 52)])
        # 複習進度要跟著新的 id 走，不然那張卡就斷了
        self.assertEqual(self.rows("cards", "kind, id, stage"),
                         sorted([("marks", f"{self.ep}-52", 3), ("vocab", f"{self.ep}-2", 3),
                                 ("vocab", f"{self.ep}-47", 3), ("vocab", f"{self.ep}-57-59", 3)]))


class FillTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "tmp").mkdir()
        (self.root / "audio").mkdir()
        self.eid = "a" * 12
        (self.root / "audio" / f"{self.eid}.mp3").write_bytes(b"\0")
        self.doc = {"id": self.eid, "title": "T", "show": "S", "audio_file": f"{self.eid}.mp3",
                    "duration": 60.0,
                    "segments": [segment(0, 3.5, ["This", "is", "an", "ad"], "This is an ad"),
                                 segment(32.4, 36.0, ["Back", "to", "the", "show"], "Back to the show")]}
        (self.root / f"{self.eid}.json").write_text(json.dumps(self.doc), encoding="utf-8")
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE vocab (id TEXT PRIMARY KEY, ep TEXT, word TEXT, wi INTEGER, wi_end INTEGER);
            CREATE TABLE marks (id TEXT PRIMARY KEY, ep TEXT, text TEXT, wi INTEGER);
            CREATE TABLE translations (ep TEXT, wi INTEGER, zh TEXT, PRIMARY KEY (ep, wi));
            CREATE TABLE cards (kind TEXT, id TEXT, stage INTEGER, due TEXT, PRIMARY KEY(kind,id));
        """)
        import contextlib
        # 真正的 db() 回傳連線本身：`with` 會 commit 但不會關掉，這裡要照著做
        mocks = patch.multiple(server, LIB=self.root, TMP=self.root / "tmp", AUDIO_DIR=self.root / "audio",
                               _llm_lock=contextlib.nullcontext(), llm_unload=Mock(),
                               db=lambda: self.db, _decode=Mock())
        mocks.start()
        self.addCleanup(mocks.stop)

    def model_returning(self, pieces):
        """pieces: [(start, end, text, [words])]，時間相對於切出來的那一小段。"""
        def transcribe(clip, **kw):
            out = []
            for start, end, text, words in pieces:
                step = (end - start) / max(1, len(words))
                out.append(Mock(start=start, end=end, text=text, no_speech_prob=0.1, avg_logprob=-0.3,
                                words=[Mock(word=" " + w, start=start + i * step, end=start + (i + 1) * step)
                                       for i, w in enumerate(words)]))
            return out, None
        model = Mock()
        model.transcribe = transcribe
        return model

    def run_fill(self, pieces, rms=0.08):
        import numpy as np
        server._decode.return_value = np.full(60 * 16000, rms, dtype=np.float32)
        with patch.object(server, "_load_model", return_value=self.model_returning(pieces)):
            return server.fill_transcript_gaps(self.eid)

    def written(self):
        return json.loads((self.root / f"{self.eid}.json").read_text(encoding="utf-8"))

    def test_recovered_speech_lands_in_the_hole_with_real_timestamps(self):
        result = self.run_fill([(0.35, 8.0, "Hi, I'm Marie Gouy", ["Hi,", "I'm", "Marie", "Gouy"])])
        self.assertEqual(result["filled"], 1)
        self.assertEqual(result["words"], 4)
        segs = self.written()["segments"]
        self.assertEqual([s["text"] for s in segs], ["This is an ad", "Hi, I'm Marie Gouy", "Back to the show"])
        middle = segs[1]
        self.assertAlmostEqual(middle["start"], 3.85, places=2)   # 空白從 3.5 開始，不墊寬
        self.assertTrue(all(3.5 <= w["s"] <= 32.4 for w in middle["words"]), middle["words"])
        self.assertEqual([s["start"] for s in segs], sorted(s["start"] for s in segs))

    def test_saved_words_after_the_hole_follow_the_new_numbering(self):
        # 原本字序：This0 is1 an2 ad3 ｜ Back4 to5 the6 show7
        self.db.execute("INSERT INTO vocab VALUES (?,?,?,?,?)", (f"{self.eid}-7", self.eid, "show", 7, None))
        self.db.execute("INSERT INTO vocab VALUES (?,?,?,?,?)", (f"{self.eid}-1", self.eid, "is", 1, None))
        self.run_fill([(0.35, 8.0, "four more words here", ["four", "more", "words", "here"])])
        after = dict(self.db.execute("SELECT word, wi FROM vocab").fetchall())
        self.assertEqual(after, {"is": 1, "show": 11})   # 洞前面的不動，後面的 +4
        words = [w["w"].strip() for s in self.written()["segments"] for w in s["words"]]
        self.assertEqual(words[1], "is")
        self.assertEqual(words[11], "show")   # 收藏的那個字，位移後還是指到同一個字

    def test_silence_is_left_alone(self):
        result = self.run_fill([(0.35, 8.0, "should never be used", ["a", "b"])], rms=0.001)
        self.assertEqual(result["filled"], 0)
        self.assertEqual([s["text"] for s in self.written()["segments"]], ["This is an ad", "Back to the show"])

    def test_repeating_a_neighbouring_sentence_is_dropped(self):
        result = self.run_fill([(1.0, 9.0, "Back to the show", ["Back", "to", "the", "show"])])
        self.assertEqual(result["filled"], 0)
        self.assertEqual([s["text"] for s in self.written()["segments"]], ["This is an ad", "Back to the show"])

    def test_short_echo_of_the_sentence_before_the_hole_is_dropped(self):
        # 真的發生過：空白前面是「...supported by ads outside the UK.」，補回來的是一句「UK.」
        result = self.run_fill([(1.0, 2.4, "an ad", ["an", "ad"])])
        self.assertEqual(result["filled"], 0)

    def test_a_short_line_that_is_not_an_echo_still_goes_in(self):
        result = self.run_fill([(1.0, 3.0, "Join us if you can.", ["Join", "us", "if", "you", "can."])])
        self.assertEqual(result["filled"], 1)

    def test_hallucinated_silence_caption_is_dropped(self):
        def transcribe(clip, **kw):
            return [Mock(start=1.0, end=9.0, text="Thanks for watching!", no_speech_prob=0.95,
                         avg_logprob=-2.4, words=[])], None
        model = Mock(); model.transcribe = transcribe
        import numpy as np
        server._decode.return_value = np.full(60 * 16000, 0.08, dtype=np.float32)
        with patch.object(server, "_load_model", return_value=model):
            result = server.fill_transcript_gaps(self.eid)
        self.assertEqual(result["filled"], 0)

    def test_nothing_to_do_leaves_the_file_untouched(self):
        doc = dict(self.doc, segments=[segment(0, 3.5, ["a"]), segment(4.0, 6.0, ["b"])])
        (self.root / f"{self.eid}.json").write_text(json.dumps(doc), encoding="utf-8")
        before = (self.root / f"{self.eid}.json").read_text(encoding="utf-8")
        result = server.fill_transcript_gaps(self.eid)
        self.assertEqual(result["filled"], 0)
        self.assertEqual(result["gaps"], 0)
        self.assertEqual((self.root / f"{self.eid}.json").read_text(encoding="utf-8"), before)

    def test_missing_audio_says_so_instead_of_crashing(self):
        (self.root / "audio" / f"{self.eid}.mp3").unlink()
        with self.assertRaises(ValueError):
            server.fill_transcript_gaps(self.eid)

    def test_a_crash_before_the_file_is_written_leaves_the_numbering_alone(self):
        """字序只能在逐字稿換好之後才挪。

        一度不是這樣寫的：迴圈裡補一個洞就改一次資料庫，逐字稿最後才寫。
        結果那次跑壞之後，資料庫已經多挪了一個字，逐字稿卻還是舊的，
        收藏的單字就整批指到隔壁的字上面去了。
        """
        self.db.execute("INSERT INTO vocab VALUES (?,?,?,?,?)", (f"{self.eid}-7", self.eid, "show", 7, None))
        before = (self.root / f"{self.eid}.json").read_text(encoding="utf-8")
        with patch.object(server, "os", wraps=server.os) as fake_os:
            fake_os.replace.side_effect = OSError("磁碟滿了")
            fake_os.path = server.os.path
            with self.assertRaises(OSError):
                self.run_fill([(0.35, 8.0, "four more words here", ["four", "more", "words", "here"])])
        self.assertEqual(dict(self.db.execute("SELECT word, wi FROM vocab").fetchall()), {"show": 7})
        self.assertEqual((self.root / f"{self.eid}.json").read_text(encoding="utf-8"), before)


class AnchorTests(unittest.TestCase):
    """跟讀頁可能是補洞前載入的，收藏時送上來的字序就是舊的那一套。"""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.eid = "b" * 12
        self.sentence = "Taiwan is increasingly worried about China making a move on the island"
        words = ["Filler"] * 20 + self.sentence.split() + ["and", "so", "on"]
        doc = {"id": self.eid, "segments": [segment(0, 60, words)]}
        (self.root / f"{self.eid}.json").write_text(json.dumps(doc), encoding="utf-8")
        mocks = patch.multiple(server, LIB=self.root)
        mocks.start()
        self.addCleanup(mocks.stop)
        server._word_list.cache_clear()
        self.addCleanup(server._word_list.cache_clear)

    def item(self, **kw):
        return {"ep": self.eid, "word": "worried", "sentence": self.sentence, "wi": 23, **kw}

    def test_a_correct_index_is_left_exactly_as_it_is(self):
        given = self.item()
        self.assertIs(server.anchor_word_index(given), given)

    def test_a_stale_index_is_pulled_back_onto_the_right_word(self):
        fixed = server.anchor_word_index(self.item(wi=23 - 7))   # 頁面還是補洞前的字序
        self.assertEqual(fixed["wi"], 23)

    def test_a_phrase_keeps_its_length(self):
        fixed = server.anchor_word_index(self.item(word="increasingly worried", wi=10, wiEnd=11))
        self.assertEqual((fixed["wi"], fixed["wiEnd"]), (22, 23))

    def test_an_unknown_sentence_is_stored_as_sent(self):
        given = self.item(sentence="nothing like this appears anywhere", wi=999)
        self.assertEqual(server.anchor_word_index(given)["wi"], 999)

    def test_a_missing_transcript_does_not_block_saving(self):
        given = {"ep": "c" * 12, "word": "x", "sentence": "x y", "wi": 3}
        self.assertEqual(server.anchor_word_index(given)["wi"], 3)

    def test_a_marked_paragraph_is_anchored_by_its_own_text(self):
        fixed = server.anchor_word_index({"ep": self.eid, "text": self.sentence, "wi": 0}, "text")
        self.assertEqual(fixed["wi"], 20)

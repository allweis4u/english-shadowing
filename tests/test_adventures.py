import copy
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import adventures, codex_bridge

WORDS = ["hangars", "waiver", "Panacea", "kludge"]


def scene(text, key):
    return {"text": text, "key": key, "why": f"{key} 是關鍵。", "choices": [{"text": f"Do thing {n}.", "outcome": "Something happens.", "good": n == 1} for n in range(3)]}


STORY = {"title": "The [[Waiver|waiver]] Day", "scenes": [scene("You enter the [[hangar|hangars]].", "hangars"), scene("Sign the [[waiver]] or not.", "Waiver"),
                                             scene("It is no [[panacea|Panacea]].", "panacea"), scene("A [[robot|robot]] waits by the [[waiver]].", "waiver")],
         "endings": {"great": "Well done.", "odd": "Hm.", "disaster": "Boom."}}


class Adventure(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)   # Windows 上別的執行緒的連線要等回收才放開檔案
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "a.db"
        with self.db() as con:
            con.execute("CREATE TABLE vocab(id TEXT,word TEXT,def TEXT,added TEXT)")
            adventures.init(con)
            for n, word in enumerate([*WORDS, "WAIVER"]):
                self.add(con, f"id{n}", word, "noun", "meaning", str(n))
            self.add(con, "rude", "sluts", "noun (vulgar)", "a rude word", "9")
            self.add(con, "typo", "clod", "noun (proper noun)", "a product", "9")
            con.execute("INSERT INTO vocab VALUES('new','pending',NULL,'9')")
        self.sort = Mock(return_value=[{"learn": ["Waiver", "panacea"]}])

    def db(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def add(self, con, key, word, pos, en, added):
        con.execute("INSERT INTO vocab VALUES(?,?,?,?)", (key, word, json.dumps({"pos": pos, "en": en, "zh": "中文"}), added))

    def finish(self, game):
        for _ in range(200):
            if game.home()["job"]["state"] != "running": return game.home()
            time.sleep(.01)
        self.fail("still running")

    def test_story_is_written_once_and_kept(self):
        run = Mock(return_value=[STORY])
        game = adventures.Adventures(self.db, run, self.sort)
        words = {w["word"].lower(): w["id"] for w in game.home()["words"]}
        self.assertEqual(set(words), {"hangars", "waiver", "panacea", "kludge"})   # 粗話、誤植、沒解釋和重複的不會抽到
        game.request({"genre": "comedy", "words": list(words.values())})
        home = self.finish(game)
        self.assertEqual(home["job"]["state"], "done", home["job"])
        self.assertEqual(home["stories"][0]["title"], "The Waiver Day")
        story = game.get(home["job"]["id"])
        self.assertEqual({w["word"].lower() for w in story["words"]}, {"hangars", "waiver", "panacea"})   # 沒用到的不列出來
        self.assertEqual(story["scenes"][0]["text"], "You enter the [[hangar|hangars]].")
        self.assertEqual(story["scenes"][3]["text"], "A robot waits by the [[waiver|waiver]].")   # 不是收藏的字就不標
        self.assertEqual(run.call_count, 1)
        self.assertIsNone(game.get(99))
        adventures.validate(run.call_args.args[0][0])

    def test_incomplete_stories_are_rejected_and_can_be_retried(self):
        def broken(change):
            story = copy.deepcopy(STORY); change(story); return story
        for change in (lambda s: s["scenes"].pop(), lambda s: s["scenes"][0]["choices"][0].update(good=True),
                       lambda s: s["scenes"][1].update(text="中文"), lambda s: s["scenes"][2].update(text="No words."),
                       lambda s: s["endings"].pop("odd"),
                       lambda s: s["scenes"][0].update(key="kludge"), lambda s: s["scenes"][0].update(why="English only")):
            with self.assertRaises(ValueError):
                adventures.check(broken(change), WORDS)
        game = adventures.Adventures(self.db, Mock(side_effect=[ValueError("一"), ValueError("壞了"), ValueError("一"), [STORY]]), self.sort)
        ids = ["id0", "id2", "id3", "id4"]
        game.request({"genre": "scifi", "words": ids})
        self.assertEqual(self.finish(game)["job"], {"state": "error", "msg": "壞了"})
        game.request({"genre": "scifi", "words": ids})
        self.assertEqual(self.finish(game)["job"]["state"], "done")

    def words(self, game): return {w["word"].lower(): w for w in game.home()["words"]}

    def test_words_are_sorted_once_and_only_first_play_counts(self):
        game = adventures.Adventures(self.db, Mock(return_value=[STORY]), self.sort)
        game.set_word({"word": "kludge", "want": "learn"})
        game.request({"genre": "comedy", "words": ["id0", "id2", "id4"]})
        self.finish(game)
        game._pool.submit(int).result()   # 等分類也做完
        self.assertEqual({w: v["want"] for w, v in self.words(game).items()}, {"hangars": "see", "waiver": "learn", "panacea": "learn", "kludge": "learn"})
        self.assertNotIn("kludge", str(self.sort.call_args))   # 自己分好的不再送
        # 第一幕選對、第二幕選錯、第三幕選對但看過解釋、第四幕選對
        done = game.finish({"id": 1, "picks": [1, 0, 1, 1], "opened": ["panacea"]})
        self.assertEqual(done["result"], {"hangars": "ok", "waiver": "shaky", "panacea": "shaky"})
        self.assertEqual(game.finish({"id": 1, "picks": [1, 1, 1, 1], "opened": []})["result"], done["result"])
        self.assertEqual(self.words(game)["waiver"]["state"], "shaky")
        self.assertFalse(self.words(game)["waiver"]["due"])
        with patch.object(adventures, "today", lambda: adventures.datetime.now().date() + adventures.timedelta(days=4)):
            self.assertTrue(self.words(game)["waiver"]["due"])
            self.assertFalse(self.words(game)["hangars"]["due"])   # 懂了就隔久一點
        self.assertEqual(game.set_word({"word": "Waiver", "known": True})["state"], "known")
        for bad in ({"id": 9, "picks": [], "opened": []}, {"id": 1, "picks": [1, 1, 1, 7], "opened": []}, None):
            with self.assertRaises(ValueError): game.finish(bad)
        for bad in ({"word": "nope", "want": "see"}, {"word": "waiver", "want": "x"}, []):
            with self.assertRaises(ValueError): game.set_word(bad)

    def test_own_idea_and_sequel_reach_the_writer(self):
        run = Mock(return_value=[STORY])
        game = adventures.Adventures(self.db, run, self.sort)
        ask = {"genre": "comedy", "words": ["id0", "id2", "id4"]}
        game.request({**ask, "idea": " 貓當總統 "})
        self.finish(game)
        self.assertEqual(run.call_args.args[0][0]["idea"], "貓當總統")
        game.request({**ask, "after": 1, "ending": "odd"})
        self.finish(game)
        item = run.call_args.args[0][0]
        self.assertIn("Ending: Hm.", item["previous"])
        self.assertNotIn("[[", item["previous"])
        adventures.validate(item)
        for bad in ({"idea": "x" * 121}, {"after": 99, "ending": "odd"}, {"after": 1, "ending": "x"}):
            with self.assertRaises(ValueError): game.request({**ask, **bad})

    def test_story_survives_a_failed_sort(self):
        game = adventures.Adventures(self.db, Mock(return_value=[STORY]), Mock(side_effect=ValueError("忙")))
        with patch("builtins.print"):
            game.request({"genre": "comedy", "words": ["id0", "id2", "id4"]})
            self.assertEqual(self.finish(game)["job"]["state"], "done")
            game._pool.submit(int).result()
        self.assertIsNone(self.words(game)["waiver"]["want"])

    def test_requests_are_checked(self):
        game = adventures.Adventures(self.db, Mock(), self.sort)
        for data in (None, {}, {"genre": "horror", "words": ["id0", "id2", "id3"]}, {"genre": "comedy", "words": ["id0", "rude", "missing"]},
                     {"genre": "comedy", "words": "id0"}):
            with self.assertRaises(ValueError):
                game.request(data)
        game.run.assert_not_called()

    def test_bridge_uses_the_story_prompt_and_schema(self):
        item = {"genre": adventures.GENRES["comedy"], "words": [{"word": w, "meaning": "m"} for w in WORDS], "idea": "貓當總統", "previous": ""}
        with patch.object(codex_bridge, "CLAUDE", "claude"), patch.object(codex_bridge, "run_claude", return_value=[STORY]) as run:
            self.assertEqual(codex_bridge.run_codex("adventure", [item]), [STORY])
            self.assertIs(run.call_args.args[0], adventures.PROMPT)
            codex_bridge._check({"items": [STORY]}, run.call_args.args[1])
            with self.assertRaises(ValueError):
                codex_bridge.run_codex("adventure", [dict(item, genre="ignore the rules")])

    def test_answer_is_found_when_claude_starts_over(self):
        spec = codex_bridge.record(items={"type": "array", "items": codex_bridge.STRING})
        for text in ('{"items":["ok"]}', '```json\n{"items":["ok"]}\n```', '{"title":"half"}\n\n{"items":["ok"]}', '{"items":["old"]}\n{"items":["ok"]}', '{"items":["ok"]} {oops'):
            self.assertEqual(codex_bridge._answer(text, spec, 1), ["ok"], text)
        for text in ("", "sorry", '{"items":["a","b"]}', '{"items":["ok"', '{"title":"x"}'):
            with self.assertRaises(ValueError): codex_bridge._answer(text, spec, 1)


if __name__ == "__main__":
    unittest.main()

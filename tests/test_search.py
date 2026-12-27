import json
import os
import tempfile
import unittest

import numpy as np

from app import search, search_eval


def segments(*texts, seconds=5):
    return [dict(start=n * seconds, end=(n + 1) * seconds, text=t) for n, t in enumerate(texts)]


def fake_embed(texts, kind):
    """認得「貓」和 cat 是同一件事的假模型，測的是流程，不是模型好不好。"""
    topics = (("cat", "貓"), ("rocket", "火箭"), ("bread", "麵包"))
    out = np.array([[sum(w in t.lower() for w in topic) for topic in topics] + [0.01] for t in texts], dtype=np.float32)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


class Chunks(unittest.TestCase):
    def test_every_sentence_is_kept_and_neighbours_overlap(self):
        parts = search.chunks(segments(*[f"s{n} a b c d" for n in range(20)]), words=20, overlap=5)
        text = " ".join(p[2] for p in parts)
        self.assertTrue(all(f"s{n} " in text for n in range(20)))
        self.assertTrue(all(a[1] > b[0] for a, b in zip(parts, parts[1:])))
        self.assertEqual((parts[0][0], parts[-1][1]), (0, 100))

    def test_one_very_long_sentence_does_not_loop_forever(self):
        parts = search.chunks(segments("w " * 300, "short one", "w " * 300), words=20, overlap=30)
        self.assertLessEqual(len(parts), 3)
        self.assertEqual(search.chunks([]), [])


class Searching(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = folder.name
        self.write("aaaaaaaaaaaa", "The cat slept on the sofa.")
        self.write("bbbbbbbbbbbb", "A rocket was launched at dawn.")
        self.write("cccccccccccc", "Fresh bread needs time.")
        self.index = search.Index(self.library, embed=fake_embed)
        self.index.refresh()
        self.index.embed_missing()

    def write(self, ep, *texts):
        with open(os.path.join(self.library, ep + ".json"), "w", encoding="utf-8") as f:
            json.dump(dict(id=ep, title=ep, show="s", segments=segments(*texts)), f)

    def episodes(self, *args):
        return [hit["ep"][0] for hit in self.index.search(*args)]

    def test_keyword_matches_word_forms_but_not_other_languages(self):
        self.assertEqual(self.episodes("who is launching rockets?", "keyword"), ["b"])
        self.assertEqual(self.episodes("火箭", "keyword"), [])

    def test_vector_and_hybrid_answer_a_chinese_question(self):
        self.assertEqual(self.episodes("火箭", "vector")[0], "b")
        self.assertEqual(self.episodes("火箭", "hybrid")[0], "b")

    def test_a_word_found_everywhere_does_not_choose_the_results(self):
        self.write("dddddddddddd", *["AI is everywhere in this long sentence about nothing much"] * 200, "Zebra AI")
        self.index.refresh()
        self.assertEqual(self.episodes("AI 是什麼", "keyword"), [])
        self.assertEqual(len(self.index.search("zebra AI 是什麼", "keyword")), 1)

    def test_punctuation_in_a_question_is_not_query_syntax(self):
        for text in ('"cat" OR (', "cat* NOT -", "???", ""):
            self.index.search(text, "keyword")

    def test_changed_and_deleted_transcripts_are_followed(self):
        self.write("aaaaaaaaaaaa", "Now it is about bread and nothing else at all.")
        os.remove(os.path.join(self.library, "bbbbbbbbbbbb.json"))
        self.index.refresh()
        self.assertEqual(self.index.progress(), (1, 2))
        self.assertEqual([e["ep"][0] for e in self.index.episodes()], ["a", "c"])
        self.index.embed_missing()
        self.assertEqual(self.episodes("cat", "keyword"), [])
        self.assertEqual(sorted(self.episodes("rocket", "vector")), ["a", "c"])

    def test_without_a_model_only_keyword_works(self):
        index = search.Index(self.library, path=os.path.join(self.library, "other.db"))
        index.refresh()
        self.assertEqual(len(index.search("cat", "keyword")), 1)
        with self.assertRaises(ValueError):
            index.search("cat", "hybrid")

    def test_a_different_chunk_size_rebuilds(self):
        index = search.Index(self.library, embed=fake_embed, words=50)
        self.assertEqual(index.progress(), (0, 0))

    def test_reranking_reorders_the_candidates_and_needs_its_model(self):
        self.assertNotIn("rerank", self.index.modes())
        with self.assertRaises(ValueError):
            self.index.search("cat", "rerank")
        self.index.rerank = lambda query, texts: [float("bread" in t) for t in texts]
        self.assertEqual(self.episodes("cat", "rerank")[0], "c")
        self.assertEqual(len(self.index.search("cat", "rerank", 1)), 1)

    def test_fusion_prefers_what_both_agree_on(self):
        self.assertEqual(search.fuse([[1, 2, 3], [4, 2, 5]], 2)[0], 2)


class Scoring(unittest.TestCase):
    ANSWER = [dict(ep="a", start=100, end=110)]

    def test_touching_the_edge_is_not_an_answer(self):
        hit = lambda start, end, ep="a": dict(ep=ep, start=start, end=end)
        self.assertTrue(search_eval.relevant(hit(80, 130), self.ANSWER))
        self.assertFalse(search_eval.relevant(hit(60, 103), self.ANSWER))
        self.assertFalse(search_eval.relevant(hit(80, 130, "b"), self.ANSWER))
        self.assertEqual(search_eval.first_place([hit(0, 40), hit(90, 120)], self.ANSWER), 2)

    def test_summary(self):
        self.assertEqual(search_eval.summary([1, 2, 0, 10]), {"count": 4, "top1": 1, "top5": 2, "mrr": 0.4})

    def test_the_question_file_is_well_formed(self):
        questions = []
        for path in (search_eval.QUESTIONS, search_eval.NEW):
            with open(path, encoding="utf-8") as f:
                questions += json.load(f)
        self.assertEqual(len({q["question"] for q in questions}), len(questions))
        for q in questions:
            self.assertIn(q["lang"], ("en", "zh"))
            self.assertTrue(q["answers"] and all(a["start"] < a["end"] for a in q["answers"]))


if __name__ == "__main__":
    unittest.main()

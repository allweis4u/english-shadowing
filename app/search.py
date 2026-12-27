"""逐字稿檢索：切段、建索引、三種搜尋（關鍵字、向量、混合），以及把混合的前幾十名重新排序。

索引放在 library/search.db，跟 app.db 分開：它整份都能從逐字稿重建，刪掉也不會少任何東西。

段落用句子湊到固定字數，而不是照章節或 p 切——實際的逐字稿 p 幾乎全是 1，章節多數集數也沒有。
相鄰段落重疊一點，答案剛好跨在切口上時才不會兩邊都只剩半句。

向量全部載進記憶體逐一比對。幾千段用矩陣相乘只要幾毫秒，不需要向量資料庫。
"""
import json
import os
import re
import sqlite3
import threading

import numpy as np

WORDS, OVERLAP = 60, 15           # 每段幾個字、和前一段重疊幾個字。比過 60、120、220，見 evals/README.md
COMMON = 0.05                      # 出現在超過這個比例的段落裡的字，分不出哪一段比較相關
RRF = 60                          # 混合排名的平滑常數，沿用原論文的值，沒有針對題目調過
MODES = ("keyword", "vector", "hybrid", "rerank")
MODEL = "multilingual-e5-small"
RERANKER = "bge-reranker-v2-m3"
DEPTH = 50                         # 重新排序看前幾名。模型和深度怎麼選的，見 evals/README.md
STOP = set("a an and are as at be but by did do does for from had has have how i if in into is it its me my of on or "
           "our so than that the their them there they this to was we were what when where which who why will with "
           "you your".split())


def chunks(segments, words=WORDS, overlap=OVERLAP):
    """[(開始, 結束, 文字)]。只在句子之間切，時間才對得上可以播放的位置。"""
    out, first = [], 0
    size = [len(s["text"].split()) for s in segments]
    while first < len(segments):
        last, count = first, 0
        while last < len(segments) and (count < words or last == first):
            count += size[last]
            last += 1
        part = segments[first:last]
        out.append((part[0]["start"], part[-1]["end"], " ".join(s["text"].strip() for s in part)))
        if last == len(segments):
            break
        back, kept = last, 0
        while back - 1 > first and kept + size[back - 1] <= overlap:   # 至少往前走一句，不然會原地打轉
            back -= 1
            kept += size[back]
        first = back
    return out


class E5:
    """本機 CPU 上跑的多語 embedding。中文問題能直接找英文段落，不必先翻譯。"""

    def __init__(self, folder):
        import onnxruntime
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(os.path.join(folder, "tokenizer.json"))
        self.tokenizer.enable_truncation(512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.session = onnxruntime.InferenceSession(os.path.join(folder, "model.onnx"), providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}

    def __call__(self, texts, kind):
        # 這個模型訓練時就分問題和段落，少了前綴分數會變差。
        encoded = self.tokenizer.encode_batch([f"{kind}: {t}" for t in texts])
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        states = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
        pooled = (states * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        return (pooled / np.linalg.norm(pooled, axis=1, keepdims=True)).astype(np.float32)


class CrossEncoder:
    """問題和段落一起讀，直接給「這段有沒有回答到」的分數。

    向量是兩邊各自壓成一個點再比距離，快但會漏掉細節；這個慢得多，沒辦法掃整個庫，所以只拿來
    重排前幾十名。
    """

    def __init__(self, folder):
        import onnxruntime
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(os.path.join(folder, "tokenizer.json"))
        self.tokenizer.enable_truncation(512, strategy="only_second")
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.session = onnxruntime.InferenceSession(os.path.join(folder, "model.onnx"), providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}

    def __call__(self, query, texts, batch=16):
        scores = np.zeros(len(texts), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))   # 長度相近的放一批，少算補白
        for first in range(0, len(order), batch):
            part = order[first:first + batch]
            encoded = self.tokenizer.encode_batch([(query, texts[i]) for i in part])
            ids = np.array([e.ids for e in encoded], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
                    "token_type_ids": np.zeros_like(ids)}
            scores[part] = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0].reshape(-1)
        return scores


def model_folder(root, name=MODEL):
    return os.path.join(os.environ.get("HF_HOME") or os.path.join(root, "models"), "search", name)


def _load(kind, folder):
    ready = all(os.path.exists(os.path.join(folder, name)) for name in ("model.onnx", "tokenizer.json"))
    return kind(folder) if ready else None


def load_model(root):
    return _load(E5, model_folder(root))


def load_reranker(root, name=RERANKER):
    return _load(CrossEncoder, model_folder(root, name))


def fuse(rankings, limit):
    """名次融合（RRF）。關鍵字分數和向量相似度的單位不同，不能相加，只比名次就沒有這個問題。"""
    score = {}
    for ranking in rankings:
        for place, item in enumerate(ranking):
            score[item] = score.get(item, 0) + 1 / (RRF + place + 1)
    return sorted(score, key=lambda i: (-score[i], i))[:limit]


class Index:
    def __init__(self, library, path=None, embed=None, words=WORDS, overlap=OVERLAP, rerank=None, extra=()):
        self.library, self.path = library, path or os.path.join(library, "search.db")
        self.embed, self.words, self.overlap, self.rerank = embed, words, overlap, rerank
        self.extra = extra                  # library 以外也要找得到的逐字稿，例如內附短篇
        self.lock, self.matrix = threading.RLock(), None
        with self.db() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS episodes(ep TEXT PRIMARY KEY, stamp TEXT, title TEXT, show TEXT);
            CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, ep TEXT, start REAL, end REAL, text TEXT, vec BLOB);
            CREATE INDEX IF NOT EXISTS chunks_ep ON chunks(ep);
            CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(text, tokenize='porter unicode61');
            """)
            shape = f"{words}/{overlap}/{MODEL}"
            row = con.execute("SELECT value FROM meta WHERE key='shape'").fetchone()
            if not row or row[0] != shape:      # 切法或模型換了，舊段落和舊向量都不能混著用
                for table in ("episodes", "chunks", "words"):
                    con.execute(f"DELETE FROM {table}")
                con.execute("INSERT OR REPLACE INTO meta VALUES('shape',?)", (shape,))

    def db(self):
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        return _Closing(con)

    def refresh(self):
        """補上新的、改過的逐字稿，拿掉已刪除的。沒變的只看檔案時間，不重讀。"""
        with self.lock, self.db() as con:
            known = {r["ep"]: r["stamp"] for r in con.execute("SELECT ep,stamp FROM episodes")}
            found, paths = {}, {os.path.basename(p)[:12]: p for p in self.extra}
            for name in os.listdir(self.library):
                if re.fullmatch(r"[0-9a-f]{12}\.json", name):
                    paths[name[:12]] = os.path.join(self.library, name)
            for ep, path in paths.items():
                info = os.stat(path)
                found[ep] = f"{info.st_mtime_ns}/{info.st_size}"
            changed = [ep for ep, stamp in found.items() if known.get(ep) != stamp]
            for ep in [ep for ep in known if ep not in found] + changed:
                con.execute("DELETE FROM words WHERE rowid IN (SELECT id FROM chunks WHERE ep=?)", (ep,))
                con.execute("DELETE FROM chunks WHERE ep=?", (ep,))
                con.execute("DELETE FROM episodes WHERE ep=?", (ep,))
                self.matrix = None
            for ep in changed:
                try:
                    with open(paths[ep], encoding="utf-8") as f:
                        data = json.load(f)
                    parts = chunks(data["segments"], self.words, self.overlap)
                except (OSError, ValueError, KeyError, TypeError):
                    continue                    # 正在寫入或壞掉的檔案，下次再試
                con.execute("INSERT INTO episodes VALUES(?,?,?,?)", (ep, found[ep], data.get("title", ""), data.get("show", "")))
                for start, end, text in parts:
                    number = con.execute("INSERT INTO chunks(ep,start,end,text) VALUES(?,?,?,?)", (ep, start, end, text)).lastrowid
                    con.execute("INSERT INTO words(rowid,text) VALUES(?,?)", (number, text))

    def progress(self):
        with self.db() as con:
            total, ready = con.execute("SELECT count(*),count(vec) FROM chunks").fetchone()
        return ready, total

    def episodes(self):
        with self.db() as con:
            return [dict(row) for row in con.execute("SELECT ep,title,show FROM episodes ORDER BY show,title")]

    def embed_missing(self, batch=16):
        """替還沒有向量的段落算向量。每一批都存檔，中途關掉下次會接著做。"""
        while self.embed:
            with self.db() as con:
                rows = con.execute("SELECT id,text FROM chunks WHERE vec IS NULL ORDER BY length(text) LIMIT ?", (batch,)).fetchall()
            if not rows:
                return
            vectors = self.embed([r["text"] for r in rows], "passage")
            with self.lock, self.db() as con:   # 以文字比對，算到一半那一集被改掉時不會寫錯段落
                con.executemany("UPDATE chunks SET vec=? WHERE id=? AND text=?",
                                [(v.tobytes(), r["id"], r["text"]) for v, r in zip(vectors, rows)])
                self.matrix = None

    def _keyword(self, query, limit):
        terms = [t for t in re.findall(r"\w+", query.lower()) if t not in STOP]
        if not terms:
            return []
        with self.db() as con:
            # 中文問題裡常常只剩一個「AI」認得出來，拿它去比對等於隨便挑幾段，混合時還會擠掉語意找對的。
            total = con.execute("SELECT count(*) FROM words").fetchone()[0]
            seen = lambda t: con.execute("SELECT count(*) FROM words WHERE words MATCH ?", (f'"{t}"',)).fetchone()[0]
            terms = list(dict.fromkeys(terms))
            if re.search(r"[\u3400-\u9fff]", query):   # 整句英文不必濾：常見字合起來仍有用，濾掉反而變差
                terms = [t for t in terms if seen(t) <= max(COMMON * total, 5)]
            if not terms:
                return []
            match = " OR ".join(f'"{t}"' for t in terms)
            return [r[0] for r in con.execute("SELECT rowid FROM words WHERE words MATCH ? ORDER BY bm25(words),rowid LIMIT ?", (match, limit))]

    def _vector(self, query, limit):
        with self.lock:
            if self.matrix is None:
                with self.db() as con:
                    rows = con.execute("SELECT id,vec FROM chunks WHERE vec IS NOT NULL ORDER BY id").fetchall()
                self.matrix = ([r["id"] for r in rows],
                               np.stack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows]) if rows else None)
            ids, matrix = self.matrix
        if matrix is None:
            return []
        near = matrix @ self.embed([query], "query")[0]
        return [ids[i] for i in np.argsort(-near, kind="stable")[:limit]]

    def modes(self):
        """手上的模型做得到哪幾種搜尋。"""
        return tuple(m for m in MODES if m == "keyword" or self.embed and (m != "rerank" or self.rerank))

    def search(self, query, mode="hybrid", limit=10, depth=DEPTH):
        if mode not in MODES:
            raise ValueError("未知的搜尋方式")
        if mode not in self.modes():
            raise ValueError("還沒有這種搜尋要用的模型")
        if mode == "rerank":
            found = self.search(query, "hybrid", depth)
            scores = self.rerank(query, [hit["text"] for hit in found]) if found else []
            return [found[i] for i in np.argsort(-np.asarray(scores), kind="stable")[:limit]]
        pool = max(50, limit)                   # 融合前多取一些：兩邊都排中段的，合起來可能是最好的
        if mode == "keyword":
            order = self._keyword(query, limit)
        elif mode == "vector":
            order = self._vector(query, limit)
        else:
            order = fuse([self._keyword(query, pool), self._vector(query, pool)], limit)
        with self.db() as con:
            rows = {r["id"]: dict(r) for r in con.execute(
                "SELECT c.id,c.ep,c.start,c.end,c.text,e.title,e.show FROM chunks c JOIN episodes e USING(ep) "
                f"WHERE c.id IN ({','.join('?' * len(order))})", order)}
        return [rows[i] for i in order if i in rows]


class _Closing:
    """sqlite3 的 with 只管交易、不關連線；Windows 上沒關就刪不掉檔案。"""

    def __init__(self, con):
        self.con = con

    def __enter__(self):
        return self.con.__enter__()

    def __exit__(self, *error):
        try:
            return self.con.__exit__(*error)
        finally:
            self.con.close()

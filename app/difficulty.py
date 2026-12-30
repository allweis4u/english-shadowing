"""Podcast 單集難度。語速由完整時間軸計算，級別由 Codex 根據文字和語速估計。"""
import hashlib
import json
import math
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor

VERSION = 1  # 評級規則、提示詞或量測方式變更時遞增
LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
WORD = re.compile(r"[a-z]+(?:['’-][a-z]+)*", re.I)
MAX_CHARS = 65000


def init(con):
    con.execute("""CREATE TABLE IF NOT EXISTS episode_difficulty (
        ep TEXT PRIMARY KEY, version INTEGER NOT NULL, digest TEXT NOT NULL, result TEXT NOT NULL)""")


def _excerpt(text):
    # 轉接程式整個請求上限 256 KiB，另保留 JSON 結構及統計欄位的空間。
    def fits(value):
        return len(json.dumps(value, ensure_ascii=False).encode()) < 235 * 1024

    if len(text) <= MAX_CHARS and fits(text): return text, False
    separator = "\n[…]\n"
    width = (min(len(text), MAX_CHARS) - 11 * len(separator)) // 12
    while width:
        sections = []
        for i in range(12):
            start = (len(text) - width) * i // 11
            part = text[start:start + width]
            if i > 0 and " " in part: part = part.split(" ", 1)[1]
            if i < 11 and " " in part: part = part.rsplit(" ", 1)[0]
            sections.append(part.strip())
        sample = separator.join(sections)
        if fits(sample): return sample, True
        width = width * 3 // 4


def _interval(start, end):
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        return None
    if 0 <= start < end and math.isfinite(end):
        return start, end


def _measure(doc):
    lines, spans = [], []
    for seg in doc.get("segments") or []:
        tokens = seg.get("words") or []
        text = seg.get("text") or " ".join(w.get("w", "").strip() for w in tokens)
        text = re.sub(r"\[[^]]*\]|\((?:music|applause|laughter)\)", " ", text, flags=re.I)
        if not WORD.search(text): continue
        lines.append(" ".join(text.split()))
        times = [_interval(w.get("s"), w.get("e")) for w in tokens if WORD.search(w.get("w", ""))]
        if times and all(times):
            spans.extend(times)
        else:
            span = _interval(seg.get("start"), seg.get("end"))
            if not span: raise ValueError("逐字稿缺少有效的語音時間，請重新把音檔轉成文字。")
            spans.append(span)

    text = " ".join(lines)
    words = WORD.findall(text.lower())
    if len(words) < 20 or len(set(words)) < 4:
        raise ValueError("可辨識的英文內容不足，至少需要 20 個英文單字才能估計難度。")
    duration = float(doc.get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0 or max(e for _, e in spans) > duration + .1:
        raise ValueError("音檔長度與逐字稿時間不完整或不一致，請重新把音檔轉成文字。")

    # 保留自然停頓，略去片頭、片尾和超過兩秒的空白。重疊時段只算一次。
    spans.sort()
    start, end = spans[0]
    speech = 0
    for a, b in spans[1:]:
        if a - end > 2:
            speech += end - start
            start = a
        end = max(end, b)
    speech += end - start
    excerpt, sampled = _excerpt(text)
    return {"transcript": excerpt, "sampled": sampled, "words": len(words),
            "wpm": round(len(words) * 60 / duration),
            "speech_wpm": round(len(words) * 60 / min(speech, duration))}


def _stamp(path):
    s = os.stat(path)
    return VERSION, s.st_mtime_ns, s.st_size, s.st_ino, s.st_ctime_ns


def _result(response, metrics):
    if not isinstance(response, list) or len(response) != 1 or not isinstance(response[0], dict):
        raise ValueError("Codex 回傳格式錯誤，請重新分析。")
    row = response[0]
    fields = ("level", "summary", "vocabulary", "grammar", "pace")
    if row.get("level") not in LEVELS or not all(isinstance(row.get(k), str) and row[k].strip() for k in fields):
        raise ValueError("Codex 評級資料不完整，請重新分析。")
    return {"state": "done", **{k:row[k].strip() for k in fields},
            **{k:metrics[k] for k in ("words", "wpm", "speech_wpm", "sampled")}}


class Analyzer:
    """同一集去重，整個服務一次只跑一件，不佔用語音轉錄的鎖。"""

    def __init__(self, db, transcript_path, codex_run):
        self.db, self.path, self.run = db, transcript_path, codex_run
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="difficulty")
        self._lock = threading.Lock()
        self._states = {}

    def status(self, eid):
        return self._get(eid, enqueue=False)

    def request(self, eid):
        return self._get(eid, enqueue=True)

    def _cached(self, eid, path):
        with self.db() as con:
            row = con.execute("SELECT digest,result FROM episode_difficulty WHERE ep=? AND version=?",
                              (eid, VERSION)).fetchone()
        if row:
            with open(path, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() == row["digest"]:
                    return json.loads(row["result"])
        return {"state": "idle"}

    def _get(self, eid, enqueue):
        path = self.path(eid)
        with self._lock:
            try:
                stamp = _stamp(path)
                old, state = self._states.get(eid, (None, None))
                if old != stamp:
                    state = self._cached(eid, path)
                    self._states[eid] = stamp, state
            except FileNotFoundError:
                self._states.pop(eid, None)
                return {"state":"missing"}
            if enqueue and state["state"] in ("idle", "error"):
                state["state"] = "queued"
                state.pop("msg", None)
                self._pool.submit(self._analyze, eid, path, stamp, state)
            return state.copy()

    def _analyze(self, eid, path, stamp, state):
        with self._lock:
            if self._states.get(eid, (None,))[0] != stamp: return
            state["state"] = "running"
        try:
            with open(path, "rb") as f: raw = f.read()
            if _stamp(path) != stamp: return
            metrics = _measure(json.loads(raw))
            digest = hashlib.sha256(raw).hexdigest()
            result = _result(self.run("difficulty", [metrics], 240), metrics)
            if _stamp(path) != stamp: return
            with self.db() as con:
                con.execute("INSERT OR REPLACE INTO episode_difficulty VALUES(?,?,?,?)",
                            (eid, stamp[0], digest, json.dumps(result, ensure_ascii=False)))
        except Exception as e:
            result = {"state":"error", "msg":str(e)[:240] or "難度分析失敗，請稍後重試。"}
        with self._lock:
            state.update(result)

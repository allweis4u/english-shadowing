"""單集英文摘要。按了才寫，寫好存進資料庫，之後打開不再用 AI。"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

if __package__:
    from . import difficulty
else:
    import difficulty


def init(con):
    con.execute("CREATE TABLE IF NOT EXISTS episode_brief (ep TEXT PRIMARY KEY, result TEXT NOT NULL)")


def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def transcript(doc):
    """逐字稿加上時間記號，AI 才說得出每一段從哪裡開始。約每 15 秒一個，太疏的話會跳到前面的廣告。"""
    parts, times, last = [], {}, None
    for seg in doc.get("segments") or []:
        text = " ".join((seg.get("text") or "").split())
        if not text: continue
        start = float(seg.get("start") or 0)
        if last is None or start - last >= 15:
            last, mark = start, clock(start)
            times[mark] = start
            parts.append(f"[{mark}]")
        parts.append(text)
    return " ".join(parts), times


def fit(text):
    """轉接程式一次收 256 KiB，約三小時的節目。放得下就整集給，太長才平均抽段落。"""
    if len(json.dumps(text, ensure_ascii=False).encode()) < 235 * 1024: return text, False
    return difficulty._excerpt(text)


def check(response, times):
    row = response[0] if isinstance(response, list) and len(response) == 1 else None
    good = lambda s: isinstance(s, str) and s.strip()
    if (not isinstance(row, dict) or not isinstance(row.get("paragraphs"), list) or not row["paragraphs"]
            or not all(good(p) for p in row["paragraphs"]) or not isinstance(row.get("sections"), list)
            or not row["sections"] or not all(isinstance(s, dict) and good(s.get("title")) and good(s.get("text"))
                                              for s in row["sections"])):
        raise ValueError("摘要內容不完整，請重新產生。")
    # 時間只認逐字稿裡真的有的記號，AI 自己編的就不給連結
    return {"state": "done", "paragraphs": [p.strip() for p in row["paragraphs"]],
            "sections": [{"title": s["title"].strip(), "text": s["text"].strip(),
                          "start": times.get(str(s.get("start", "")).strip("[] "))} for s in row["sections"]]}


class Briefs:
    def __init__(self, db, transcript_path, run):
        self.db, self.path, self.run = db, transcript_path, run
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="brief")
        self._lock = threading.Lock()
        self._states = {}   # 只放排隊、處理中和失敗的，寫好的在資料庫

    def get(self, eid):
        with self.db() as con:
            row = con.execute("SELECT result FROM episode_brief WHERE ep=?", (eid,)).fetchone()
        saved = json.loads(row["result"]) if row else {}
        # 第一版只有大意加分段，沒有整篇文章，當作還沒寫，下次按了重寫
        return saved if saved.get("paragraphs") else self._states.get(eid, {"state": "idle"}).copy()

    def request(self, eid):
        with self._lock:
            state = self.get(eid)
            if state["state"] in ("idle", "error"):
                state = {"state": "running"}
                self._states[eid] = state.copy()
                self._pool.submit(self._write, eid)
            return state

    def _write(self, eid):
        try:
            path = self.path(eid)
            with open(path, encoding="utf-8") as f: doc = json.load(f)
            text, times = transcript(doc)
            if len(text) < 100: raise ValueError("這一集的英文內容太少，寫不出摘要。")
            excerpt, sampled = fit(text)
            minutes = max(1, round(float(doc.get("duration") or 0) / 60))
            result = check(self.run([{"title": str(doc.get("title") or "")[:300], "minutes": minutes,
                                      "transcript": excerpt, "sampled": sampled}]), times)
            with open(path, encoding="utf-8"): pass   # 等 AI 的時候這一集被刪掉了，就不要再存
            with self.db() as con:
                con.execute("INSERT OR REPLACE INTO episode_brief VALUES(?,?)", (eid, json.dumps(result, ensure_ascii=False)))
            self._states.pop(eid, None)
        except FileNotFoundError:
            self._states.pop(eid, None)
        except Exception as e:
            self._states[eid] = {"state": "error", "msg": str(e)[:240] or "摘要產生失敗，請重試。"}

"""Podcast 跟讀：列出 Apple Podcasts 科技分類熱門節目「當天新出」的集數，
選集後下載音檔、用 Whisper 轉錄。只有手動要求分析時才透過 Codex 評估單集難度。

啟動：雙擊 start.bat，或  .venv\\Scripts\\python app\\server.py
然後開  http://127.0.0.1:8770
"""
import glob, hashlib, html, json, os, re, sqlite3, sys, threading, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

if __package__:
    from . import adventures, answer, brief, study, difficulty, desktop_captions, missions
else:
    import adventures, answer, brief, study, difficulty, desktop_captions, missions

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
LIB = os.path.join(ROOT, "library")      # 逐字稿存這裡（每集一個 .json）
TMP = os.path.join(LIB, "tmp")           # 轉錄中的暫存音檔，轉完即刪
os.makedirs(TMP, exist_ok=True)

# ---------------------------------------------------------------- SQLite
# 單字本、句子標記、翻譯存在 library/app.db；逐字稿每集一個 .json（大、幾乎不改）。
DB = os.path.join(LIB, "app.db")

def db():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    return con

def db_init():
    with db() as con:
        con.execute("PRAGMA journal_mode=DELETE")   # Windows 資料夾掛進 Docker 時 WAL 不可靠
        con.executescript("""
        CREATE TABLE IF NOT EXISTS vocab (
            id TEXT PRIMARY KEY, ep TEXT NOT NULL, title TEXT, word TEXT NOT NULL, sentence TEXT,
            t REAL, wi INTEGER, wi_end INTEGER, def TEXT, added TEXT);
        CREATE TABLE IF NOT EXISTS marks (
            id TEXT PRIMARY KEY, ep TEXT NOT NULL, title TEXT, text TEXT, zh TEXT,
            t REAL, wi INTEGER, added TEXT);
        CREATE TABLE IF NOT EXISTS translations (
            ep TEXT NOT NULL, wi INTEGER NOT NULL, zh TEXT, PRIMARY KEY (ep, wi));
        CREATE TABLE IF NOT EXISTS translation_meta (ep TEXT PRIMARY KEY, engine TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS progress (ep TEXT PRIMARY KEY, pos REAL, updated TEXT);   -- 收聽進度
        -- 自己搜尋加進來的節目。只存 Apple 的節目編號，名稱、封面和 RSS 網址都還是跟 Apple 查，
        -- 跟寫死在 LISTS 裡的精選清單走同一條路，所以後面的流程完全不用改。
        CREATE TABLE IF NOT EXISTS my_shows (id INTEGER PRIMARY KEY, added TEXT);
        CREATE INDEX IF NOT EXISTS vocab_ep ON vocab(ep);
        CREATE INDEX IF NOT EXISTS marks_ep ON marks(ep);
        """)
        study.init(con)
        difficulty.init(con)
        brief.init(con)
        adventures.init(con)
    _migrate_json()

def _migrate_json():
    """第一次啟動時把舊的 JSON 檔搬進 SQLite，舊檔改名成 .migrated 留著當備份。"""
    def load(path):
        try:
            with open(path, encoding="utf-8") as f: return json.load(f)
        except (FileNotFoundError, ValueError): return None
    with db() as con:
        items = load(os.path.join(LIB, "vocab.json"))
        if items is not None:
            for v in items:
                con.execute("INSERT OR REPLACE INTO vocab VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (v["id"], v["ep"], v.get("title"), v["word"], v.get("sentence"), v.get("t"), v.get("wi"),
                             v.get("wiEnd"), json.dumps(v["def"], ensure_ascii=False) if v.get("def") else None, v.get("added")))
        items = load(os.path.join(LIB, "marks.json"))
        if items is not None:
            for m in items:
                con.execute("INSERT OR REPLACE INTO marks VALUES (?,?,?,?,?,?,?,?)",
                            (m["id"], m["ep"], m.get("title"), m.get("text"), m.get("zh"), m.get("t"), m.get("wi"), m.get("added")))
        for p in glob.glob(os.path.join(LIB, "*.zh.json")):
            d = load(p)
            if d is None: continue
            ep = os.path.basename(p)[:-len(".zh.json")]
            con.executemany("INSERT OR REPLACE INTO translations VALUES (?,?,?)", [(ep, int(k), z) for k, z in d["paras"].items()])
            con.execute("INSERT OR REPLACE INTO translation_meta VALUES (?,?,?)", (ep, d.get("engine"), datetime.now(timezone.utc).isoformat()))
    for p in [os.path.join(LIB, "vocab.json"), os.path.join(LIB, "marks.json")] + glob.glob(os.path.join(LIB, "*.zh.json")):
        if os.path.exists(p):
            os.replace(p, p + ".migrated"); print("已搬進 SQLite:", os.path.basename(p), flush=True)

COUNTRY = "us"
TOP_N = 10           # 排行榜只看前幾名

# 來源：Apple 排行榜分類（top:<genre>，top:all = 全部）或精選節目清單（list:<key>，值是 Apple 節目 id）
GENRES = [("all", "全部分類"), (1318, "科技"), (1489, "新聞"), (1321, "商業"), (1533, "科學"),
          (1304, "教育"), (1324, "社會與文化"), (1487, "歷史"), (1512, "健康"), (1303, "喜劇"),
          (1488, "真實犯罪"), (1545, "運動"), (1301, "藝術")]
LISTS = {
    "npr":   ("NPR 精選", [1222114325, 290783428, 1320118593, 1482575855, 1503226625, 1451109634,
                          1461493560, 214089682, 523121474, 121493804]),
    "learn": ("英語學習", [262026947, 1617614727, 751574016, 312059190, 1524310725, 1508191110]),
    "news":  ("國際新聞", [135067274, 1715473158, 1200361736, 1222114325, 1503226625]),
}
DEFAULT_SRC = "top:1318"

def channel_levels(cid):
    # 同一節目可能同時被 NPR、國際新聞選入。
    return [name for name, (_, ids) in LISTS.items() if cid in ids]

MINE = "list:mine"      # 自己加的節目，清單存在資料庫，不寫在 LISTS 裡

def my_show_ids():
    with db() as con:
        return [r["id"] for r in con.execute("SELECT id FROM my_shows ORDER BY added DESC, id")]

def keep_show(cid, keep):
    """加入或移除一個節目。清單變了就把快取丟掉，不然要等 6 小時才看得到。"""
    with db() as con:
        if keep:
            con.execute("INSERT OR IGNORE INTO my_shows VALUES (?,?)", (cid, datetime.now(timezone.utc).isoformat()))
        else:
            con.execute("DELETE FROM my_shows WHERE id=?", (cid,))
    _cache.pop(MINE, None)
    return my_show_ids()

def search_shows(term, limit=25):
    """用節目名稱找，回傳的資料跟其他來源同一個形狀，直接就能加進來。"""
    query = urllib.parse.urlencode({"media": "podcast", "country": COUNTRY, "limit": limit, "term": term})
    found = json.loads(http_get("https://itunes.apple.com/search?" + query))
    mine = set(my_show_ids())
    return [{"id": s["collectionId"], "name": s["collectionName"], "author": s.get("artistName", ""),
             "genre": s.get("primaryGenreName", ""), "feed": s["feedUrl"], "mine": s["collectionId"] in mine,
             "art": (s.get("artworkUrl600") or s.get("artworkUrl100", "")).replace("600x600bb", "300x300bb")}
            for s in found.get("results", []) if s.get("feedUrl") and s.get("collectionId")]

def sources():
    return ([{"id": f"top:{g}", "name": f"排行榜 · {n}"} for g, n in GENRES] +
            [{"id": f"list:{k}", "name": v[0]} for k, v in LISTS.items()] +
            [{"id": MINE, "name": "自己加的"}])
MODEL = "large-v3-turbo"   # 用顯示卡跑；沒有顯示卡時自動改用 CPU
UA = {"User-Agent": "Mozilla/5.0 podcast-reader"}

# ---------------------------------------------------------------- 抓清單
def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def ep_id(guid):
    return hashlib.sha1(guid.encode("utf-8")).hexdigest()[:12]

def _lookup(ids):
    shows = []
    for i in range(0, len(ids), 50):  # lookup 一次最多查一批
        r = json.loads(http_get("https://itunes.apple.com/lookup?id=" + ",".join(map(str, ids[i:i + 50]))))
        shows += [x for x in r["results"] if x.get("feedUrl")]
    rank = {str(k): n for n, k in enumerate(ids)}
    shows.sort(key=lambda x: rank.get(str(x["collectionId"]), 999))
    return [{"rank": rank.get(str(s["collectionId"]), 999) + 1, "name": s["collectionName"],
             "id": s["collectionId"], "author": s.get("artistName", ""), "genre": s.get("primaryGenreName", ""),
             "feed": s["feedUrl"], "levels": channel_levels(s["collectionId"]),
             "art": (s.get("artworkUrl600") or s.get("artworkUrl100", "")).replace("600x600bb", "300x300bb")} for s in shows]

_DIRECTORY_TTL = 6 * 3600
_FEED_TTL = 15 * 60
_RETRY_TTL = 60
_cache = {}        # src -> (到期時間, 排行榜頻道 ID)
_catalog = {}      # collectionId -> (到期時間, 頻道資料)
_catalog_lock = threading.Lock()

def cached_lookup(ids, refresh=False):
    """批次補齊尚未查過的頻道，排名依各呼叫端自己的清單重算。"""
    ids = list(dict.fromkeys(map(int, ids)))
    before = {cid: _catalog.get(cid) for cid in ids}
    with _catalog_lock:
        now = time.monotonic()
        missing = [cid for cid in ids if cid not in _catalog or _catalog[cid][0] <= now
                   or (refresh and _catalog[cid] is before[cid])]
        if missing:
            try:
                found = {int(s["id"]): s for s in _lookup(missing)}
            except Exception:
                if not any(_catalog.get(cid, (0, None))[1] for cid in ids):
                    raise
                found = {}
            now = time.monotonic()
            for cid in missing:
                if cid in found:
                    _catalog[cid] = (now + _DIRECTORY_TTL, found[cid])
                else:
                    _catalog[cid] = (now + _RETRY_TTL, _catalog.get(cid, (0, None))[1])
        result = [dict(s, rank=rank) for rank, cid in enumerate(ids, 1)
                  if (s := _catalog[cid][1])]
        while len(_catalog) > 256:
            del _catalog[next(iter(_catalog))]
        return result

def _source_ids(src):
    kind, _, key = src.partition(":")
    if src == MINE:
        return my_show_ids()
    if kind == "list" and key in LISTS:
        return LISTS[key][1]
    if kind == "top" and key in {str(g) for g, _ in GENRES}:
        g = "" if key == "all" else f"/genre={key}"
        d = json.loads(http_get(f"https://itunes.apple.com/{COUNTRY}/rss/toppodcasts/limit={TOP_N}{g}/json"))
        return [e["id"]["attributes"]["im:id"] for e in d["feed"].get("entry", [])]
    raise ValueError("未知的來源：" + src)

@lru_cache(maxsize=32)
def _directory_lock(src):
    return threading.Lock()

def cached_shows(src, refresh=False):
    before = _cache.get(src)
    with _directory_lock(src):
        entry = _cache.get(src)
        if not entry or entry[0] <= time.monotonic() or (refresh and entry is before):
            try:
                ids = _source_ids(src)
                ttl = _DIRECTORY_TTL if ids else _RETRY_TTL
            except Exception:
                if not entry: raise
                ids, ttl = entry[1], _RETRY_TTL
            entry = _cache[src] = (time.monotonic() + ttl, ids)
    return cached_lookup(entry[1], refresh)

def _txt(el, tag, ns=None):
    x = el.find(tag, ns or {})
    return (x.text or "").strip() if x is not None else ""

ITUNES = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"}

def parse_duration(s):
    if not s: return 0
    try:
        p = [int(float(x)) for x in s.split(":")]
    except ValueError:
        return 0
    t = 0
    for x in p: t = t * 60 + x
    return t

def _read_feed(url):
    root = ET.fromstring(http_get(url, timeout=20))
    if root.find("channel") is None and root.find("item") is None:
        raise ValueError("節目來源不是 RSS")
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    until = now + timedelta(seconds=_FEED_TTL)
    items = []
    for it in root.iter("item"):
        try:
            pub = parsedate_to_datetime(_txt(it, "pubDate"))
            if pub.tzinfo is None: pub = pub.replace(tzinfo=timezone.utc)
            pub = pub.astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            continue
        enc = it.find("enclosure")
        if pub > until or enc is None or not enc.get("url"): continue
        items.append((pub, it, enc.get("url")))

    # 舊集只補到 40 集。七天內的集數供「最新集數」共用，預告集等到上架才列出。
    items.sort(key=lambda row: row[0], reverse=True)
    out, seen = [], set()
    published = 0
    for pub, it, audio in items:
        if pub < since and published >= 40: break
        guid = _txt(it, "guid") or audio
        if guid in seen: continue
        seen.add(guid)
        if pub <= now: published += 1
        img = it.find("itunes:image", ITUNES)
        out.append({
            "id": ep_id(guid), "art": img.get("href") if img is not None else "",
            "title": _txt(it, "title"), "pub": pub.isoformat(),
            "audio": audio,
            "duration": parse_duration(_txt(it, "itunes:duration", ITUNES)),
            "desc": _txt(it, "description") or _txt(it, "itunes:summary", ITUNES),
        })
    return out

_known = {}   # id -> episode meta（給「處理」時找得到音檔網址）

class _Feed:
    def __init__(self):
        self.lock = threading.Lock()
        self.episodes = []
        self.attempt = 0
        self.expires = 0
        self.day = self.checked_at = self.url = None
        self.stale = False

@lru_cache(maxsize=128)
def _feed(cid):
    return _Feed()

def feed_checked_at(cid):
    """最近一次成功取得 RSS 的時間，供瀏覽器計算快取剩餘有效期。"""
    return _feed(int(cid)).checked_at

def feed_episodes(show, refresh=False):
    feed = _feed(int(show["id"]))
    attempt = feed.attempt
    # 各頻道各自鎖定，同時進來的手動更新共用已在進行的請求。
    with feed.lock:
        today = study.today()
        if (feed.url != show["feed"] or feed.day != today or time.monotonic() >= feed.expires
                or (refresh and feed.attempt == attempt)):
            feed.day, feed.url = today, show["feed"]
            try:
                feed.episodes = _read_feed(feed.url)
            except Exception:
                feed.stale = True
                feed.expires = time.monotonic() + _RETRY_TTL
            else:
                feed.stale = False
                feed.checked_at = int(time.time() * 1000)
                feed.expires = time.monotonic() + _FEED_TTL
            feed.attempt += 1
        now = datetime.now(timezone.utc).isoformat()
        eps = [dict(e, rank=show.get("rank", 1), channel=show["id"], show=show["name"],
                    art=e["art"] or show["art"]) for e in feed.episodes if e["pub"] <= now]
        return eps, feed.stale

def episode_intro(description):
    text = re.sub(r"<[^>]+>", " ", description or "")
    text = re.sub(r"https?://\S+", "", html.unescape(text))
    text = " ".join(text.split())
    return text[:400].rstrip() + ("…" if len(text) > 400 else "")

def _mark(eps):
    for e in eps:
        _known[e["id"]] = e
        e.update(episode_status(e["id"]))
        e["intro"] = episode_intro(e.get("desc"))
    return [{k: v for k, v in e.items() if k != "desc"} for e in eps]

def show_episodes(cid, limit=40, refresh=False):
    found = cached_lookup([cid], refresh)
    if not found: raise ValueError("找不到這個節目")
    show = found[0]
    eps, stale = feed_episodes(show, refresh)
    midnight = datetime.combine(study.today(), datetime.min.time(), study.TAIWAN).astimezone(timezone.utc).isoformat()
    eps = [e for i, e in enumerate(eps) if i < limit or e["pub"] >= midnight]
    info = {k: show[k] for k in ("id", "name", "author", "genre", "art", "levels")}
    return {"show": info, "episodes": _mark(eps), "stale": stale, "checkedAt": feed_checked_at(cid)}

def list_new(days=1, src=DEFAULT_SRC, refresh=False):
    shows = cached_shows(src, refresh)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with ThreadPoolExecutor(16) as ex:
        eps = [e for lst, _ in ex.map(lambda s: feed_episodes(s, refresh), shows) for e in lst if e["pub"] >= since]
    eps = list({e["id"]: e for e in eps}.values())   # 同一集出現在多個清單時去重
    eps.sort(key=lambda e: e["pub"], reverse=True)
    return _mark(eps)

# ---------------------------------------------------------------- 章節
def parse_chapters(desc):
    text = re.sub(r"<br\s*/?>|</p>", "\n", desc or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    ch = []
    for line in text.splitlines():
        m = re.match(r"\s*[\(\[]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\)\]]?\s*[-–—:]?\s*(.+)", line)
        if m:
            t = 0
            for x in m.group(1).split(":"): t = t * 60 + int(x)
            ch.append([t, m.group(2).strip()])
    return ch if len(ch) >= 2 else []

# ---------------------------------------------------------------- 轉錄
jobs = {}            # id -> {"state": queued|downloading|transcribing|done|error, "progress": 0..1, "msg": ...}
_transcriptions = ThreadPoolExecutor(max_workers=1)  # 依照選集順序，一次只轉一集
_downloads = ThreadPoolExecutor(max_workers=1)       # 下載不排在轉錄後面：音檔到了就能先聽
_download_lock = threading.Lock()                    # 一次只下載一集，也避免同一集被兩邊各抓一次
_submit_lock = threading.RLock()
_transcription_sources = {}  # 只有尚未完成的 Podcast，排隊時保留來源，避免頻道刷新換掉音檔
_model = None

def transcription_jobs():
    priority = {"transcribing": 0, "downloading": 1, "queued": 2, "error": 3}
    rows = []
    with _submit_lock:
        for eid, meta in _transcription_sources.items():
            job = jobs.get(eid, {}).copy()
            state = job.get("state")
            if state not in priority or (job.get("cancel") and state == "queued"):
                continue   # 取消後還沒輪到收尾的，不必繼續留在畫面上
            row = {key: meta.get(key, "") for key in ("title", "show", "art", "pub")}
            row.update(id=eid, duration=meta.get("duration") or 0, state=state,
                       progress=min(1, max(0, job.get("progress", 0))))
            if early := early_audio(eid):
                row["localAudio"] = early
            if state == "error":
                # 下載或解碼例外可能包含帶憑證的網址或本機檔案路徑。
                row["msg"] = "音檔下載或轉文字失敗，請重試。"
            rows.append(row)
    return sorted(rows, key=lambda row: priority[row["state"]])

def _load_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        try: _model = WhisperModel(MODEL, device="cuda", compute_type="float16")
        except Exception as e:
            print("顯示卡無法使用，Whisper 改用 CPU（small）:", e, flush=True)
            _model = WhisperModel("small", device="cpu", compute_type="int8")
    return _model

def _decode(path):
    import av, numpy as np
    c = av.open(path)
    r = av.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks = []
    for f in c.decode(audio=0):
        for g in r.resample(f): chunks.append(g.to_ndarray().reshape(-1))
    for g in r.resample(None): chunks.append(g.to_ndarray().reshape(-1))
    c.close()
    return np.concatenate(chunks).astype(np.float32) / 32768.0

class Cancelled(Exception):
    """使用者在擷取途中按了取消。"""

def _download(url, dest, job):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0); got = 0
        while True:
            if job.get("cancel"): raise Cancelled()
            b = r.read(1 << 16)
            if not b: break
            f.write(b); got += len(b)
            if total: job["progress"] = got / total

def drop_early_audio(eid):
    for path in glob.glob(os.path.join(TMP, eid + ".*")): os.remove(path)

def early_audio(eid):
    """已下載、還沒轉錄完的音檔網址。版本參數避免重新下載後，瀏覽器仍播放快取的舊檔。"""
    name = jobs.get(eid, {}).get("file")
    try: return f"/audio/{name}?v={os.stat(media_path(name)).st_mtime_ns}" if name else ""
    except OSError: return ""

def fetch_audio(eid):
    job = jobs[eid]
    meta = _transcription_sources.get(eid) or _known[eid]
    with _download_lock:
        if job.get("cancel"): raise Cancelled()   # 還在佇列裡就被取消的，不必下載
        if job.get("file") or job["state"] != "queued": return
        ext = os.path.splitext(urlparse(meta["audio"]).path)[1].lower()
        name = eid + (ext if ext in AUDIO_EXT else ".mp3")
        part = os.path.join(TMP, eid + ".audio")
        job.update(state="downloading", progress=0)
        try:
            drop_early_audio(eid)
            _download(meta["audio"], part, job)
            os.replace(part, os.path.join(TMP, name))   # 整檔到齊才換名，不會播到半截
            job["file"] = name
        finally:
            if os.path.exists(part): os.remove(part)
            job.update(state="queued", progress=0)

def prefetch(eid):
    """趁前面的集數還在轉錄時先下載。失敗不算數，輪到這一集時 process() 會再試一次。"""
    try: fetch_audio(eid)
    except Exception as e: print("預先下載沒有成功，輪到轉錄時再試:", type(e).__name__, flush=True)

def process(eid, analyze=False):
    meta = _transcription_sources.get(eid) or _known[eid]
    job = jobs[eid]
    try:
        if job.get("cancel"): raise Cancelled()   # 還在佇列裡就被取消的，輪到它時直接收工
        fetch_audio(eid)
        name = job["file"]
        early = os.path.join(TMP, name)
        job.update(state="transcribing", progress=0)
        pcm = _decode(early)
        if job.get("cancel"): raise Cancelled()   # 解碼中途停不下來，解完再看一次
        dur = len(pcm) / 16000
        with _llm_lock:   # 顯示卡輪流用：先把本機翻譯模型卸下，轉錄期間翻譯等一下
            llm_unload()
            segs, _ = _load_model().transcribe(pcm, language="en", word_timestamps=True,
                                               vad_filter=True, beam_size=5)
            res = []
            for s in segs:
                if job.get("cancel"): raise Cancelled()
                res.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                            "words": [{"w": w.word, "s": round(w.start, 2), "e": round(w.end, 2)} for w in s.words]})
                job["progress"] = min(1, s.end / dur)
        # 保留轉錄用的這份音檔：這類節目每次下載插入的廣告不同，重抓網址會對不上逐字稿
        os.makedirs(AUDIO_DIR, exist_ok=True)
        for old in glob.glob(os.path.join(AUDIO_DIR, eid + ".*")): os.remove(old)
        os.replace(early, os.path.join(AUDIO_DIR, name))   # 正在先聽的人網址不變，不會中斷
        data = {"id": eid, "title": meta["title"], "show": meta["show"], "channel": meta.get("channel"), "pub": meta["pub"],
                "audio": meta["audio"], "audio_file": name, "art": meta.get("art", ""),
                "chapters": parse_chapters(meta.get("desc")) or meta.get("chapters") or [],
                "duration": dur, "segments": res}
        output = os.path.join(TMP, eid + ".json")
        with open(output, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(output, transcript_path(eid))
        job.update(state="done", progress=1)
    except Cancelled:
        # 取消的工作整列從清單消失，不留「失敗」讓人以為要重試。
        drop_early_audio(eid)
        with _submit_lock:
            _transcription_sources.pop(eid, None)
            jobs.pop(eid, None)
    except Exception as e:
        job.update(state="error", msg=str(e))   # 已下載的音檔留著，轉錄失敗也還能聽
    else:
        with _submit_lock:
            _transcription_sources.pop(eid, None)
        # 批次分析勾選到未轉錄的集數時，先轉錄再執行使用者指定的評級。
        if analyze:
            analyzer.request(eid)

# ---------------------------------------------------------------- 頁面
AUDIO_DIR = os.environ.get("AUDIO_DIR") or os.path.join(LIB, "audio")
AUDIO_EXT = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac",
             ".ogg": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav", ".webm": "audio/webm"}

SAMPLE = "a11000000001"

def media_path(name):
    if name == SAMPLE + ".mp3": return os.path.join(APP, "sample", name)
    path, early = os.path.join(AUDIO_DIR, name), os.path.join(TMP, name)
    # 還沒轉錄完的音檔放在 TMP；下載到一半的副檔名是 .audio，不在可播放的類型裡。
    if os.path.splitext(name)[1].lower() in AUDIO_EXT and not os.path.isfile(path) and os.path.isfile(early):
        return early
    return path

def transcript_path(eid):
    return os.path.join(APP, "sample", eid + ".json") if eid == SAMPLE else os.path.join(LIB, eid + ".json")

@lru_cache(maxsize=1024)
def _source_info(path, mtime_ns):
    # 以檔案時間更新快取。不要在每次換遊戲時重新解析整個逐字稿庫。
    with open(path,encoding="utf-8") as f: d = json.load(f)
    if not d.get("segments"): return None
    return dict(title=d["title"], show=d["show"], art=d.get("art",""), channel=d.get("channel"),
                duration=d.get("duration") or d["segments"][-1]["end"],
                audio=d.get("audio",""), audio_file=d.get("audio_file",""))

def study_home():
    with db() as con:
        result = study.summary(con)
        positions = {r["ep"]:r["pos"] for r in con.execute("SELECT * FROM progress ORDER BY updated DESC")}
        result["words"] = [r[0] for r in con.execute(
            "SELECT DISTINCT lower(word) FROM vocab WHERE length(word)=5 ORDER BY added DESC")]
    # 只擷取首頁需要的欄位，包含已轉語音的小說。
    files = glob.glob(os.path.join(LIB, "????????????.json"))
    ids = [os.path.basename(p)[:-5] for p in sorted(files,key=os.path.getmtime,reverse=True)]
    sources = []
    recent = {}
    for eid in dict.fromkeys([*positions,*ids,SAMPLE]):
        if not re.fullmatch("[0-9a-f]{12}",eid): continue
        try:
            path = transcript_path(eid)
            d = _source_info(path, os.stat(path).st_mtime_ns)
            if not d or not audio_url(d): continue
            sources.append(dict(id=eid, title=d["title"], show=d["show"], art=d["art"],
                                duration=d["duration"], pos=positions.get(eid,0)))
            # positions 按最近收聽排序。略過尚未播放的下載、小說和內建短篇。
            cid = d.get("channel")
            if positions.get(eid, 0) > 0 and type(cid) is int and 0 < cid < 10**12 and len(recent) < 8:
                recent.setdefault(cid, dict(id=cid, name=d["show"], art=d["art"]))
        except (OSError, ValueError, KeyError, TypeError): continue
    return {**result, "sources":sources, "recentChannels":list(recent.values()), "sample":SAMPLE}


def today_channels(raw_ids, refresh=False):
    """僅查詢瀏覽器尚缺或過期的頻道。回傳清單摘要，不帶音檔網址或工作狀態。"""
    if not re.fullmatch(r"[1-9][0-9]{0,11}(?:,[1-9][0-9]{0,11}){0,17}", raw_ids):
        raise ValueError("請指定 1 到 18 個頻道。")
    ids = list(dict.fromkeys(map(int, raw_ids.split(","))))
    shows = {s["id"]:s for s in cached_lookup(ids)}

    def summary(cid):
        show = shows.get(cid)
        if not show:
            return {"id":cid, "stale":True}
        episodes, stale = feed_episodes(show, refresh=refresh)
        checked = feed_checked_at(cid)
        if checked is None:
            return {"id":cid, "stale":True}
        now = datetime.now(study.TAIWAN)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today = [ep for ep in episodes if start <= datetime.fromisoformat(ep["pub"]) <= now]
        latest = {k:today[0][k] for k in ("title","pub","duration")} if today else None
        return dict(id=cid, checkedAt=checked, count=len(today), latest=latest, stale=stale)

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(summary, ids))

def exercises(eid):
    with open(transcript_path(eid), encoding="utf-8") as f: d = json.load(f)
    with db() as con:
        misses = {r[0] for r in con.execute("""
            SELECT question FROM attempts WHERE question LIKE ? GROUP BY question
            HAVING max(CASE WHEN correct=0 THEN day END)>coalesce(max(CASE WHEN correct=1 THEN day END),'')
            """,(eid + ":%",))}
        done = [r[0] for r in con.execute("SELECT question FROM attempts WHERE day=? AND mode='listen' AND question LIKE ?",
                                         (study.today().isoformat(),eid + ":%"))]
    items = []
    for i, seg in enumerate(d["segments"]):
        text = seg.get("text","").strip()
        if not text or seg["end"] <= seg["start"]: continue
        key = f"{eid}:{i}"
        items.append(dict(key=key,text=text,clip=[max(0,seg["start"]-.08),seg["end"]+.12],miss=key in misses))
    return {"items":items,"audio":audio_url(d),"done":done}

def audio_url(d):
    f = d.get("audio_file")
    return f"/audio/{f}" if f and os.path.exists(media_path(f)) else d["audio"]

_ep_cache = {}   # eid -> (mtime, info, words[(s, e)])

def _ep_words(eid):
    p = transcript_path(eid)
    nv = None if os.path.exists(p) else novel_lookup(eid)
    if not os.path.exists(p) and not nv: return None, []
    mt = os.path.getmtime(p) if not nv else "text"
    c = _ep_cache.get(eid)
    if not c or c[0] != mt:
        if nv: d = novel_text_doc(*nv)   # 小說只看過文字、還沒轉語音
        else:
            with open(p, encoding="utf-8") as f: d = json.load(f)
        words, seg_of = [], []
        for si, sg in enumerate(d.get("segments", [])):
            for w in sg.get("words", []):
                words.append((w["s"], w["e"])); seg_of.append(si)
        info = {"title": d.get("title", ""), "show": d.get("show", ""), "art": d.get("art", ""), "audio": audio_url(d),
                "segs": [(sg["start"], sg["end"]) for sg in d.get("segments", [])], "seg_of": seg_of}
        c = _ep_cache[eid] = (mt, info, words)
    return c[1], c[2]

def review_data():
    """複習本：單字與標記的句子，附上可直接播放的片段時間。"""
    vocab, marks, eps = STORES["vocab"].load(), STORES["marks"].load(), {}
    for kind, items in (("vocab", vocab), ("marks", marks)):
        for it in items:
            info, words = _ep_words(it["ep"])
            if not info: continue
            eps.setdefault(it["ep"], {k: info[k] for k in ("title", "show", "art", "audio")})
            n = len(words); wi = min(max(int(it.get("wi") or 0), 0), n - 1) if n else 0
            if not n: continue
            if kind == "vocab":   # 單字所在那句（whisper 的 segment），片語跨句就延伸
                a = info["seg_of"][wi]; b = info["seg_of"][min(int(it.get("wiEnd") or wi), n - 1)]
                s0, e0 = info["segs"][a][0], info["segs"][b][1]
            else:                 # 標記的段落：從段首算原文字數
                cnt = max(1, len((it.get("text") or "").split()))
                s0, e0 = words[wi][0], words[min(wi + cnt - 1, n - 1)][1]
            it["clip"] = [round(max(0, s0 - 0.15), 2), round(e0 + 0.25, 2)] if info["audio"] else None   # 沒有語音就不能播
    return {"vocab": vocab, "marks": marks, "episodes": eps}

TTS_DIR = os.path.join(LIB, "tts")

def tts_mp3(text):
    """單字／例句發音：Google 翻譯的朗讀（瀏覽器沒有英文語音時的備援），存檔快取。"""
    text = re.sub(r"\s+", " ", text).strip()[:200]
    if not text: raise ValueError("沒有文字")
    os.makedirs(TTS_DIR, exist_ok=True)
    path = os.path.join(TTS_DIR, hashlib.sha1(text.lower().encode("utf-8")).hexdigest()[:16] + ".mp3")
    if not os.path.exists(path):
        url = "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=en-US&q=" + urllib.parse.quote(text)
        data = http_get(url, timeout=15)
        if len(data) < 500: raise ValueError("朗讀服務沒有回應")
        with open(path + ".tmp", "wb") as f: f.write(data)
        os.replace(path + ".tmp", path)
    with open(path, "rb") as f: return f.read()

def progress_get(eid):
    with db() as con:
        r = con.execute("SELECT pos FROM progress WHERE ep=?", (eid,)).fetchone()
    return r[0] if r else None

def progress_set(eid, pos):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO progress VALUES (?,?,?)", (eid, float(pos), datetime.now(timezone.utc).isoformat()))

def render_reader(eid, read=False):
    """跟讀頁。小說另有「閱讀模式」（read=True）：同一頁，只是不放語音，單字收藏、翻譯照常。"""
    p = transcript_path(eid)
    if os.path.exists(p): d = json.load(open(p, encoding="utf-8"))
    elif read and novel_lookup(eid): d = novel_text_doc(*novel_lookup(eid))
    else: return None
    tpl = open(os.path.join(APP, "reader_template.html"), encoding="utf-8").read()
    js = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    nav, home = "", "/"
    if d.get("kind") == "novel":   # 小說：上一章／下一章、回小說清單
        b, n, chs = d["book"], d["n"], novel_chapters(d["book"])
        home = "/#novel/" + b
        if read:
            nav = (f' <a class="chnav" id="tolisten" href="/ep/{eid}">🎧 跟讀模式</a>' if os.path.exists(p) else
                   f' <button class="chnav" id="tolisten" data-book="{b}" data-n="{n}">🔊 轉成語音</button>'
                   f'<span id="ttsst" class="ttsst"></span>') + _novel_nav(b, n)
        else:
            nav = f' <a class="chnav" id="toread" href="/novel/{b}/{n}">📖 閱讀模式</a>' + _novel_nav(b, n, listen=True)
    else:
        if isinstance(d.get("channel"), int):
            home = "/#channel/" + str(d["channel"])
        nav = f' <span id="episode-rating" data-ep="{eid}"></span>'
    return (tpl.replace("{{TITLE}}", html.escape(d["title"]))
               .replace("{{NAV}}", nav).replace("{{HOME}}", home)
               .replace("{{SHOW}}", html.escape(d["show"]))
               .replace("{{ART}}", html.escape(d.get("art") or "", quote=True))
               .replace("{{AUDIO}}", "" if read else html.escape(audio_url(d), quote=True))
               .replace("{{MODE}}", "read" if read else "listen")
               .replace("{{CHAPTERS}}", js(d.get("chapters") or []))
               .replace("{{KEY}}", eid).replace("{{TITLE_JSON}}", js(d["title"]))
               .replace("{{POS}}", json.dumps(progress_get(eid)))
               .replace("{{DATA}}", js({"segments": d["segments"]})))

def library_list():
    out = []
    with db() as con:
        vc = dict(con.execute("SELECT ep, COUNT(*) FROM vocab GROUP BY ep").fetchall())
        mc = dict(con.execute("SELECT ep, COUNT(*) FROM marks GROUP BY ep").fetchall())
        pg = {r[0]: (r[1], r[2]) for r in con.execute("SELECT ep, pos, updated FROM progress")}
    for p in glob.glob(os.path.join(LIB, "*.json")):
        if not re.fullmatch(r"[0-9a-f]{12}\.json", os.path.basename(p)): continue   # 只看逐字稿
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("kind") == "novel": continue   # 小說章節在「小說」分頁
            eid = d.get("id", "")
            gaps = transcript_gaps(d.get("segments") or [])
            out.append({**{k: d.get(k, "") for k in ("id", "title", "show", "pub", "art")}, "duration": d.get("duration") or 0,
                        "added": datetime.fromtimestamp(os.path.getmtime(p), timezone.utc).isoformat(),
                        "gaps": len(gaps), "gapSeconds": round(sum(b - a for a, b in gaps)),
                        "vocab": vc.get(eid, 0), "marks": mc.get(eid, 0), "difficulty": analyzer.status(eid),
                        "pos": pg.get(eid, (0, ""))[0] or 0, "listened": pg.get(eid, (0, ""))[1] or ""})
        except Exception:
            pass
    return sorted(out, key=lambda x: x["pub"], reverse=True)

# ---------------------------------------------------------------- 逐字稿搜尋
_search_lock = threading.Lock()
_search = dict(index=None, embedding=None)

def search_request(query, mode=""):
    """第一次搜尋才建索引。算向量要一陣子，放到背景做，這段時間先用關鍵字回答，並說明進度。"""
    if __package__: from . import search as engine
    else: import search as engine   # numpy 和模型只有搜尋用得到，不拖慢啟動
    query = query.strip()[:300]
    if mode and mode not in engine.MODES: raise ValueError("未知的搜尋方式。")
    with _search_lock:
        if _search["index"] is None:
            _search["index"] = engine.Index(LIB, embed=engine.load_model(ROOT), rerank=engine.load_reranker(ROOT),
                                            extra=[transcript_path(SAMPLE)])   # 剛安裝、還沒轉錄任何一集時也有東西可以試
        index = _search["index"]
        index.refresh()
        ready, total = index.progress()
        worker = _search["embedding"]
        if index.embed and ready < total and not (worker and worker.is_alive()):
            _search["embedding"] = threading.Thread(target=index.embed_missing, daemon=True)
            _search["embedding"].start()
    # 向量只算了一部分時，沒算到的集數會整個搜不到，所以要等全部算完才用。
    usable = bool(index.embed) and ready == total
    used = (mode or index.modes()[-1]) if usable else "keyword"   # 沒指定就用手上最準的那一種
    if used not in index.modes(): raise ValueError("還沒有下載這種搜尋要用的模型。")
    found = dict(mode=used, best=index.modes()[-1], model=bool(index.embed), ready=ready, total=total,
                 hits=index.search(query, used) if query else [])
    if not query: found["episodes"] = index.episodes()   # 還沒問問題時，頁面用來說明找得到哪些內容
    return found

def answer_request(query):
    """先搜尋，再請模型只根據前幾段回答。按了按鈕才會跑，因為會用到 AI 額度。"""
    if not isinstance(query, str) or not query.strip(): raise ValueError("請先輸入問題。")
    query = query.strip()[:300]
    return answer.ask(query, search_request(query)["hits"], codex_run)

# ---------------------------------------------------------------- 小說（文字 → Kokoro 語音 → 跟讀頁）
# 章節是 novels/ 裡的 .txt（掛載到 /novels，只讀）。同一本書可能分在好幾個資料夾
# （例：mybook-part1、mybook-part2），用資料夾名稱「-」前面的部分合併成一本。
NOVELS_DIR = os.environ.get("NOVELS_DIR", "/novels")
KOKORO_DIR = os.environ.get("KOKORO_DIR", "/models/kokoro")

def load_books(path):
    """{資料夾前綴: (書名, Kokoro 聲音)}。書單是個人資料，放 library/books.json，不寫在程式裡；沒有這個檔就用資料夾名稱當書名。"""
    try:
        with open(path, encoding="utf-8") as f:
            return {key: (book["title"], book.get("voice", "af_heart")) for key, book in json.load(f).items()}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        print("books.json 格式不對，先用資料夾名稱當書名:", e, flush=True)
        return {}

BOOKS = load_books(os.path.join(LIB, "books.json"))
_kokoro = None
_tts_cv = threading.Condition()
_tts_queue = []   # [(book, n)]，依序轉語音
_title_cache = {}  # 章節檔 -> 第一行標題

def novel_eid(book, n):
    return hashlib.sha1(f"novel:{book}:{n}".encode()).hexdigest()[:12]

def novel_chapters(book):
    """{章號: 檔案路徑}；同一章在好幾個資料夾時，資料夾名稱排前面的優先。"""
    out = {}
    for d in sorted(glob.glob(os.path.join(NOVELS_DIR, book + "-*"))):
        for p in glob.glob(os.path.join(d, "*.txt")):
            m = re.fullmatch(r"(\d+)\.txt", os.path.basename(p))
            if m: out.setdefault(int(m.group(1)), p)
    return out

def novel_books():
    found = {os.path.basename(d).split("-")[0] for d in glob.glob(os.path.join(NOVELS_DIR, "*-*")) if os.path.isdir(d)}
    return [b for b in BOOKS if b in found] + sorted(found - set(BOOKS))

def novel_paras(path):
    t = re.sub(r"©[ \t]*\w+", "", open(path, encoding="utf-8").read())   # 網站加在內文裡的版權字樣，不要念出來
    return [re.sub(r"\s+", " ", p).strip() for p in t.split("\n") if p.strip()]

def novel_list(book):
    with db() as con:
        pg = dict(con.execute("SELECT ep, pos FROM progress").fetchall())
    out = []
    for n, p in sorted(novel_chapters(book).items()):
        eid = novel_eid(book, n)
        title = _title_cache.get(p)
        if title is None:
            try:
                with open(p, encoding="utf-8") as f: title = f.readline().strip()
            except Exception: title = f"Chapter {n}"
            _title_cache[p] = title
        info = _ep_words(eid)[0] if os.path.exists(os.path.join(LIB, eid + ".json")) else None
        dur = (info["segs"][-1][1] if info and info["segs"] else 0)
        out.append({"n": n, "title": title, "id": eid, "ready": bool(info), "duration": dur, "pos": pg.get(eid) or 0,
                    "state": jobs.get(eid, {}).get("state", "")})
    return out

def _sentences(p):
    """切句，但保留句尾的引號（re.split 會吃掉，所以自己找切點）。"""
    out, start = [], 0
    for m in re.finditer(r"[.!?…]+[\"'”’)\]]*\s+(?=\S)", p):
        out.append(p[start:m.end()].strip()); start = m.end()
    if p[start:].strip(): out.append(p[start:].strip())
    return out

def novel_tts(book, n):
    """一章轉成語音 + 逐字稿（句子時間是準的，句子裡每個字照字母數平均分配）。"""
    global _kokoro
    import numpy as np, soundfile as sf
    if _kokoro is None:
        os.environ["ONNX_PROVIDER"] = "CPUExecutionProvider"
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(os.path.join(KOKORO_DIR, "kokoro-v1.0.onnx"), os.path.join(KOKORO_DIR, "voices-v1.0.bin"))
    eid = novel_eid(book, n); job = jobs[eid]
    path = novel_chapters(book)[n]
    title, voice = BOOKS.get(book, (book.title(), "af_heart"))
    paras = novel_paras(path)
    sr, chunks, segs, t = 24000, [], [], 0.0
    total = sum(len(p) for p in paras) or 1; done = 0
    for pi, p in enumerate(paras):
        for si, sen in enumerate(_sentences(p)):
            a, sr = _kokoro.create(sen, voice=voice, speed=1.0, lang="en-us")
            a = np.asarray(a, dtype=np.float32)
            loud = np.nonzero(np.abs(a) > 0.01)[0]
            a0, a1 = (loud[0], loud[-1] + 1) if len(loud) else (0, len(a))
            a = a[max(0, a0 - int(sr * 0.05)): a1 + int(sr * 0.08)]       # 去掉前後多餘的靜音
            gap = 0.45 if si == 0 and pi > 0 else (0.12 if segs else 0)
            if gap: chunks.append(np.zeros(int(sr * gap), np.float32)); t += gap
            dur = len(a) / sr
            ws = sen.split(); wt = [len(w) + 1 for w in ws]; tot = sum(wt) or 1
            words, c = [], t
            for w, k in zip(ws, wt):
                d = dur * k / tot; words.append({"w": " " + w, "s": round(c, 2), "e": round(c + d, 2)}); c += d
            segs.append({"start": round(t, 2), "end": round(t + dur, 2), "text": sen, "words": words, **({"p": 1} if si == 0 else {})})
            chunks.append(a); t += dur
        done += len(p); job["progress"] = done / total
    os.makedirs(AUDIO_DIR, exist_ok=True)
    tmp = os.path.join(AUDIO_DIR, eid + ".tmp.mp3")
    sf.write(tmp, np.concatenate(chunks), sr, format="MP3")
    os.replace(tmp, os.path.join(AUDIO_DIR, eid + ".mp3"))
    data = {"id": eid, "kind": "novel", "book": book, "n": n, "title": paras[0] if paras else f"Chapter {n}",
            "show": title, "pub": "", "audio": "", "audio_file": eid + ".mp3", "art": "", "chapters": [],
            "duration": t, "segments": segs, "voice": voice}
    with open(os.path.join(LIB, eid + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

def _novel_nav(b, n, listen=False):
    chs = novel_chapters(b); qs = "?listen=1" if listen else ""
    prev_n = max([c for c in chs if c < n], default=None); next_n = min([c for c in chs if c > n], default=None)
    return ((f' <a class="chnav" href="/novel/{b}/{prev_n}{qs}">‹ 上一章</a>' if prev_n is not None else "") +
            (f' <a class="chnav" href="/novel/{b}/{next_n}{qs}">下一章 ›</a>' if next_n is not None else ""))

def novel_request(book, n, prefetch=False):
    """排進轉語音佇列；已經有了就不動。回傳 job 狀態。"""
    eid = novel_eid(book, n)
    if os.path.exists(os.path.join(LIB, eid + ".json")): return {"state": "done", "id": eid}
    if n not in novel_chapters(book): raise ValueError("沒有這一章")
    with _tts_cv:
        if jobs.get(eid, {}).get("state") not in ("queued", "running"):
            jobs[eid] = {"state": "queued", "progress": 0, "id": eid}
            if prefetch: _tts_queue.append((book, n))
            else: _tts_queue.insert(0, (book, n))   # 你點開的那章優先
            _tts_cv.notify()
    return jobs[eid]

def novel_worker():
    while True:
        with _tts_cv:
            while not _tts_queue: _tts_cv.wait()
            book, n = _tts_queue.pop(0)
        eid = novel_eid(book, n)
        if os.path.exists(os.path.join(LIB, eid + ".json")):
            jobs[eid] = {"state": "done", "progress": 1, "id": eid}; continue
        jobs[eid].update(state="running", progress=0)
        try:
            novel_tts(book, n)
            jobs[eid].update(state="done", progress=1)
        except Exception as e:
            print("小說轉語音失敗:", book, n, e, flush=True)
            jobs[eid].update(state="error", msg=str(e))

def novel_text_doc(book, n):
    """還沒轉語音的章節：只有文字的逐字稿（沒有時間），斷字方式跟轉語音時一模一樣，收藏的單字位置才對得上。"""
    paras = novel_paras(novel_chapters(book)[n])
    segs = []
    for p in paras:
        for si, sen in enumerate(_sentences(p)):
            segs.append({"start": 0, "end": 0, "text": sen, "words": [{"w": " " + w, "s": 0, "e": 0} for w in sen.split()],
                         **({"p": 1} if si == 0 else {})})
    return {"id": novel_eid(book, n), "kind": "novel", "book": book, "n": n, "title": paras[0] if paras else f"Chapter {n}",
            "show": BOOKS.get(book, (book.title(),))[0], "audio": "", "audio_file": "", "art": "", "chapters": [], "segments": segs}

_novel_idx = {}
def novel_lookup(eid):
    """章節 id -> (book, n)；只有文字、還沒轉語音的章節沒有 .json，要靠這個找回來。"""
    if eid not in _novel_idx and time.time() - _novel_idx.get("_built", 0) > 60:   # 新章節一分鐘內就認得
        _novel_idx["_built"] = time.time()
        for b in novel_books():
            for n in novel_chapters(b): _novel_idx[novel_eid(b, n)] = (b, n)
    return _novel_idx.get(eid)

# ---------------------------------------------------------------- 中文翻譯
# 順序：Claude（本機轉接程式，用你已登入的 Claude Code）→ 本機 Qwen4 → 本機 Gemma 4 12B（都走 Ollama）。都不能用就回報錯誤，不用品質差的備援。
# 某個引擎失敗（沒額度、沒登入、Ollama 沒開…）就先冷卻一段時間，期間直接用下一個。
OLLAMA = os.environ.get("OLLAMA_URL", "").rstrip("/")   # 本機 Ollama（docker-compose.yml 設定）
# 本機模型依序嘗試：(引擎代號, Ollama 模型名稱)
LOCAL_LLMS = [("qwen", os.environ.get("OLLAMA_MODEL", "qwen4:35b-a3b")),
              ("gemma", os.environ.get("OLLAMA_MODEL2", "gemma4:12b"))]
_llm_blocked_until = {}
_llm_lock = threading.Lock()   # 本機翻譯請求依序處理

def zh_get(eid):
    with db() as con:
        meta = con.execute("SELECT engine FROM translation_meta WHERE ep=?", (eid,)).fetchone()
        if not meta: return None
        rows = con.execute("SELECT wi, zh FROM translations WHERE ep=?", (eid,)).fetchall()
    return {"engine": meta["engine"], "paras": {str(r["wi"]): r["zh"] for r in rows}}

def zh_save(eid, data):
    with db() as con:
        con.execute("DELETE FROM translations WHERE ep=?", (eid,))
        con.executemany("INSERT INTO translations VALUES (?,?,?)", [(eid, int(k), z) for k, z in data["paras"].items()])
        con.execute("INSERT OR REPLACE INTO translation_meta VALUES (?,?,?)", (eid, data["engine"], datetime.now(timezone.utc).isoformat()))

TRANSLATE_PROMPT = ("You translate English podcast transcript paragraphs into natural Traditional Chinese as used in Taiwan "
                 "(繁體中文，台灣用語). Keep names, companies and tickers recognizable. Input is a JSON array of strings. "
                 "Output ONLY a JSON array of translated strings, same length and order, no commentary, no code fences.")
_codex_blocked_until = 0
CODEX_BRIDGE = os.environ.get("CODEX_BRIDGE", "http://127.0.0.1:8771").rstrip("/")
BRIDGE_KEY_FILE = os.path.join(LIB, ".codex_bridge_key")

def codex_available():
    return bool(CODEX_BRIDGE) and os.path.isfile(BRIDGE_KEY_FILE)

class EngineUnavailable(Exception):
    """引擎暫時不能用（沒額度、沒登入、被擋），要冷卻。"""

def bridge_post(path, body, timeout):
    if not CODEX_BRIDGE:
        raise EngineUnavailable("請設定 CODEX_BRIDGE 並啟動 codex_bridge.bat。")
    try:
        with open(BRIDGE_KEY_FILE, encoding="ascii") as f: key = f.read().strip()
        req = urllib.request.Request(CODEX_BRIDGE + path, method="POST",
                                     data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={"Content-Type": "application/json", "X-Bridge-Key": key})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if path == "/captions" and e.code == 404:
            raise EngineUnavailable("請重新啟動 codex_bridge.bat 以啟用桌面字幕。") from e
        if e.code == 422: raise ValueError("Claude 回傳格式錯誤") from e
        if e.code in (502, 503, 504):
            raise EngineUnavailable(json.load(e).get("error", "本機轉接程式無法使用")) from e
        raise EngineUnavailable(f"轉接程式回應 HTTP {e.code}") from e
    except OSError as e:
        raise EngineUnavailable("字幕程式沒有啟動，請執行 codex_bridge.bat。" if path == "/captions" else "AI 功能沒有啟動，請執行 codex_bridge.bat。") from e

def codex_run(task, items, timeout=600):
    result = bridge_post("/run", {"task": task, "items": items}, timeout + 30)["items"]
    if not isinstance(result, list) or len(result) != len(items): raise ValueError("筆數對不上")
    return result

analyzer = difficulty.Analyzer(db, transcript_path, codex_run)

def newer_task(task, items, timeout, old):
    try: return codex_run(task, items, timeout)
    except ValueError as e:
        # 舊的轉接程式不認得這項工作，回的也是格式錯誤，要分開講才知道該怎麼辦
        with urllib.request.urlopen(CODEX_BRIDGE + "/health", timeout=3) as r:
            if not json.load(r).get(task):
                raise EngineUnavailable(old) from e
        raise

def write_brief(items):
    old = "AI 轉接程式還是舊版，重新開機或重新啟動它之後就能寫摘要。"
    result = newer_task("brief", items, 420, old)
    if isinstance(result[0], dict) and "overview" in result[0]: raise EngineUnavailable(old)
    return result

def write_story(items):
    return newer_task("adventure", items, 300, "AI 轉接程式還是舊版，重新開機或重新啟動它之後就能編故事。")

def sort_words(items):
    return newer_task("sort", items, 240, "AI 轉接程式還是舊版，重新開機或重新啟動它之後就能編故事。")

stories = adventures.Adventures(db, write_story, sort_words)

briefs = brief.Briefs(db, transcript_path, write_brief)

def brief_status(eid):
    """轉錄好的回摘要；還沒好的先給節目自己寫的簡介。"""
    if os.path.isfile(transcript_path(eid)): return briefs.get(eid)
    meta = _transcription_sources.get(eid)
    return {"state": "waiting", "intro": episode_intro(meta.get("desc"))} if meta else None

def episode_status(eid):
    job = jobs.get(eid, {}).copy()
    rating = analyzer.status(eid)
    done = rating["state"] != "missing"
    if done:
        job.update(state="done", progress=1)
        try:
            path = transcript_path(eid)
            meta = _source_info(path, os.stat(path).st_mtime_ns)
            if meta:
                job.update(localAudio=audio_url(meta), duration=meta["duration"])
        except (OSError, KeyError, ValueError, TypeError): pass
    elif job.get("state") == "done" or (job.get("cancel") and job.get("state") == "queued"): job = {}
    elif early := early_audio(eid): job["localAudio"] = early
    return {**job, "done":done, "difficulty":rating}

def episode_ids(ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 40 or not all(
            isinstance(eid, str) and re.fullmatch(r"[0-9a-f]{12}", eid) for eid in ids):
        raise ValueError("請選擇 1 到 40 集。")
    return list(dict.fromkeys(ids))

GAP_SECONDS = 10.0        # 比這短的空白多半是真的停頓或換場，不值得重跑一次模型
GAP_QUIET_RMS = 0.01      # 真的沒聲音就別餵給模型：它在靜音上會開始編字幕

# 切得剛剛好，一個 sample 都不要多。空白的兩端就是前一段最後一個字的結束和下一段第一個字的
# 開始，本來就不會切斷任何字；多墊 0.25 秒反而會把前一句的尾巴(«...outside the UK.») 帶進來，
# 模型就只轉出那個尾巴然後認定這段講完了 —— 正是當初造成這個洞的同一個毛病，再犯一次。
# 實測：切 3.25–32.65 只回 1 個字，切 3.5–32.4 回 79 個字。

def transcript_gaps(segments, min_gap=GAP_SECONDS):
    """逐字稿裡兩段之間超過 min_gap 的空白。"""
    return [(a["end"], b["start"]) for a, b in zip(segments, segments[1:])
            if b["start"] - a["end"] > min_gap]

def _words_before(segments, start):
    return sum(len(s.get("words") or []) for s in segments if s["start"] < start)

def _shift_word_indices(con, eid, at, by):
    """把第 at 個字以後的字序整個往後推 by 個。

    收藏的單字、標記的句子和整段翻譯都是用「第幾個字」定位的（跟讀頁把每個字依序
    編號，translations 更是直接拿它當主鍵），所以中間插進新的字，後面全部要跟著移，
    不然收藏的單字會標到別的字上面。
    """
    # translations 的主鍵就是 (ep, wi)，逐列 UPDATE 會在中途撞到還沒搬的那一列，
    # 所以整批讀出來、刪掉、再寫回去。
    rows = con.execute("SELECT wi, zh FROM translations WHERE ep=? AND wi>=?", (eid, at)).fetchall()
    if rows:
        con.execute("DELETE FROM translations WHERE ep=? AND wi>=?", (eid, at))
        con.executemany("INSERT INTO translations (ep, wi, zh) VALUES (?,?,?)",
                        [(eid, wi + by, zh) for wi, zh in rows])
    # 單字和標記的 id 內含字序，連 id 一起換；複習卡掛在 id 上，同一筆交易裡一起改。
    # 由大到小處理，免得新 id 撞到還沒換的舊 id。
    for table, kind in (("vocab", "vocab"), ("marks", "marks")):
        has_end = table == "vocab"
        columns = "id, wi, wi_end" if has_end else "id, wi, NULL"
        for old_id, wi, wi_end in con.execute(
                f"SELECT {columns} FROM {table} WHERE ep=? AND wi>=? ORDER BY wi DESC", (eid, at)).fetchall():
            new_id = f"{eid}-{wi + by}" + (f"-{wi_end + by}" if wi_end is not None else "")
            con.execute(f"UPDATE {table} SET id=?, wi=?{', wi_end=?' if has_end and wi_end is not None else ''} WHERE id=?",
                        ([new_id, wi + by] + ([wi_end + by] if has_end and wi_end is not None else []) + [old_id]))
            con.execute("UPDATE cards SET id=? WHERE kind=? AND id=?", (new_id, kind, old_id))

def _usable(segment, before_text, after_text):
    """丟掉模型掰出來的、或是把隔壁句子又講一次的內容。"""
    text = segment.text.strip()
    if not text:
        return False
    if segment.no_speech_prob > 0.6 or segment.avg_logprob < -1.0:
        return False
    neighbours = (before_text.strip(), after_text.strip())
    if text in neighbours:
        return False                               # 整句重複是典型的跳針
    # 「UK.」這種幾個字的碎片如果在隔壁句子裡面找得到，那是邊界回音，不是新內容
    return not (len(text.split()) <= 3 and any(text in n for n in neighbours if n))

def fill_transcript_gaps(eid, job=None):
    """把逐字稿漏掉的段落補回去。

    Whisper 一次看 30 秒。碰到像「This BBC podcast is supported by ads outside the UK.」
    這種開場短句，它有時候會判定這個窗講完了就跳到下一個窗，後面二十幾秒整段不看。
    音檔是好的、那段也是清楚的英文 —— 同一段音訊單獨餵進去就轉得出來，這支就是去
    把每個洞單獨重轉一次再接回去。
    """
    import numpy as np
    path = transcript_path(eid)
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    segments = doc.get("segments") or []
    gaps = transcript_gaps(segments)
    if not gaps:
        return {"gaps": 0, "filled": 0, "seconds": 0.0, "message": "沒有需要補的空白。"}

    audio = media_path(doc.get("audio_file") or "")
    if not doc.get("audio_file") or not os.path.isfile(audio):
        raise ValueError("找不到這一集的音檔，沒辦法重轉。")
    pcm = _decode(audio)
    filled = recovered = 0
    shifts = []
    with _llm_lock:                      # 跟轉錄共用顯示卡，排隊規矩一樣
        llm_unload()
        model = _load_model()
        # 由後往前補：先補後面的洞，前面那些洞的插入位置就不會被前一次插入推掉。
        for done, (start, end) in enumerate(reversed(gaps)):
            if job is not None:
                job["progress"] = done / len(gaps)
            clip = pcm[int(start * 16000):int(end * 16000)]
            if len(clip) < 16000 or float(np.sqrt((clip ** 2).mean())) < GAP_QUIET_RMS:
                continue                 # 真的是靜音，那本來就沒有字
            base = start
            at = _words_before(segments, start)
            before = next((s["text"] for s in reversed(segments) if s["end"] <= start), "")
            after = next((s["text"] for s in segments if s["start"] >= end), "")
            found = []
            produced, _ = model.transcribe(clip, language="en", word_timestamps=True,
                                           vad_filter=False, condition_on_previous_text=False, beam_size=5)
            for s in produced:
                middle = base + (s.start + s.end) / 2
                if not (start <= middle <= end) or not _usable(s, before, after):
                    continue             # 墊出來的那點邊界，講的是洞外面已經有的字
                found.append({"start": round(base + s.start, 2), "end": round(base + s.end, 2), "text": s.text.strip(),
                              "words": [{"w": w.word, "s": round(base + w.start, 2), "e": round(base + w.end, 2)}
                                        for w in s.words]})
            if not found:
                continue
            added = sum(len(s["words"]) for s in found)
            where = next(i for i, s in enumerate(segments) if s["start"] >= end)   # 洞後面那一段
            segments[where:where] = found
            filled += 1
            recovered += added
            # 先記下來，等逐字稿真的寫成功再一起改資料庫。在迴圈裡就改的話，中途有任何
            # 閃失都會留下「字序已經挪了、逐字稿還是舊的」的狀態，收藏的單字就全部標錯位。
            shifts.append((at, added))
    segments.sort(key=lambda s: s["start"])
    doc["segments"] = segments
    output = os.path.join(TMP, eid + ".patch.json")
    with open(output, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(output, path)
    # 逐字稿已經換好了，現在才把字序挪過去，而且整批在同一筆交易裡做完。
    with db() as con:
        for at, added in shifts:         # 由後往前，所以前面那些 at 不受影響
            _shift_word_indices(con, eid, at, added)
    _source_info.cache_clear()
    return {"gaps": len(gaps), "filled": filled, "words": recovered,
            "message": f"檢查 {len(gaps)} 處空白，補回 {filled} 處、共 {recovered} 個字。"
                       if filled else f"檢查 {len(gaps)} 處空白，那幾段聽起來沒有話，沒有補上任何內容。"}

def cancel_transcription(eid):
    """取消排隊中或正在跑的擷取。回傳有沒有真的取消到。"""
    with _submit_lock:
        job = jobs.get(eid)
        state = job.get("state") if job else None
        if state == "error":        # 已經停了，只是還留在清單上占位
            _transcription_sources.pop(eid, None)
            jobs.pop(eid, None)
            drop_early_audio(eid)
            return True
        if state not in ("queued", "downloading", "transcribing"):
            return False
        job["cancel"] = True        # 真正的收尾在 process()：它才知道自己走到哪
        return True

def delete_episode(eid):
    """刪掉已經擷取好的一集。

    單字和標記故意留著：它們各自存了原句和解釋，在複習本裡本來就讀得完整，
    而且 study 的 forget_vocab trigger 會連帶清掉複習卡，那是回不來的進度。
    要丟的話可以在複習本一筆一筆刪。翻譯、難度評級、收聽進度都能重新產生，跟著刪。
    """
    if eid == SAMPLE:
        raise ValueError("範例集數不能刪除。")
    with _submit_lock:
        if jobs.get(eid, {}).get("state") in ("queued", "downloading", "transcribing"):
            raise ValueError("這一集正在擷取中，請先取消再刪除。")
    path = transcript_path(eid)
    if not os.path.isfile(path):
        raise ValueError("找不到這一集。")
    os.remove(path)     # 先刪逐字稿：真要中途失敗，寧可留下孤兒音檔，也不要留下讀不開的一集
    for name in glob.glob(os.path.join(AUDIO_DIR, eid + ".*")):
        os.remove(name)
    with db() as con:
        for table in ("translations", "translation_meta", "progress", "episode_difficulty", "episode_brief"):
            con.execute(f"DELETE FROM {table} WHERE ep=?", (eid,))
    _source_info.cache_clear()
    return {"ok": True}

@lru_cache(maxsize=64)
def _word_list(path, mtime_ns):
    with open(path, encoding="utf-8") as f:
        return [re.sub(r"[^a-z0-9]", "", (w["w"] or "").lower())
                for s in (json.load(f).get("segments") or []) for w in s.get("words") or []]

def anchor_word_index(item, sentence_key="sentence"):
    """把收藏的字序對到目前的逐字稿。

    跟讀頁是載入當下算出字序的，可是補洞會在中間插進新的字，整份往後移。頁面開著沒
    重新整理就收藏，存進來的字序就是舊的那一套 —— 真的發生過，差了整整 107 個字。
    收藏時一起送上來的原句不受影響，拿它重新定位；對不上就相信送上來的，不亂猜。
    """
    try:
        path = transcript_path(item["ep"])
        words = _word_list(path, os.stat(path).st_mtime_ns)
        clean = lambda text: [t for t in (re.sub(r"[^a-z0-9]", "", w.lower()) for w in (text or "").split()) if t]
        sentence, wanted = clean(item.get(sentence_key)), clean(item.get("word") or item.get("text"))
        if not sentence or not wanted:
            return item
        here = int(item["wi"])
        if words[here:here + len(wanted)] == wanted:
            return item                       # 本來就對，什麼都不用做
        starts = [i for i in range(len(words) - len(sentence) + 1) if words[i:i + len(sentence)] == sentence]
        if len(starts) != 1:
            return item                       # 原句找不到或不只一處，寧可不動
        found = next((i for i in range(starts[0], starts[0] + len(sentence) - len(wanted) + 1)
                      if words[i:i + len(wanted)] == wanted), None)
        if found is None or found == here:
            return item
        print(f"收藏的字序對不上逐字稿，改以原句定位：{item['ep']} {here} → {found}", flush=True)
        item = dict(item, wi=found)
        if item.get("wiEnd") is not None:
            item["wiEnd"] = found + (len(wanted) - 1)
        return item
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return item

def gap_job_key(eid):
    return "gap-" + eid

def request_gap_fill(eid):
    """排進轉錄用的那條單執行緒佇列，才不會兩件事同時搶顯示卡。"""
    key = gap_job_key(eid)
    with _submit_lock:
        if jobs.get(key, {}).get("state") in ("queued", "running"):
            return jobs[key]
        if not os.path.isfile(transcript_path(eid)):
            raise ValueError("找不到這一集。")
        jobs[key] = {"state": "queued", "progress": 0}
        _transcriptions.submit(run_gap_fill, eid)
    return jobs[key]

def run_gap_fill(eid):
    job = jobs[gap_job_key(eid)]
    job.update(state="running", progress=0)
    try:
        job.update(state="done", progress=1, **fill_transcript_gaps(eid, job))
    except Exception as e:
        print("補洞失敗:", eid, e, flush=True)
        job.update(state="error", msg=str(e))

def prepare_episode(eid, analyze=False):
    with _submit_lock:
        if os.path.isfile(transcript_path(eid)):
            if analyze:
                analyzer.request(eid)
        elif eid not in _known and eid not in _transcription_sources:
            raise ValueError("節目清單已過期，請重新整理。")
        elif jobs.get(eid, {}).get("state") not in ("queued", "downloading", "transcribing"):
            # 重試排在佇列末端，優先用頻道最近一次取得的下載網址。
            previous = _transcription_sources.pop(eid, None)
            _transcription_sources[eid] = _known.get(eid, previous).copy()
            jobs[eid] = {"state":"queued", "progress":0}
            _downloads.submit(prefetch, eid)
            _transcriptions.submit(process, eid, analyze)
        elif jobs[eid]["state"] == "queued" and jobs[eid].pop("cancel", None):
            _downloads.submit(prefetch, eid)   # 取消後又反悔：原本的順位還在，接著用
    return episode_status(eid)

def codex_translate(texts):
    out = codex_run("translate", texts)
    if not all(isinstance(t, str) and t.strip() for t in out): raise ValueError("譯文格式錯誤")
    return [t.strip() for t in out]

def _ollama(path, body=None, timeout=30):
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

_tags_cache = [0, []]

def llm_available(model):
    if not OLLAMA: return False
    if time.time() < _llm_blocked_until.get(model, 0): return False
    if time.time() - _tags_cache[0] > 30:
        try: _tags_cache[1] = [m.get("name", "") for m in _ollama("/api/tags", timeout=5).get("models", [])]
        except Exception: _tags_cache[1] = []
        _tags_cache[0] = time.time()
    return any(n == model or n == model + ":latest" for n in _tags_cache[1])

def llm_unload():
    """要轉錄前先把本機翻譯模型從顯示卡卸下來，讓 Whisper 有空間。"""
    if not OLLAMA: return
    for _, model in LOCAL_LLMS:
        try: _ollama("/api/generate", {"model": model, "keep_alive": 0}, timeout=30)
        except Exception: pass

def llm_translate(model, texts):
    body = {"model": model, "stream": False, "think": False, "keep_alive": "3m",
            "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 4096},
            "messages": [{"role": "system", "content": TRANSLATE_PROMPT + " Translate every sentence completely; do not skip or summarize."},
                         {"role": "user", "content": json.dumps(texts, ensure_ascii=False)}]}
    try:
        with _llm_lock:
            d = _ollama("/api/chat", body, timeout=900)
    except urllib.error.HTTPError as e:   # 例如記憶體不夠載入不了
        raise EngineUnavailable(f"Ollama 錯誤 {e.code}: {e.read()[:200]!r}")
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise EngineUnavailable(f"Ollama 連不上: {e}")
    txt = (d.get("message") or {}).get("content", "").strip()
    if "[" in txt: txt = txt[txt.find("["): txt.rfind("]") + 1]
    try: out = json.loads(txt)
    except ValueError:
        if len(texts) != 1: raise ValueError("回傳不是 JSON")
        out = [txt.strip().strip('[]"').strip()]   # 只翻一段時，模型有時直接回純文字
    if isinstance(out, str): out = [out]
    if isinstance(out, dict): out = next((v for v in out.values() if isinstance(v, list)), [])
    out = [next(iter(x.values()), "") if isinstance(x, dict) else x for x in out]
    if len(out) != len(texts): raise ValueError("段落數對不上")
    return [_to_tw(str(x).strip()) for x in out]

def local_llm_translate(texts, prefer=None):
    """依序試本機模型；回傳 (譯文, 引擎代號)，全部不能用就回傳 (None, None)。"""
    for eng, model in LOCAL_LLMS:
        if not llm_available(model): continue
        try:
            try: return llm_translate(model, texts), eng
            except ValueError: return [llm_translate(model, [t])[0] for t in texts], eng
        except EngineUnavailable as e:
            print(f"本機 {model} 無法使用，換下一個:", e, flush=True); _llm_blocked_until[model] = time.time() + 300
        except Exception as e:
            print(f"本機 {model} 這批失敗，換下一個:", e, flush=True)
    return None, None

def _batches(paras, max_chars, max_n):
    out, cur, size = [], [], 0
    for wi, text in paras:
        if cur and (size + len(text) > max_chars or len(cur) >= max_n): out.append(cur); cur, size = [], 0
        cur.append((wi, text)); size += len(text) + 2
    if cur: out.append(cur)
    return out

def translate_job(eid, paras):
    global _codex_blocked_until
    job = jobs["zh-" + eid]
    out, engines, done_n = {}, set(), [0]
    total = len(paras)

    def save(batch, zh, engine):
        for (wi, _), z in zip(batch, zh): out[str(wi)] = z
        engines.add(engine); done_n[0] += len(batch)
        job["progress"] = done_n[0] / total

    try:
        todo = list(paras)
        # 1) Codex CLI：每批約 30 段，同時跑 3 批
        errors = []
        if codex_available() and (not OLLAMA or time.time() > _codex_blocked_until):
            job["engine"] = "claude"
            def run(batch):
                global _codex_blocked_until
                if errors: return batch, None
                for attempt in range(2):
                    try: return batch, codex_translate([t for _, t in batch])
                    except EngineUnavailable as e:
                        errors.append(str(e))
                        print("Claude（轉接程式）無法使用:", e, flush=True)
                        _codex_blocked_until = time.time() + 120; return batch, None
                    except Exception as e:
                        if attempt: errors.append("Claude 回傳格式錯誤，請重新翻譯。")
                        print("Claude 這批失敗" + ("，重試" if attempt == 0 else "，改用下一個引擎") + ":", e, flush=True)
                return batch, None
            left = []
            with ThreadPoolExecutor(3) as ex:
                for batch, zh in ex.map(run, _batches(todo, 6000, 30)):
                    if zh: save(batch, zh, "claude")
                    else: left += batch
            todo = left
        # 2) 本機 Qwen4 → Gemma 4（Ollama）：每批約 12 段，依序跑
        left = []
        for batch in _batches(todo, 3000, 12):
            if OLLAMA: job["engine"] = "qwen"
            zh, eng = local_llm_translate([t for _, t in batch])
            if zh: save(batch, zh, eng)
            else: left += batch
        todo = left
        if todo:
            hint = "請確認 AI 功能或 Ollama 已啟動。" if OLLAMA else "請執行 codex_bridge.bat，再按重新翻譯。"
            raise RuntimeError(f"還有 {len(todo)} 段沒翻到。{errors[0] if errors else hint}")
        order = [e for e in ("claude", "qwen", "gemma") if e in engines]
        data = {"engine": "+".join(order), "paras": out}
        zh_save(eid, data)
        job.update(state="done", progress=1, engine=data["engine"])
    except Exception as e:
        job.update(state="error", msg=str(e))

# ---------------------------------------------------------------- 離線字典（ECDICT，app/build_dict.py 匯入）
DICT_DB = os.path.join(LIB, "dict.db")
_cc = None
_POS = {"n": "noun", "v": "verb", "vt": "verb", "vi": "verb", "a": "adjective", "adj": "adjective", "s": "adjective",
        "r": "adverb", "adv": "adverb", "prep": "preposition", "conj": "conjunction", "pron": "pronoun",
        "int": "interjection", "interj": "interjection", "num": "number", "art": "article", "aux": "verb", "abbr": "abbreviation"}
_POS_RE = re.compile(r"^(?:([a-z]{1,6})\.|([nvasr])\s)\s*")   # ECDICT 偶爾漏掉點（"s no longer in use"）

def _to_tw(t):
    global _cc
    if _cc is None:
        try:
            from opencc import OpenCC; _cc = OpenCC("s2twp")
        except Exception: _cc = False
    return _cc.convert(t) if _cc else t

def _dict_row(con, w):
    return con.execute("SELECT word, en, zh, lemma FROM dict WHERE word=?", (w,)).fetchone() if w else None

def _candidates(w):
    """可能的原形：字典的 exchange 欄位之外，再試常見字尾。"""
    out = [w]
    if w.endswith("'s"): out.append(w[:-2])
    if w.endswith("ies"): out.append(w[:-3] + "y")
    if w.endswith("ied"): out.append(w[:-3] + "y")
    for suf in ("es", "s", "ed", "d", "ing", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            b = w[:-len(suf)]; out.append(b)
            if suf in ("ed", "ing"):
                out.append(b + "e")
                if len(b) > 3 and b[-1] == b[-2]: out.append(b[:-1])
    return out

# ---------------------------------------------------------------- KK 音標（CMU 發音字典 → KK）
_KK_V = {"AA": "ɑ", "AE": "æ", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ", "EH": "ɛ", "EY": "e", "IH": "ɪ", "IY": "i",
         "OW": "o", "OY": "ɔɪ", "UH": "ʊ", "UW": "u"}
_KK_C = {"B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "F": "f", "G": "g", "HH": "h", "JH": "dʒ", "K": "k", "L": "l",
         "M": "m", "N": "n", "NG": "ŋ", "P": "p", "R": "r", "S": "s", "SH": "ʃ", "T": "t", "TH": "θ", "V": "v",
         "W": "w", "Y": "j", "Z": "z", "ZH": "ʒ"}
_ONSETS = {"pl", "pr", "bl", "br", "tr", "dr", "kl", "kr", "gl", "gr", "fl", "fr", "θr", "ʃr", "sp", "st", "sk", "sm",
           "sn", "sl", "sw", "spl", "spr", "str", "skr", "skw", "kw", "tw", "dw", "gw", "θw", "pj", "bj", "kj", "gj",
           "mj", "fj", "vj", "hj", "skj", "spj", "nj", "lj"}
_kk_cache = {}

def _arpa_kk(arpa):
    ph = arpa.split()
    units = []   # (kk, 是不是母音, 重音 0/1/2)
    for i, p in enumerate(ph):
        base, st = re.match(r"([A-Z]+)(\d?)", p).groups()
        st = int(st) if st else -1
        if st < 0: units.append([_KK_C.get(base, base.lower()), False, -1]); continue
        nxt = ph[i + 1] if i + 1 < len(ph) else ""
        after = ph[i + 2] if i + 2 < len(ph) else ""
        prv = ph[i - 1] if i else ""
        if (base == "AH" and st == 0 and nxt in ("L", "N") and prv and not re.search(r"\d", prv)
                and prv not in ("L", "N", "M", "NG", "R", "Y", "W") and (not after or not re.search(r"\d", after))):
            units.append(["ḷ" if nxt == "L" else "ṇ", True, 0]); units.append(["", False, -2]); continue   # 成音節 l/n
        if base == "AH": v = "ʌ" if st else "ə"
        elif base == "ER": v = "ɝ" if st else "ɚ"
        else: v = _KK_V.get(base, base.lower())
        units.append([v, True, st])
    units = [u for u in units if u[2] != -2 or u[0]]
    # 去掉成音節後面那個被吃掉的 L/N
    out, skip = [], False
    for i, u in enumerate(units):
        if u[2] == -2: continue
        out.append(u)
    units = []
    for i, u in enumerate(out):
        if i and out[i - 1][0] in ("ḷ", "ṇ") and not u[1] and u[0] in ("l", "n"): continue
        units.append(u)
    vowels = [i for i, u in enumerate(units) if u[1]]
    marks = {}
    if len(vowels) > 1:
        prev = -1
        for vi in vowels:
            st = units[vi][2]
            if st in (1, 2):
                cons = [units[k][0] for k in range(prev + 1, vi)]
                n = 0
                for k in range(len(cons), 0, -1):   # 往前找最長的合法字首子音群
                    cl = "".join(cons[len(cons) - k:])
                    if k == 1 and cons[-1] != "ŋ" or cl in _ONSETS: n = k; break
                if prev < 0: n = len(cons)
                marks[vi - n] = "ˋ" if st == 1 else "ˏ"
            prev = vi
    return "".join(marks.get(i, "") + u[0] for i, u in enumerate(units))

def kk_of(text):
    """單字或片語的 KK 音標（查不到回傳 None）。"""
    key = (text or "").strip().lower()
    if key in _kk_cache: return _kk_cache[key]
    words = re.findall(r"[a-z]+(?:['’][a-z]+)*", key.replace("’", "'"))
    res = None
    if words and os.path.exists(DICT_DB):
        try:
            con = sqlite3.connect(f"file:{DICT_DB}?mode=ro", uri=True)
            parts = []
            for w in words:
                r = con.execute("SELECT arpa FROM pron WHERE word=?", (w,)).fetchone()
                if not r: parts = None; break
                parts.append(_arpa_kk(r[0]))
            con.close()
            if parts: res = "/" + " ".join(parts) + "/"
        except sqlite3.Error:
            res = None
    _kk_cache[key] = res
    return res

def offline_define(word):
    """從離線字典查，查不到回傳 None。只取前兩個義項，簡轉繁（台灣用語）。"""
    if not os.path.exists(DICT_DB): return None
    w = re.sub(r"^[^\w']+|[^\w']+$", "", word.replace("\u2019", "'")).lower()
    if not w: return None
    con = sqlite3.connect(f"file:{DICT_DB}?mode=ro", uri=True)
    try:
        row = None
        parts = w.split()
        if len(parts) > 1:      # 片語：原樣查，再把第一個字換成原形（got off → get off）
            row = _dict_row(con, w)
            if not row:
                first = _dict_row(con, parts[0])
                for b in ([first[3]] if first and first[3] else []) + _candidates(parts[0])[1:]:
                    row = _dict_row(con, " ".join([b] + parts[1:]))
                    if row: break
        else:
            for c in _candidates(w):
                row = _dict_row(con, c)
                if row: break
            if row and row[3]:  # 變化形（rallied）改用原形（rally）的解釋
                row = _dict_row(con, row[3]) or row
        if not row or not (row[1] or row[2]): return None
        _, en, zh, _ = row
        pos = ""
        en_lines = [l for l in (en or "").split("\n") if l.strip()][:2]
        en_txt = []
        for l in en_lines:
            m = _POS_RE.match(l)
            if m and not pos: pos = _POS.get(m.group(1) or m.group(2), "")
            en_txt.append(_POS_RE.sub("", l).strip())
        zh_lines = [l for l in (zh or "").split("\n") if l.strip()]
        zh_lines = [l for l in zh_lines if not l.startswith("[")] or zh_lines
        zh_txt = []
        for l in zh_lines[:2]:
            m = _POS_RE.match(l)
            if m and not pos: pos = _POS.get(m.group(1) or m.group(2), "")
            t = re.sub(r"^\[[^\]]*\]\s*", "", _POS_RE.sub("", l)).strip()
            zh_txt.append(", ".join(re.split(r"\s*[,，；;]\s*", t)[:4]))      # 每個詞性最多 4 個意思
        zh_out = _to_tw("；".join(t for t in zh_txt if t)).replace(", ", "、").replace(",", "、")
        return {"pos": pos, "en": "; ".join(t for t in en_txt if t), "zh": zh_out, "engine": "ecdict"}
    finally:
        con.close()

# ---------------------------------------------------------------- 單字本 / 標記句子
class Store:
    """SQLite 表格的薄包裝；對外仍是 dict（vocab 的 wi_end → wiEnd、def 存成 JSON 字串）。"""
    def __init__(self, table, cols):
        self.table, self.cols = table, cols   # cols：(欄位, 對外的鍵)

    def _row(self, r):
        d = {key: r[col] for col, key in self.cols}
        if "def" in d: d["def"] = json.loads(d["def"]) if d["def"] else None
        if d.get("wiEnd") is None: d.pop("wiEnd", None)
        return d

    def load(self):
        with db() as con:
            rows = [self._row(r) for r in con.execute(f"SELECT * FROM {self.table} ORDER BY added DESC")]
        if self.table == "vocab":   # KK 音標：CMU 字典優先，查不到用 Codex 給的
            for v in rows: v["kk"] = kk_of(v["word"]) or (v.get("def") or {}).get("kk") or ""
        return rows

    def add(self, e):
        if not e.get("ep") or e.get("wi") is None: raise ValueError("缺少 ep 或 wi")
        item = {key: e.get(key) for _, key in self.cols if key not in ("id", "added", "def")}
        item["id"] = f'{e["ep"]}-{int(e["wi"])}' + (f'-{int(e["wiEnd"])}' if e.get("wiEnd") is not None else "")
        item["added"] = datetime.now(timezone.utc).isoformat()
        item["def"] = None
        cols = [c for c, k in self.cols if k in item]
        with db() as con:
            con.execute(f"INSERT OR REPLACE INTO {self.table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [item[k] for c, k in self.cols if k in item])
        if self.table != "vocab": item.pop("def", None)
        elif item.get("word"):
            _upgraded.discard(item["id"])   # 刪掉再收藏的，也要重新讓 Codex 升級
            try:                    # 先用離線字典立刻給解釋，Codex 之後在背景看原句升級
                d = offline_define(item["word"])
                if d: self.update(item["id"], **{"def": d}); item["def"] = d
            except Exception as e:
                print("離線字典查詢失敗:", e, flush=True)
        if self.table == "vocab": item["kk"] = kk_of(item["word"]) or ""
        return item

    def delete(self, iid):
        with db() as con: con.execute(f"DELETE FROM {self.table} WHERE id=?", (iid,))

    def update(self, iid, **fields):
        m = {k: c for c, k in self.cols}
        sets, vals = [], []
        for k, v in fields.items():
            sets.append(f"{m[k]}=?"); vals.append(json.dumps(v, ensure_ascii=False) if k == "def" else v)
        with db() as con: con.execute(f"UPDATE {self.table} SET {','.join(sets)} WHERE id=?", vals + [iid])

STORES = {
    "vocab": Store("vocab", [("id", "id"), ("ep", "ep"), ("title", "title"), ("word", "word"), ("sentence", "sentence"),
                             ("t", "t"), ("wi", "wi"), ("wi_end", "wiEnd"), ("def", "def"), ("added", "added")]),
    "marks": Store("marks", [("id", "id"), ("ep", "ep"), ("title", "title"), ("text", "text"), ("zh", "zh"),
                             ("t", "t"), ("wi", "wi"), ("added", "added")]),
}

# ---------------------------------------------------------------- 單字自動查義（英文解釋為主，中文為輔）
# 順序：Codex CLI（看上下文）→ 免費字典 API（英文）＋ 本機 Qwen / Gemma（中文）
_define_wake = threading.Event()
_define_fail = {}    # id -> 失敗次數（避免一直重試）
_upgraded = set()    # 已嘗試用 Codex 升級過的 id

def codex_define(items):
    payload = [{"word": v["word"], "sentence": v.get("sentence") or ""} for v in items]
    out = codex_run("define", payload, 300)
    def ex(o):
        return [{"en": str(x.get("en", "")), "zh": str(x.get("zh", ""))} for x in (o.get("ex") or []) if isinstance(x, dict) and x.get("en")][:3]
    return [{"pos": str(o.get("pos", "")), "en": str(o.get("en", "")), "zh": str(o.get("zh", "")), "ex": ex(o),
             "kk": str(o.get("kk", ""))[:80], "engine": "claude"} for o in out]

def dict_define(word):
    try:
        url = "https://api.dictionaryapi.dev/api/v2/entries/en/" + urllib.parse.quote(word.lower())
        d = json.loads(http_get(url, timeout=15))
        m = d[0]["meanings"][0]
        return m.get("partOfSpeech", ""), m["definitions"][0]["definition"]
    except Exception:
        return "", ""

def fallback_define(item):
    pos, en = dict_define(item["word"])
    zh, eng = "", []
    if en: eng.append("dictionary")
    z, e2 = local_llm_translate([item["word"]])
    if z: zh = z[0].rstrip("。"); eng.append(e2)
    return {"pos": pos, "en": en, "zh": zh, "engine": "+".join(eng)}

def define_worker():
    global _codex_blocked_until
    vocab = STORES["vocab"]
    while True:
        _define_wake.wait(timeout=600); _define_wake.clear()
        while True:
            codex_ok = time.time() > _codex_blocked_until and codex_available()
            # 沒解釋的先查；Codex 能用時，也把備援查的、或還沒有例句的解釋升級（每筆只試一次）
            todo = [v for v in vocab.load() if _define_fail.get(v["id"], 0) < 2 and
                    (not v.get("def") or (codex_ok and v["id"] not in _upgraded and
                     (v["def"].get("engine") not in ("codex", "claude") or not v["def"].get("ex")
                      or (not v["def"].get("kk") and not kk_of(v["word"])))))][:20]   # 舊的沒有例句、或字典查不到音標的也補
            for v in todo:
                if v.get("def"): _upgraded.add(v["id"])
            if not todo: break
            defs = None
            if time.time() > _codex_blocked_until and codex_available():
                try: defs = codex_define(todo)
                except EngineUnavailable as e:
                    print("Claude 無法使用，保留字典解釋:", e, flush=True); _codex_blocked_until = time.time() + 120
                except Exception as e:
                    print("Claude 查義失敗:", e, flush=True)
            for v, d in zip(todo, defs or [None] * len(todo)):
                if not d and v.get("def"): continue        # 升級失敗：保留原本的解釋
                try:
                    vocab.update(v["id"], **{"def": d or fallback_define(v)})
                except Exception as e:
                    print("查義失敗:", v["word"], e, flush=True); _define_fail[v["id"]] = _define_fail.get(v["id"], 0) + 1


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)): body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str): body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_audio(self, name):
        """本機音檔，支援 Range（拖曳進度條、跳段需要）。"""
        path = media_path(name)
        if not os.path.isfile(path): return self._send(404, {"error": "找不到音檔"})
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1): start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else size - 1
            else: start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", AUDIO_EXT.get(os.path.splitext(name)[1].lower(), "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start); left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 16, left))
                    if not chunk: break
                    self.wfile.write(chunk); left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        try:
            m = re.fullmatch(r"/audio/([0-9a-f]{12}\.[a-z0-9]{2,5})", u.path)
            if m: return self._send_audio(m.group(1))
            if u.path == "/":
                return self._send(200, open(os.path.join(APP, "home.html"), encoding="utf-8").read(), "text/html; charset=utf-8")
            if u.path in ("/study.css", "/study.js", "/grammar.js", "/captions.js", "/i18n.js", "/i18n.en.js", "/pager.js", "/library.js", "/library.css",
                          "/episodes.js", "/episodes.css", "/missions.css", "/missions.js", "/adventure.js", "/adventure.css", "/channel_cache.js", "/train.svg",
                          "/detective.js", "/detective.css", "/night_train.svg", "/suspects.svg"):
                typ = "text/css" if u.path.endswith(".css") else "text/javascript"
                if u.path.endswith(".svg"): typ = "image/svg+xml"
                with open(os.path.join(APP,u.path[1:]),encoding="utf-8") as f:
                    return self._send(200, f.read(), typ + "; charset=utf-8")
            if u.path == "/search":
                with open(os.path.join(APP, "search.html"), encoding="utf-8") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/transcripts/search":   # /api/search 是首頁用名稱找節目
                try: return self._send(200, search_request(q.get("q", [""])[0], q.get("mode", [""])[0]))
                except ValueError as e: return self._send(400, {"error": str(e)})
            if u.path == "/api/study": return self._send(200,study_home())
            if u.path == "/api/adventures": return self._send(200, stories.home())
            m = re.fullmatch(r"/api/adventures/(\d{1,9})", u.path)
            if m:
                story = stories.get(int(m.group(1)))
                return self._send(200, story) if story else self._send(404, {"error": "找不到這個故事。"})
            if u.path == "/api/missions": return self._send(200, missions.catalog())
            m = re.fullmatch(r"/api/exercises/([a-f0-9]{12})",u.path)
            if m:
                try: return self._send(200,exercises(m.group(1)))
                except FileNotFoundError: return self._send(404,{"error":"找不到這份逐字稿。"})
            m = re.fullmatch(r"/api/word/([a-z]{5})",u.path)
            if m:
                w = m.group(1)
                return self._send(200,{"valid":not os.path.exists(DICT_DB) or bool(offline_define(w) or kk_of(w))})
            refresh = q.get("refresh") == ["1"]
            if u.path == "/api/today":
                try:
                    return self._send(200, today_channels(q.get("ids", [""])[0], refresh=refresh))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/new":
                days = max(1, min(7, int(q.get("days", ["1"])[0])))
                src = q.get("src", [DEFAULT_SRC])[0]
                try:
                    return self._send(200, list_new(days, src, refresh=refresh))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/shows":
                try:
                    return self._send(200, cached_shows(q.get("src", [DEFAULT_SRC])[0], refresh=refresh))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            m = re.fullmatch(r"/api/show/(\d{1,12})", u.path)
            if m:
                try:
                    return self._send(200, show_episodes(int(m.group(1)), refresh=refresh))
                except ValueError as e:
                    return self._send(404, {"error": str(e)})
            if u.path == "/api/sources":
                return self._send(200, {"sources": sources(), "default": DEFAULT_SRC, "mine": MINE})
            if u.path == "/api/search":
                term = q.get("q", [""])[0].strip()
                if not 1 < len(term) <= 80:
                    return self._send(400, {"error": "請輸入 2 到 80 個字。"})
                try:
                    return self._send(200, {"shows": search_shows(term)})
                except Exception:
                    return self._send(502, {"error": "搜尋沒有回應，請稍後再試。"})
            if u.path in ("/api/vocab", "/api/marks"):
                return self._send(200, STORES[u.path[5:]].load())
            m = re.fullmatch(r"/api/zh/([0-9a-f]{12})", u.path)
            if m:
                d = zh_get(m.group(1))
                if not d: return self._send(404, {"error": "尚未翻譯"})
                return self._send(200, d)
            if u.path == "/vocab":   # 舊網址：複習本已併進首頁分頁
                self.send_response(302); self.send_header("Location", "/#review"); self.end_headers(); return
            if u.path == "/api/tts":
                try: data = tts_mp3(q.get("q", [""])[0])
                except Exception as e: return self._send(502, {"error": str(e)})
                self.send_response(200); self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "max-age=2592000")
                self.end_headers(); self.wfile.write(data); return
            if u.path == "/api/review":
                return self._send(200, review_data())
            if u.path == "/api/library":
                return self._send(200, library_list())
            if u.path == "/api/transcriptions":
                return self._send(200, transcription_jobs())
            m = re.fullmatch(r"/api/brief/([0-9a-f]{12})", u.path)
            if m:
                found = brief_status(m.group(1))
                return self._send(200, found) if found else self._send(404, {"error": "找不到這一集，請重新整理清單。"})
            m = re.fullmatch(r"/api/playback/([0-9a-f]{12})", u.path)
            if m:
                try:
                    with open(transcript_path(m.group(1)), encoding="utf-8") as f:
                        doc = json.load(f)
                except FileNotFoundError:
                    if early := early_audio(m.group(1)):   # 還在轉錄：先聽，暫時沒有字幕
                        return self._send(200, {"audio": early, "segments": []})
                    return self._send(404, {"error": "找不到逐字稿，請重新整理清單。"})
                audio = audio_url(doc)
                if not audio:
                    return self._send(404, {"error": "找不到音檔。"})
                return self._send(200, {"audio":audio, "segments":doc["segments"]})
            if u.path == "/api/novels":
                return self._send(200, [{"book": b, "title": BOOKS.get(b, (b.title(),))[0], "chapters": len(novel_chapters(b))}
                                        for b in novel_books()])
            m = re.fullmatch(r"/api/novel/([a-z0-9_]{1,40})", u.path)
            if m:
                return self._send(200, {"book": m.group(1), "title": BOOKS.get(m.group(1), (m.group(1).title(),))[0],
                                        "chapters": novel_list(m.group(1))})
            m = re.fullmatch(r"/novel/([a-z0-9_]{1,40})/(\d{1,5})", u.path)
            if m:
                book, n = m.group(1), int(m.group(2))
                if n not in novel_chapters(book): return self._send(404, "沒有這一章", "text/plain; charset=utf-8")
                eid = novel_eid(book, n)
                if q.get("listen") and os.path.exists(os.path.join(LIB, eid + ".json")):   # 從跟讀頁按下一章：轉好了就留在跟讀模式
                    self.send_response(302); self.send_header("Location", "/ep/" + eid); self.end_headers(); return
                return self._send(200, render_reader(eid, read=True), "text/html; charset=utf-8")
            if u.path == "/api/episodes":
                try: ids = episode_ids(q.get("ids", [""])[0].split(","))
                except ValueError as e: return self._send(400, {"error":str(e)})
                return self._send(200, {eid:episode_status(eid) for eid in ids})
            if u.path == "/api/status":
                return self._send(200, {i: jobs.get(i, {}) for i in q.get("id", [""])[0].split(",") if i})
            m = re.fullmatch(r"/ep/([0-9a-f]{12})", u.path)
            if m:
                page = render_reader(m.group(1))
                nv = None if page else novel_lookup(m.group(1))
                if nv:   # 小說還沒轉語音：開閱讀模式
                    self.send_response(302); self.send_header("Location", f"/novel/{nv[0]}/{nv[1]}"); self.end_headers(); return
                return self._send(200, page, "text/html; charset=utf-8") if page else self._send(404, "not found", "text/plain")
            self._send(404, "not found", "text/plain")
        except Exception as e:
            self._send(500, {"error": str(e)})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_DELETE(self):
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/(vocab|marks)/([0-9a-f]{12}-\d+(?:-\d+)?)", path)
        if m:
            STORES[m.group(1)].delete(m.group(2)); return self._send(200, {"ok": True})
        # 刪集數和取消擷取都是收不回來的，只接受從本機頁面送出的請求
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            return self._send(403, {"error": "請從本機頁面操作。"})
        m = re.fullmatch(r"/api/transcription/([0-9a-f]{12})", path)
        if m:
            return self._send(200, {"ok": True}) if cancel_transcription(m.group(1)) \
                else self._send(404, {"error": "這個工作已經結束了。"})
        m = re.fullmatch(r"/api/episode/([0-9a-f]{12})", path)
        if m:
            try: return self._send(200, delete_episode(m.group(1)))
            except ValueError as e: return self._send(400, {"error": str(e)})
            except OSError as e: return self._send(500, {"error": f"刪除失敗：{e}"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/captions":
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers.get("Host", ""):
                return self._send(403, {"error": "請從本機跟讀頁操作桌面字幕。"})
            try:
                if self.headers.get_content_type() != "application/json" or not 0 < int(self.headers.get("Content-Length") or 0) <= 4096:
                    raise ValueError("桌面字幕請求格式錯誤。")
                cmd = desktop_captions.check_request(self._body())
                return self._send(200, bridge_post("/captions", cmd, 14 if cmd["op"] == "wait" else 5))
            except EngineUnavailable as e: return self._send(503, {"error": str(e)})
            except ValueError as e: return self._send(400, {"error": str(e)})
        if path == "/api/my-shows":
            try:
                if self.headers.get_content_type() != "application/json" or not 0 < int(self.headers.get("Content-Length") or 0) <= 256:
                    raise ValueError("請求格式錯誤。")
                body = self._body()
                cid, keep = body["id"], body["keep"]
                # Apple 的節目編號是正整數；keep 為假就是移除。
                if type(cid) is not int or not 0 < cid < 10 ** 12 or type(keep) is not bool:
                    raise ValueError("請求格式錯誤。")
                return self._send(200, {"ids": keep_show(cid, keep)})
            except (ValueError, KeyError, TypeError) as e:
                return self._send(400, {"error": str(e) or "請求格式錯誤。"})
        if path == "/api/episodes":
            try:
                if self.headers.get_content_type() != "application/json" or not 0 < int(self.headers.get("Content-Length") or 0) <= 2048:
                    raise ValueError("請求格式錯誤。")
                body = self._body()
                ids = episode_ids(body["ids"])
                analyze = body.get("analyze", False)
                if type(analyze) is not bool:
                    raise ValueError("分析選項格式錯誤。")
                if any(eid not in _known and eid not in _transcription_sources
                       and not os.path.isfile(transcript_path(eid)) for eid in ids):
                    raise ValueError("節目清單已過期，請重新整理。")
                return self._send(200, {eid:prepare_episode(eid, analyze) for eid in ids})
            except (KeyError, TypeError, ValueError) as e:
                return self._send(400, {"error":str(e)})
        m = re.fullmatch(r"/api/brief/([0-9a-f]{12})", path)
        if m:
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers.get("Host", ""):
                return self._send(403, {"error": "請從本機頁面操作。"})
            if not os.path.isfile(transcript_path(m.group(1))):
                return self._send(400, {"error": "音檔轉成文字後才能寫摘要。"})
            return self._send(200, briefs.request(m.group(1)))
        m = re.fullmatch(r"/api/gaps/([0-9a-f]{12})", path)
        if m:
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers.get("Host", ""):
                return self._send(403, {"error": "請從本機頁面操作。"})
            try: return self._send(200, request_gap_fill(m.group(1)))
            except ValueError as e: return self._send(400, {"error": str(e)})
        if path == "/api/mission":
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers.get("Host", ""):
                return self._send(403, {"error": "請從本機遊戲室開啟對話任務。"})
            try:
                if self.headers.get_content_type() != "application/json" or not 0 < int(self.headers.get("Content-Length", 0)) <= 65536:
                    raise ValueError("對話內容格式錯誤。")
                data = self._body()
                result = missions.turn(data, codex_run)
                # 不保存對話，只將每關的結果計入今日學習。等 AI 回覆後才開啟寫入交易。
                with db() as con:
                    study.record_attempt(con, "mission", data["id"], result["complete"], 100 if result["complete"] else 0)
                return self._send(200, result)
            except EngineUnavailable as e:
                return self._send(503, {"error": str(e)})
            except RuntimeError:
                return self._send(502, {"error": "AI 回覆不完整，請再送出一次。"})
            except (KeyError, TypeError, ValueError) as e:
                return self._send(400, {"error": str(e) if isinstance(e, ValueError) else "對話內容格式錯誤。"})
        if path in ("/api/adventures", "/api/adventures/finish", "/api/adventures/word"):
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers.get("Host", ""):
                return self._send(403, {"error": "請從本機遊戲室開啟單字冒險。"})
            try:
                if self.headers.get_content_type() != "application/json" or not 0 < int(self.headers.get("Content-Length") or 0) <= 4096:
                    raise ValueError("故事設定格式錯誤。")
                run = {"/api/adventures/finish": stories.finish, "/api/adventures/word": stories.set_word}.get(path, stories.request)
                return self._send(200, run(self._body()))
            except ValueError as e: return self._send(400, {"error": str(e)})
        if path in ("/api/grade","/api/activity","/api/grammar","/api/transcripts/answer"):
            if self.headers.get_content_type() != "application/json" or int(self.headers.get("Content-Length") or 0)>12000:
                return self._send(400,{"error":"請求格式錯誤。"})
            try:
                data = self._body()
                if not isinstance(data,dict): raise ValueError("請求格式錯誤。")
                if path == "/api/transcripts/answer":
                    result = answer_request(data["question"])
                elif path == "/api/grammar":
                    result = study.grammar(db,data["sentence"],codex_run)
                else:
                    with db() as con:
                        result = study.grade_card(con,data) if path=="/api/grade" else study.activity(con,data)
                return self._send(200,result)
            except EngineUnavailable as e: return self._send(503,{"error":str(e)})
            except (TypeError,KeyError,ValueError) as e: return self._send(400,{"error":str(e)})
        if urlparse(self.path).path in ("/api/vocab", "/api/marks"):
            try:
                kind = urlparse(self.path).path[5:]
                item = STORES[kind].add(anchor_word_index(self._body(), "sentence" if kind == "vocab" else "text"))
                _define_wake.set()
                return self._send(200, item)
            except Exception as e: return self._send(400, {"error": str(e)})
        m = re.fullmatch(r"/api/progress/([0-9a-f]{12})", urlparse(self.path).path)
        if m:
            try:
                pos = float(self._body().get("pos"))
                if not (0 <= pos < 86400): raise ValueError
            except Exception:
                return self._send(400, {"error": "格式錯誤"})
            progress_set(m.group(1), pos)
            return self._send(200, {"ok": True})
        m = re.fullmatch(r"/api/novel/([a-z0-9_]{1,40})/(\d{1,5})/tts", urlparse(self.path).path)
        if m:   # 你按「轉成語音」才開始
            try: return self._send(200, novel_request(m.group(1), int(m.group(2))))
            except ValueError as e: return self._send(404, {"error": str(e)})
        m = re.fullmatch(r"/api/translate/([0-9a-f]{12})", urlparse(self.path).path)
        if m:
            eid, key = m.group(1), "zh-" + m.group(1)
            if jobs.get(key, {}).get("state") in ("queued", "running"): return self._send(200, jobs[key])
            try:
                paras = [(int(wi), str(t)) for wi, t in self._body().get("paras", [])]
            except Exception:
                return self._send(400, {"error": "格式錯誤"})
            if not paras: return self._send(400, {"error": "沒有段落"})
            jobs[key] = {"state": "running", "progress": 0}
            threading.Thread(target=translate_job, args=(eid, paras), daemon=True).start()
            return self._send(200, jobs[key])
        m = re.fullmatch(r"/api/process/([0-9a-f]{12})", urlparse(self.path).path)
        if not m: return self._send(404, {"error": "not found"})
        eid = m.group(1)
        try: return self._send(200, prepare_episode(eid))
        except ValueError as e: return self._send(400, {"error":str(e)})

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8770
    db_init()
    threading.Thread(target=define_worker, daemon=True).start()
    threading.Thread(target=novel_worker, daemon=True).start()
    _define_wake.set()   # 啟動時補查還沒有解釋的字
    host = os.environ.get("HOST", "127.0.0.1")   # Docker 內設為 0.0.0.0
    print(f"Podcast 跟讀已啟動： http://127.0.0.1:{port}   （關閉此視窗即停止）", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()

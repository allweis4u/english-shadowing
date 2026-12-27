"""每日複習、練習成績和學習日曆。以台灣日期分日，播放位置另外儲存。"""
import json
import re
from datetime import datetime, timedelta, timezone

TAIWAN = timezone(timedelta(hours=8))
INTERVALS = (1, 2, 3, 7, 14, 30, 60, 120)
MODES = ("listen", "cloze", "order", "letters")


def today():
    return datetime.now(TAIWAN).date()


def init(con):
    con.executescript("""
        CREATE TABLE IF NOT EXISTS cards (
            kind TEXT, id TEXT, stage INTEGER NOT NULL, due TEXT NOT NULL,
            PRIMARY KEY(kind,id));
        CREATE TABLE IF NOT EXISTS study_days (
            day TEXT PRIMARY KEY, seconds REAL DEFAULT 0, reviews INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS attempts (
            day TEXT, mode TEXT, question TEXT, correct INTEGER, points INTEGER,
            PRIMARY KEY(day,mode,question));
        CREATE TABLE IF NOT EXISTS grammar (
            sentence TEXT PRIMARY KEY, result TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS forget_vocab AFTER DELETE ON vocab BEGIN
            DELETE FROM cards WHERE kind='vocab' AND id=OLD.id;
        END;
        CREATE TRIGGER IF NOT EXISTS forget_mark AFTER DELETE ON marks BEGIN
            DELETE FROM cards WHERE kind='marks' AND id=OLD.id;
        END;
    """)


def queue(con, day):
    # 先複習逾期項目，再依加入順序引入新卡。
    return [dict(row) for row in con.execute("""
        SELECT saved.kind,saved.id,COALESCE(cards.stage,-1) AS stage
        FROM (SELECT 'vocab' kind,id,added FROM vocab UNION ALL SELECT 'marks',id,added FROM marks) saved
        LEFT JOIN cards USING(kind,id)
        WHERE due IS NULL OR due<=?
        ORDER BY due IS NULL,due,added,saved.kind,saved.id
        """, (day.isoformat(),))]


def next_stage(stage, grade):
    if grade == "again": return 0
    if grade == "hard": return max(1, stage - 1)
    if grade == "good": return min(len(INTERVALS) - 1, max(2, stage + 1))
    raise ValueError("請選擇熟悉程度。")


def grade_card(con, data):
    day = today()
    if data.get("day") != day.isoformat(): raise ValueError("已換日，請重新載入。")
    con.execute("BEGIN IMMEDIATE")
    card = next((x for x in queue(con, day) if x["id"] == data["id"] and x["kind"] == data["kind"]), None)
    if not card: raise ValueError("已複習或已移除，請重新載入。")
    stage = next_stage(card["stage"], data["grade"])
    due = (day + timedelta(days=INTERVALS[stage])).isoformat()
    con.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?)", (card["kind"],card["id"],stage,due))
    con.execute("""INSERT INTO study_days(day,reviews) VALUES(?,1)
                   ON CONFLICT(day) DO UPDATE SET reviews=reviews+1""", (day.isoformat(),))
    return {"due": due}


def activity(con, data):
    if "seconds" in data:
        seconds = float(data["seconds"])
        if not 0 < seconds <= 120: raise ValueError("時間不正確。")
        con.execute("""INSERT INTO study_days(day,seconds) VALUES(?,?)
                    ON CONFLICT(day) DO UPDATE SET seconds=seconds+excluded.seconds""", (today().isoformat(),seconds))
        return {"ok": True}
    mode, key = data["mode"], data["question"]
    pattern = r"[a-z]{5}" if mode == "letters" else r"[a-f0-9]{12}:\d{1,7}"
    if mode not in MODES or not re.fullmatch(pattern, key) or type(data["correct"]) is not bool:
        raise ValueError("題目格式錯誤。")
    points = int(data["points"]) if data["correct"] else 0
    if not 0 <= points <= 100: raise ValueError("分數不正確。")
    record_attempt(con, mode, key, data["correct"], points)
    return {"ok": True}


def record_attempt(con, mode, key, correct, points):
    # 同一天重玩同題只計一次，答對可消除錯題。
    con.execute("""INSERT INTO attempts VALUES(?,?,?,?,?) ON CONFLICT(day,mode,question)
                   DO UPDATE SET correct=max(correct,excluded.correct),points=max(points,excluded.points)""",
                (today().isoformat(), mode, key, correct, points))


def summary(con):
    now = today()
    day = now.isoformat()
    history = {r["day"]:dict(r) for r in con.execute("SELECT * FROM study_days")}
    for row in con.execute("""SELECT day,count(*) played,sum(points) score FROM attempts
                              GROUP BY day"""):
        history.setdefault(row["day"], {}).update(dict(row))
    cursor = now if day in history else now - timedelta(days=1)
    streak = 0
    while cursor.isoformat() in history:
        streak += 1
        cursor -= timedelta(days=1)
    modes = {r["mode"]:dict(r) for r in con.execute("""
        SELECT mode,count(*) total,sum(correct) correct,sum(points) points
        FROM attempts WHERE day=? GROUP BY mode""", (day,))}
    due = queue(con, now)
    for card in due[:10]:
        card["intervals"] = [INTERVALS[next_stage(card["stage"], g)] for g in ("again","hard","good")]
    saved = con.execute("SELECT (SELECT count(*) FROM vocab)+(SELECT count(*) FROM marks)").fetchone()[0]
    completed = [r[0] for r in con.execute("SELECT DISTINCT question FROM attempts WHERE mode='mission' AND correct=1")]
    return {"day":day, "history":history, "streak":streak, "modes":modes, "missions":completed, "due":len(due),
            "cards":due[:10], "saved":saved, "next":con.execute("SELECT min(due) FROM cards WHERE due>?", (day,)).fetchone()[0]}


def grammar(db, sentence, run):
    if not isinstance(sentence,str) or not 1 <= len(sentence.strip()) <= 1500:
        raise ValueError("請選擇一個不超過 1500 字元的句子。")
    sentence = " ".join(sentence.split())
    with db() as con:
        row = con.execute("SELECT result FROM grammar WHERE sentence=?", (sentence,)).fetchone()
    if row: return json.loads(row[0])
    result = run("grammar", [sentence], 180)[0]
    if not isinstance(result,dict) or not all(isinstance(result.get(k),str) and result[k].strip()
            for k in ("translation","structure","pattern","tip","example","example_zh")):
        raise ValueError("解析不完整，請再試一次。")
    with db() as con:
        con.execute("INSERT OR REPLACE INTO grammar VALUES(?,?)", (sentence,json.dumps(result,ensure_ascii=False)))
    return result

"""把 CMU 發音字典（cmusphinx/cmudict，BSD 授權）匯入 library/dict.db 的 pron 表。

用法：python app/build_pron.py [library/dict-src/cmudict.dict]
每個字只留第一個發音（ARPAbet，例如 cubicle → K Y UW1 B IH0 K AH0 L），顯示時再轉成 KK 音標。
"""
import os, re, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.environ.get("LIB") or os.path.join(os.path.dirname(HERE), "library")
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(LIB, "dict-src", "cmudict.dict")

rows = {}
with open(src, encoding="utf-8") as f:
    for line in f:
        line = line.split("#", 1)[0].strip()
        if not line: continue
        word, _, arpa = line.partition(" ")
        word = re.sub(r"\(\d+\)$", "", word).lower()
        if word not in rows: rows[word] = arpa.strip()

con = sqlite3.connect(os.path.join(LIB, "dict.db"))
con.execute("DROP TABLE IF EXISTS pron")
con.execute("CREATE TABLE pron (word TEXT PRIMARY KEY COLLATE NOCASE, arpa TEXT)")
con.executemany("INSERT INTO pron VALUES (?,?)", rows.items())
con.commit(); con.execute("VACUUM"); con.close()
print(f"pron：{len(rows)} 個字")

"""把 ECDICT（https://github.com/skywind3000/ECDICT ，MIT 授權）的 ecdict.csv 匯入 library/dict.db。

用法：python app/build_dict.py [ecdict.csv 路徑]
簡轉繁在查詢時才做（server.py），這裡只存原始資料。
"""
import csv, os, re, sqlite3, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "library", "dict-src", "ecdict.csv")
DST = os.path.join(ROOT, "library", "dict.db")


def main():
    t = time.time()
    tmp = DST + ".building"
    if os.path.exists(tmp): os.remove(tmp)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE dict(word TEXT PRIMARY KEY COLLATE NOCASE, phonetic TEXT, en TEXT, zh TEXT, lemma TEXT, frq INTEGER)")
    csv.field_size_limit(10 ** 7)
    rows, n = [], 0
    with open(SRC, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            zh = (r["translation"] or "").replace("\\n", "\n").strip()
            en = (r["definition"] or "").replace("\\n", "\n").strip()
            if not zh and not en: continue
            m = re.search(r"(?:^|/)0:([^/]+)", r["exchange"] or "")   # 0: 是原形
            frq = int(r["frq"] or 0) or int(r["bnc"] or 0) or 10 ** 6
            rows.append((r["word"].strip(), r["phonetic"], en, zh, m.group(1) if m else "", frq))
            if len(rows) >= 50000:
                con.executemany("INSERT OR IGNORE INTO dict VALUES (?,?,?,?,?,?)", rows); n += len(rows); rows = []
    con.executemany("INSERT OR IGNORE INTO dict VALUES (?,?,?,?,?,?)", rows); n += len(rows)
    con.commit(); con.execute("VACUUM"); con.close()
    os.replace(tmp, DST)
    print(f"匯入 {n} 筆 → {DST}（{os.path.getsize(DST) / 2**20:.0f} MB，{time.time() - t:.0f} 秒）")


if __name__ == "__main__":
    main()

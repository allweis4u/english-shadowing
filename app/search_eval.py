"""檢索評測：同一批題目，比較幾種搜尋方式找不找得到答案所在的段落。

    .venv\\Scripts\\python app\\search_eval.py             印出比較表
    .venv\\Scripts\\python app\\search_eval.py --misses    另外列出每種方式沒找到的題目
    .venv\\Scripts\\python app\\search_eval.py --new       改用沒拿來調整過的那 40 題

題目在 evals/search_questions.json，答案記的是「哪一集的第幾秒到第幾秒」，不是段落編號，
所以改了切法之後同一批題目還能用。
"""
import json
import os
import sys
import time

if __package__:
    from . import search
else:
    import search

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 換句話說和直接講出人名的分開算：混在一起的話，比例怎麼配就決定了哪一種搜尋會贏。
GROUPS = (("全部", {}), ("英文，換句話說", {"kind": "paraphrase", "lang": "en"}), ("中文，換句話說", {"kind": "paraphrase", "lang": "zh"}),
          ("有人名或專有名詞", {"kind": "names"}))
QUESTIONS = os.path.join(ROOT, "evals", "search_questions.json")
NEW = os.path.join(ROOT, "evals", "search_questions_new.json")   # 只用來驗證，不要照它的結果改做法


def relevant(hit, answers):
    """重疊達到較短那一方的一半才算找到，只沾到一點邊不算。"""
    for a in answers:
        if hit["ep"] == a["ep"]:
            shared = min(hit["end"], a["end"]) - max(hit["start"], a["start"])
            if shared >= 0.5 * min(hit["end"] - hit["start"], a["end"] - a["start"]):
                return True
    return False


def first_place(hits, answers):
    """第一個對的排第幾名（從 1 開始），前十名都沒有就是 0。"""
    return next((n for n, hit in enumerate(hits[:10], 1) if relevant(hit, answers)), 0)


def summary(places):
    total = len(places) or 1
    return {"count": len(places), "top1": sum(p == 1 for p in places), "top5": sum(0 < p <= 5 for p in places),
            "mrr": sum(1 / p for p in places if p) / total}


def run(index, questions, modes):
    out = {}
    for mode in modes:
        began = time.perf_counter()
        places = [first_place(index.search(q["question"], mode), q["answers"]) for q in questions]
        out[mode] = {"places": places, "ms": (time.perf_counter() - began) * 1000 / len(questions)}
    return out


def table(questions, results):
    names = {"keyword": "關鍵字（BM25）", "vector": "向量", "hybrid": "混合（RRF）", "rerank": "混合後重新排序"}
    lines = ["| 搜尋方式 | 題目 | 第一名就對 | 前五名有 | MRR@10 | 每題毫秒 |", "|---|---|---|---|---|---|"]
    for mode, result in results.items():
        for label, want in GROUPS:
            s = summary([p for p, q in zip(result["places"], questions) if want.items() <= q.items()])
            lines.append(f"| {names[mode]} | {label} | {s['top1']}/{s['count']} | {s['top5']}/{s['count']} | {s['mrr']:.2f} | "
                         f"{format(result['ms'], '.0f') if not want else ''} |")
    return "\n".join(lines)


def main(argv):
    with open(NEW if "--new" in argv else QUESTIONS, encoding="utf-8") as f:
        questions = json.load(f)
    index = search.Index(os.path.join(ROOT, "library"), embed=search.load_model(ROOT),
                         rerank=search.load_reranker(ROOT))
    index.refresh()
    index.embed_missing()
    with index.db() as con:
        have = {r[0] for r in con.execute("SELECT ep FROM episodes")}
    usable = [q for q in questions if all(a["ep"] in have for a in q["answers"])]
    if not usable:
        return print("這台電腦上沒有題目用到的逐字稿")
    if len(usable) < len(questions):
        print(f"略過 {len(questions) - len(usable)} 題：逐字稿已經不在了\n")
    results = run(index, usable, index.modes())
    print(f"{len(have)} 份逐字稿，{index.progress()[1]} 段，{len(usable)} 題\n")
    print(table(usable, results))
    if not index.embed:
        print(f"\n沒有向量模型（{search.model_folder(ROOT)}），只跑了關鍵字。")
    elif not index.rerank:
        print(f"\n沒有重新排序模型（{search.model_folder(ROOT, search.RERANKER)}），略過那一項。")
    if "--misses" in argv:
        for mode, result in results.items():
            print(f"\n{mode} 前五名沒有：")
            for q, place in zip(usable, result["places"]):
                if not 0 < place <= 5:
                    print(f"  {q['question']}" + (f"（第 {place} 名）" if place else ""))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])

"""回答評測：找得到答案時有沒有引對地方，找不到時會不會承認。需要已登入的 claude，會用到額度。

    .venv\\Scripts\\python app\\answer_eval.py [--save 結果.json]

用沒拿來調整過的 40 題，加上 10 題節目裡沒有的。判分只看引用的段落和標準答案有沒有重疊，
不判斷中文寫得對不對，那要人來看。
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

if __package__:
    from . import answer, codex_bridge, search, search_eval
else:
    import answer, codex_bridge, search, search_eval

NONE = os.path.join(search_eval.ROOT, "evals", "unanswerable.json")


def outcome(found, result, answers):
    """found：正確段落有沒有在交給模型的那幾段裡。"""
    if not answers:
        return "誤答" if result["answer"] else "承認沒有"
    if not result["answer"]:
        return "有給卻沒答" if found else "沒給也承認沒有"
    right = any(search_eval.relevant(s, answers) for s in result["sources"])
    return "引對段落" if right else "引了別段"


def main(argv):
    with open(search_eval.NEW, encoding="utf-8") as f: questions = json.load(f)
    with open(NONE, encoding="utf-8") as f: questions += [{"question": q, "answers": []} for q in json.load(f)]
    root = os.environ.get("READER_ROOT", search_eval.ROOT)
    index = search.Index(os.path.join(root, "library"), path=os.environ.get("SEARCH_DB"),
                         embed=search.load_model(root), rerank=search.load_reranker(root))
    index.refresh(); index.embed_missing()
    mode = index.modes()[-1]
    looked = [index.search(q["question"], mode) for q in questions]

    def one(pair):
        q, hits = pair
        began = time.perf_counter()
        try: result = answer.ask(q["question"], hits, codex_bridge.run_codex)
        except Exception as e: return dict(question=q["question"], outcome="失敗", error=f"{type(e).__name__}: {e}")
        found = any(search_eval.relevant(h, q["answers"]) for h in hits[:answer.PASSAGES])
        return dict(question=q["question"], found=found, outcome=outcome(found, result, q["answers"]),
                    seconds=round(time.perf_counter() - began, 1), **result)

    with ThreadPoolExecutor(5) as pool: rows = list(pool.map(one, zip(questions, looked)))
    for label, part in (("段落裡有答案", [r for r, q in zip(rows, questions) if q["answers"] and r.get("found")]),
                        ("段落裡沒有標準答案", [r for r, q in zip(rows, questions) if q["answers"] and not r.get("found")]),
                        ("節目裡沒有的問題", [r for r, q in zip(rows, questions) if not q["answers"]])):
        kinds = [r["outcome"] for r in part]
        print(f"{label}（{len(part)} 題）：" + "、".join(f"{k} {kinds.count(k)}" for k in dict.fromkeys(kinds)))
    print(f"對不上原文而丟掉的引句：{sum(r.get('dropped', 0) for r in rows)}；搜尋方式 {mode}；"
          f"每題中位數 {sorted(r.get('seconds', 0) for r in rows)[len(rows) // 2]} 秒")
    if "--save" in argv:
        with open(argv[argv.index("--save") + 1], "w", encoding="utf-8") as f: json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])

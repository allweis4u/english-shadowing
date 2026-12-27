"""根據搜到的段落回答問題（RAG 的後半段）：模型只負責寫，出處由程式核對。

模型要替答案附上原文引句。引句不是真的出現在那一段裡就丟掉；一句都對不上，就當作沒有答案，
不把那段文字給使用者看。擋得住憑空捏造的出處，擋不住「引句是真的、但解讀錯了」，所以畫面上
一定附原文和播放位置，讓人自己確認。
"""
import re
import unicodedata

PASSAGES = 5          # 評測看的就是前五名，再多只會讓不相關的內容變多
MIN_WORDS = 4         # 太短的引句（例如 "the AI"）到處都有，不能算證據


def request(question, hits):
    return {"question": question, "passages": [{"n": n, "episode": h["title"], "text": h["text"]}
                                               for n, h in enumerate(hits[:PASSAGES], 1)]}


def _plain(text):
    """只比字詞：標點、大小寫和彎引號不同不算捏造。"""
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'").lower()
    return " ".join(re.findall(r"[\w']+", text))


def check(reply, hits):
    """留下對得上原文的引句。回傳 answer（可能是空的）、sources、dropped（對不上的有幾句）。"""
    sources, dropped = [], 0
    for quote in reply["quotes"]:
        words = _plain(quote["text"])
        hit = hits[quote["n"] - 1] if 1 <= quote["n"] <= min(len(hits), PASSAGES) else None
        if hit and len(words.split()) >= MIN_WORDS and f" {words} " in f" {_plain(hit['text'])} ":
            sources.append({**{k: hit[k] for k in ("ep", "title", "show", "start", "end")}, "quote": quote["text"]})
        else:
            dropped += 1
    good = bool(reply["found"] and reply["answer"].strip() and sources)
    return {"answer": reply["answer"].strip() if good else "", "sources": sources if good else [], "dropped": dropped}


def ask(question, hits, run):
    """run(工作名稱, [內容]) 呼叫模型。沒有段落就不必問。"""
    if not hits:
        return {"answer": "", "sources": [], "dropped": 0}
    return check(run("answer", [request(question, hits)])[0], hits)

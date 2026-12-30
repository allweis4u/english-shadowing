"""伺服器回給網頁的中文訊息都要有英文；對照表在 app/i18n.en.js。"""
import ast
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
HAN = re.compile(r"[\u4e00-\u9fff]")
# 不會出現在畫面上的：給 AI 的提示、資料表定義、轉接程式自己的檢查、只印在主控台的字
INTERNAL = {"轉接程式已經在執行。", "轉接金鑰為空。", "輸入格式錯誤", "回傳筆數不符", "未知的工作", "一次只能處理一個對話任務。", "一次只能編一個故事。", "單字格式錯誤。", "[一-鿿]", "vulgar|offensive|slur|proper noun|粗俗|冒犯|辱罵|誤植|同性戀|自閉症",
            " 欄位不符", " 不是陣列", " 長度不符", " 不是字串", " 不在選項內", " 不是布林值", " 不是整數", "[一-鿿]"}


def messages(name):
    tree = ast.parse((APP / f"{name}.py").read_text(encoding="utf-8"))
    skip = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "print": skip |= {id(x) for x in ast.walk(n)}
        if isinstance(n, ast.JoinedStr): skip |= {id(x) for x in n.values}
    for n in ast.walk(tree):
        if id(n) in skip: continue
        if isinstance(n, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str): text = n.value
        else: continue
        if "CREATE TABLE" in text or "You translate" in text or text in INTERNAL: continue
        for part in re.split(r"<[^>]*>", text):
            if HAN.search(part): yield " ".join(part.split())


class ServerMessages(unittest.TestCase):
    def test_every_message_has_english(self):
        keys = {k.replace("\\\\", "\\") for k in re.findall(r"'((?:[^'\\]|\\.)*)':", (APP / "i18n.en.js").read_text(encoding="utf-8"))}
        missing = [f"{name}: {text}" for name in ("server", "study", "missions", "adventures", "difficulty", "brief", "search", "codex_bridge")
                   for text in messages(name) if text not in keys]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()

# Podcast 跟讀

[![Tests](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml/badge.svg)](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml)

[English](README.md)

用中文或英文問，直接跳到 podcast 講到那件事的時間點，再逐句跟讀。

- **CPU 就能跑的語意搜尋**：關鍵字（BM25）加多語向量，合併後再由重新排序模型挑一次，一次約 4 秒。
- **用沒調整過的題目驗證**：40 題裡有 27 題在前五名找得到，只用關鍵字是 11 題。[做法和限制](evals/README.zh-TW.md)
- **只顯示有原句的答案**：模型根據找到的段落回答，程式核對每一句引文真的在段落裡，一句都對不上就不顯示。

用 Python、ONNX Runtime、SQLite 和原生 JavaScript 寫成，以 Docker 在自己的電腦執行，不需要 GPU。

![用中文找到英文段落](docs/search.png)

![跟讀頁](docs/reader.png)

截圖用的是內建短篇。

## 搜尋怎麼做

```mermaid
flowchart TD
    P[Podcast 音檔] -->|faster-whisper| T[有時間的逐字稿]
    T --> C[切成短段落]
    Q[中文或英文問題] --> K[關鍵字搜尋]
    Q --> V[向量搜尋]
    C --> K
    C --> V
    K --> F[依名次合併]
    V --> F
    F --> R[前 50 段重新排序]
    R --> H[前五段，各自連到音檔的時間點]
    H -->|按下才做| A[模型根據這五段回答]
    A --> X{引文真的<br>在段落裡？}
    X -->|有| S[顯示答案和原句]
    X -->|都沒有| N[不顯示答案]
```

| 方法 | 前五名找得到 | 每題時間 |
|---|---|---|
| 關鍵字 | 11/40 | 3 毫秒 |
| 向量 | 23/40 | 5 毫秒 |
| 合併 | 21/40 | 10 毫秒 |
| 合併後重新排序 | **27/40** | 約 2.7 秒，Docker 裡約 4 秒 |

這 40 題在試重新排序之前就寫好，只用來驗證一次。換句話說的題目約有四成還是找不到。
逐字稿來自別人的 podcast，所以沒有附上，也就無法重跑出完全一樣的數字。

## 哪些在本機，哪些會上網

- **在你的電腦上**：音檔、轉錄、搜尋、語音合成，以及你存的所有東西。
- **AI 功能才會上網**：翻譯、文法、單字解釋、難度、整集摘要、問答和 AI 遊戲，會把用到的文字交給你登入的 Claude Code 或 Codex。沒有登入時，收聽、轉錄和搜尋照樣能用。

## 其他功能

- **跟讀**：逐句標示、單句循環、中英對照，Windows 上還有浮在其他視窗上的字幕。
- **單字**：收藏單字或片語，附音標、例句和原句聲音，並照間隔重複安排複習。
- **Podcast**：從 Apple Podcasts 抓節目清單，要轉錄哪一集由你決定。
- **小說**：讀章節文字檔，也能用 Kokoro 轉成語音再跟讀。
- **遊戲**：聽力填空、推理解謎、四種程度的 AI 對話，以及用收藏單字編的故事。

介面有繁體中文和英文，照瀏覽器的語言顯示。用詞統一列在 [docs/glossary.md](docs/glossary.md)。

## 安裝

需要 Windows、Docker Desktop（Linux 容器）和 Python 3.10 以上。

```powershell
# 1. 下載離線字典和語音模型
powershell -ExecutionPolicy Bypass -File tools\setup_data.ps1

# 2. （選用）AI 功能和桌面字幕的本機轉接程式，AI 功能要先登入 Claude Code 或 Codex
Start-Process .\codex_bridge.bat

# 3. 建立並啟動
docker compose up -d --build
```

打開 http://127.0.0.1:8770 。第一次轉錄會下載 Whisper small 模型（約 500 MB）。
顯示卡加速、小說資料夾、翻譯引擎和每個頁面的用法見[使用手冊](docs/guide.zh-TW.md)。

## 測試

```sh
pip install numpy
python -m unittest discover -s tests
node --test tests/*.js
```

不需要模型、金鑰或網路。檢索評測另外跑，見 [evals/](evals/README.zh-TW.md)。

## 從哪裡看起

| 檔案 | 內容 |
|---|---|
| `app/search.py` | 切段落、索引、合併和重新排序 |
| `app/answer.py` | 根據段落回答，核對引文 |
| `app/search_eval.py`、`app/answer_eval.py`、`evals/` | 題目、計分和結果 |
| `app/server.py` | 後端：轉錄、翻譯、單字、語音 |
| `app/codex_bridge.py` | 連到 Claude Code 或 Codex 的本機轉接程式 |

## 授權

MIT，見 [LICENSE](LICENSE)。

內附的短篇《The Last Train Home》是為了讓還沒有逐字稿的人直接試用而寫的原創稿，語音由
[Kokoro](https://github.com/hexgrad/kokoro) 在本機合成。這個 app 不散布任何 podcast 內容：
節目清單來自各節目自己的 RSS，逐字稿由你的機器轉錄後留在你的 `library/`。

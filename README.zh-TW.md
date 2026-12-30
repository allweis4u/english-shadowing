# Podcast 跟讀

[![Tests](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml/badge.svg)](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml)

[English](README.md)

英文 podcast／小說的跟讀網頁 app，透過 Docker 在本機以 CPU 執行。容器不要求 GPU，也不需要安裝 NVIDIA 驅動程式或 CUDA。

轉錄和翻譯都在你自己的機器上跑，逐字稿、音檔和單字本留在 `library/`，不會上傳到任何地方。

![跟讀頁](docs/reader.png)

![用中文找到英文段落](docs/search.png)

截圖用的是內建短篇。

- **頻道／最新集數**：從 Apple Podcasts 抓節目清單。選擇「音檔轉文字」後，使用 faster-whisper（small，CPU INT8）在本機轉錄。單集難度評級由使用者手動啟動。
- **跟讀頁**：
  - 逐句標示，單句循環、每段暫停。
  - Windows 桌面字幕可在其他視窗上方顯示正在播放的英文句子。
  - 中英對照（台灣繁體）。
  - 點單字收藏，Shift＋拖曳可以選片語；也能標記段落。
  - 單字附 KK 音標、例句、🔊 發音。
- **📒 複習本**：所有收藏的單字和句子，可以直接播放原句片段，也能遮住中文自我測驗。
- **搜尋**：用中文或英文問，直接跳到講到那件事的時間點。關鍵字加多語向量，再重新排序，都在本機 CPU 跑，一次約 4 秒，電腦忙的時候會更久。用沒拿來調整過的 40 題驗證，27 題在前五名找得到，做法和限制見 [evals/](evals/README.zh-TW.md)。
- **根據段落回答**：按一下，模型只根據搜尋的前五段回答並附上原句。程式會核對每一句都真的出現在那一段，一句都對不上就不顯示答案。需要啟動下面的 AI 轉接程式。
- **小說**：讀 `novels/` 裡的章節 .txt。
  - 閱讀模式：只顯示文字，一樣能收藏單字、翻譯。
  - 按「🔊 轉成語音」後，用本機 Kokoro 轉成語音，再切到跟讀模式。
- 收聽進度、單字、標記都存在 `library/app.db`（SQLite）。

介面有繁體中文和英文，照瀏覽器的語言顯示，右上角的「EN／中文」可以切換。翻譯、文法解析和難度說明這些學習內容維持中文。用詞統一列在 [docs/glossary.md](docs/glossary.md)。

## 今日更新

[首頁](http://127.0.0.1:8770/#today)優先列出最近聽過、今天有新集數的頻道。最多檢查最近 8 個頻道，顯示 4 個，有空位再從所選英文程度的推薦頻道補上。點選卡片會直接開啟該頻道的「今天」頁籤。也可以在[頻道 → 今天有更新](http://127.0.0.1:8770/#channels/today)查看所選分類的更新。

「今天」依台灣時間從午夜算到現在。瀏覽器用 `localStorage` 記住各頻道的檢查時間、集數及最新標題。第一次查看的頻道會立即查詢，已查過的頻道在 15 分鐘內沿用結果，包括今天還沒有新集數的頻道。網站後端也會在首頁、頻道、最新集數之間共用 RSS 快取。頻道目錄另存 6 小時。

停留在今日更新或「今天」頁籤時，到期或跨日會自動檢查。在背景的分頁會等切回來再檢查。更新失敗時會保留當天上次成功的結果，一分鐘後重試。也可隨時按「立即更新」或「重新整理」。

## 擷取清單

在頻道或最新集數按「音檔轉文字」，就能從[擷取清單](http://127.0.0.1:8770/#library)上方查看排隊、音檔下載與轉錄進度。下載與轉錄各自計算百分比。每集標題下方的「英文摘要 ▾」和內文頁的「英文摘要」按鈕按了才請 AI 寫。上面是一篇連貫的整集摘要，下面是編號重點，點時間就從那裡播。寫好存進 `library/app.db`；還在轉錄的集數先顯示節目自己的簡介。切換頁面或重新整理後仍可查看，失敗時可按「重試轉錄」。進行中的工作只保存在記憶體，請等轉錄完成再重啟服務。

完成的集數會自動移入下方的可播放清單。按每一集旁的「播放」即可接續收聽。上方播放列可暫停、切換集數、拖曳進度、調整倍速及開啟「桌面字幕」。聽完的集數再次選取時會從頭播放。

「播完後」預設單集停止，會記住你在這個瀏覽器選擇的模式。「播放下一集」依清單順序連播到最後一集就停止。「清單循環」會回到第一集，「單集循環」則重播目前這集。清單會跟著搜尋、篩選與排序更新，換集時字幕跟著切換。

切到其他站內分頁或應用程式時，播放列會繼續播放。播放中點「開啟跟讀」會直接進入跟讀頁，從同一個位置接著播。若要瀏覽其他網站，請保留播放中的分頁。關閉、重新整理或在原分頁載入別的網站都會停止播放。

## Windows 桌面字幕

1. 字幕靠 Windows 上的轉接程式顯示。沒啟動時請執行 `codex_bridge.bat`。字幕使用 Python 內建的 Tkinter，需要安裝 Tcl/Tk。若已有舊版轉接程式在執行，請先重啟一次。
2. 在「擷取清單」上方播放列或[跟讀頁](http://127.0.0.1:8770/ep/a11000000001)按「桌面字幕」。預設關閉，首次開啟會出現在主螢幕左下方。跳播、變速與重播會跟著音檔位置更新。
3. 在浮窗按「−30 秒」「播放／暫停」「+30 秒」控制音訊。下方時間條顯示目前時間和總長度，點選可跳播，拖曳時會預覽時間，放開後定位。暫停時跳播仍保持暫停。按住英文句子或上方空白處拖曳可移動浮窗，按「−」「+」調整字級，按「↙」回到左下角。位置和字級存在 `library/.desktop_captions.json`。
4. 再按一次「桌面字幕」或點浮窗的「×」就能關閉，音檔會繼續播放。另一個分頁開啟字幕時會接手同一個視窗。正常離開跟讀頁會自動關閉。
5. 短暫斷線時開關會保持開啟，網頁自動重試並同步當下播放的句子。若轉接程式重新啟動，或超過 90 秒都收不到同步，請重新開啟「桌面字幕」。

字幕依據跟讀頁現有的英文逐字稿和時間軸顯示，長句會分段。這項功能只把當前句子和播放狀態送到本機轉接程式，不錄音，也不需要 GPU、Codex 登入或用量。

## 今日學習

開啟 [首頁](http://127.0.0.1:8770/#today) 可接續上次的 Podcast 或有聲小說。還沒有逐字稿時，可以直接播放內附的原創短篇《The Last Train Home》。短篇由 Kokoro 在 CPU 上合成，整句時間依音檔切分，單字時間採估算。

- [每日複習](http://127.0.0.1:8770/#daily) 會先出到期卡，再出新收藏。每輪最多 10 張，含單字、片語和標記的段落。聽原句或回想意思，按「顯示解答」後自評。新卡選「忘記了／不太熟／記得」分別在 1／2／3 天後再出現，熟悉的卡片逐步延長至 7、14、30、60、120 天。刪除收藏也會清除該卡的排程。
- [聽力填空](http://127.0.0.1:8770/#listen) 每日目標 5 題。可在跟讀頁指定本集，或用下拉選單換素材。可反覆聽原音、以 0.75 倍速重播、看解答，再把錯題轉成句子拼圖。
- 「AI 文法」可從逐字稿、小說段落、複習卡和練習結果開啟。多句段落可指定其中一句，Codex 會提供翻譯、結構、句型、用法和雙語例句。相同句子的完整解析會存進 SQLite。首次解析需啟動 Windows 轉接程式，句子會交給 Codex 線上處理並計入用量。
- 推薦頻道可切換初級英語學習、中級 NPR、進階新聞。頻道標籤提供選台參考，單集另以逐字稿估計。學習日曆以台灣時間換日，點日期可查看當日收聽時間、複習量和練習題數。收聽時間從新版開始計算，快轉不會增加時數。

## 選集與難度

[頻道](http://127.0.0.1:8770/#channels) 顯示初級 A1–A2、中級 B1–B2、進階 C1–C2 三組推薦。從首頁進入時保留所選清單的等級。直接開啟跨清單的頻道會看到各清單的標籤，清單以外的頻道標為尚未分級。

1. 進入頻道後可搜尋標題、簡介或評級摘要，按集名展開文字。按播放鍵可試聽前 30 秒。試聽會串流音訊，不會排入轉錄或評級。
2. 按「音檔轉文字」只會下載音檔並產生逐字稿，完成後可直接跟讀。若需要評級，按「分析難度」，或在「批次分析」勾選集數後按「開始分析」。批次分析會先轉錄尚無逐字稿的集數。換篩選條件後仍保留已勾選的集數。已評級或處理中的集數會略過。
3. Codex CLI 會收到英文逐字稿和本機量測的語速，使用目前登入的帳號額度。全片平均語速使用英文詞數除以實際音檔分鐘數。分析也提供扣除首尾空白和超過兩秒停頓的語速。超過 65,000 字元或接近傳輸上限時分散擷取 12 段，語速仍由完整時間軸計算。
4. 可依時長、單集難度、是否可跟讀來篩選，或按難度與語速排序。點單集的級別即可查看字彙、文法、語速和練習建議。CEFR A1–C2 是 AI 對正常播放速度下聽力需求的估計，可能受到轉錄誤差影響。
5. 評級成功後存入 `library/app.db`，逐字稿更新時重新判斷快取。若轉接程式未啟動，可在啟動後按「重試評級」，無須重新轉錄。轉錄與評級各自一次處理一集。停止容器會中斷尚未完成的工作，可重新選取未完成集數。

## 遊戲室

| 遊戲 | 玩法 |
|---|---|
| [午夜特快車](http://127.0.0.1:8770/#detective) | 搜查餐車、用英文盤問乘客，出示證物揭穿兩個謊言，最後指認唯一的真犯人。 |
| [AI 對話任務](http://127.0.0.1:8770/#mission) | 和 AI 角色用英文交談，每關在 12 回合內完成三個目標。可以查看句型提示及每輪用語建議。 |
| [單字冒險](http://127.0.0.1:8770/#adventure) | AI 挑幾個收藏的單字寫成四幕互動故事，看懂情境才知道怎麼選。題材可以自己出，看完能接著編同一批角色的續集。沒有分數，不影響每日複習；不想用的字可以換掉。每次選完會說明關鍵單字；選錯或點開解釋的字算不熟，若是「想學」的字，隔 2 天起會優先抽到，懂了就隔 5、14、40、120 天。罕見字自動歸為「看過就好」，不再追蹤，分類可以自己改。每編一篇用一次額度，故事存在 `library/app.db`，重玩不用。 |
| [猜空挑戰](http://127.0.0.1:8770/#cloze) | 看上下文猜出原句缺字，最多三次機會。可聽原音或揭示字母，每次猜錯扣 20 分，每個提示扣 10 分。 |
| [五字母謎題](http://127.0.0.1:8770/#letters) | 優先使用收藏中的五字母單字，也有內建字庫。六次內猜中，綠色表示字母和位置都對，黃色表示位置不同，灰色表示無其他匹配。 |
| [句子拼圖](http://127.0.0.1:8770/#order) | 點選打散的字詞拼回原句，再點一次可退回。優先練習該份教材的錯題。 |

遊戲可以重玩。每日成績依「玩法＋題目」保留當天最高分和最佳結果，保存在 `library/app.db`。猜空、五字母謎題和拼圖的單局最高分、當天未完成的五字母棋盤和推薦程度保存在目前瀏覽器。

### 午夜特快車

可從首頁或遊戲室登車。點餐車內的「＋」蒐集物證，也可先點乘客肖像，從兩句英文問話中選一句。發現矛盾時，按「出示物證反駁這句」，選取證物預覽，再確認出示。揭穿一個謊言後即可指認，指認機會只有一次。出示錯誤證物三次後，列車到站，只能翻閱筆記和指認。

三案分別要推算時間、比對衣物及判斷座位方位。每案有 12 組人物與線索組合，完成後可重查同一局或換一組證詞。正確指認得一星，揭穿兩個謊言加一星，收齊物證且無失誤、沒看推理提示再加一星。中英對照不扣星。各案進度、星級與連勝保存在此瀏覽器的 localStorage。遊戲在網頁本機執行，使用預寫的英文問答，不消耗 Codex 額度。

### AI 對話任務

從[咖啡店點餐](http://127.0.0.1:8770/#mission/cafe)（A1）、[車站改票](http://127.0.0.1:8770/#mission/train)（A2）、[博物館尋物](http://127.0.0.1:8770/#mission/mystery)（B1）或[單車租金談判](http://127.0.0.1:8770/#mission/deal)（B2）開始。閱讀情境後，用自己的英文回覆。角色會依對話提出條件或線索。每次最多輸入 400 字，Enter 送出，Shift + Enter 換行。瀏覽器有本機英文語音時，點喇叭可朗讀 AI 的台詞。

每次送出會經 Windows 轉接程式把本關對話交給 Codex CLI 線上處理，使用目前登入帳號的額度。請使用虛構資料。瀏覽關卡和查看句型提示不會呼叫 AI。已送出的對話暫存在目前瀏覽器分頁，可切換站內頁面或重新整理後繼續，按「重新開始」可清除本局。資料庫只記錄關卡成績，當天同一關首次通關獲得 100 分。

## 需要

- Windows + Docker Desktop（Linux 容器）
- Python 3.10 以上：用來跑下載腳本和 Codex 轉接程式
- 選用：
  - [Codex CLI](https://developers.openai.com/codex/cli/)：提供單集難度分析、中英對照、文法解析、單字解釋和例句
  - [Ollama](https://ollama.com)：可自行啟用 CPU 翻譯備援

## 安裝

```powershell
# 1. 下載離線字典和 Kokoro 語音模型，建立 library\dict.db
powershell -ExecutionPolicy Bypass -File tools\setup_data.ps1

# 2. （選用）設定小說資料夾
copy .env.example .env      # 再把 NOVELS_PATH 改成你的小說資料夾

# 3. 桌面字幕和 AI 功能共用 Windows 本機轉接程式
codex login status         # 僅 AI 功能需要登入，尚未登入時執行 codex login
Start-Process .\codex_bridge.bat

# 4. 建立並啟動
docker compose up -d --build
```

打開 http://127.0.0.1:8770 。

### 選配

有 NVIDIA 顯示卡（和 NVIDIA Container Toolkit）的話，轉錄會快很多：

```powershell
docker compose -f docker-compose.yml -f compose.gpu.yml up -d
```

沒有也能用——`app/server.py` 先試 CUDA，失敗就退回 CPU 的 small／int8。顯示卡設定單獨放一個檔案，
是因為 Docker 找不到 nvidia 驅動時會讓整個服務起不來。

要把它接到共用的 `crawlers` 網路後面、由別的服務當入口（網址變成 `english.crawlers.localhost`）：

```powershell
docker compose -f docker-compose.yml -f compose.crawlers.yml up -d
```

每次都要打一樣的 `-f` 很煩，可以寫進 `.env`（Windows 用分號隔開，macOS／Linux 用冒號）：

```
COMPOSE_FILE=docker-compose.yml;compose.gpu.yml
```

第一次轉逐字稿時，會自動下載 Whisper small 模型（約 500 MB）到 `models/`。CPU 轉錄較耗時，一次處理一集。

在專案目錄執行 `docker compose stop` 可以停止服務，執行 `docker compose up -d` 可以再次啟動。資料和模型會保留在主機的 `library/` 和 `models/`。

## 翻譯引擎

預設只使用 Codex。若啟用 Ollama 備援，會在 Codex 無法使用時依序嘗試本機 Qwen4、Gemma 4。沒有可用的翻譯服務時，仍然可以轉錄、跟讀和查離線字典。

- **Codex CLI** 使用 Windows 主機上已登入的帳號。按「中英對照」會傳送英文段落，收藏單字或片語會傳送該詞和原句，交由 Codex 線上處理並計入帳號用量。登入資料留在主機。
  - 啟動 `codex_bridge.bat` 後保留該視窗。轉接程式只監聽 `127.0.0.1:8771`，容器透過 `host.docker.internal` 連線，使用自動建立的 `library/.codex_bridge_key` 驗證。
  - 轉接程式使用 `codex exec` 的唯讀、暫時工作階段，關閉 Shell、外掛和網頁搜尋。每批最多翻譯 30 段或查詢 20 個單字。
  - 若要在登入 Windows 時自動啟動，可執行 `powershell -ExecutionPolicy Bypass -File tools\bridge_autostart.ps1`。背景記錄位於 `library/tmp/codex_bridge.log`。
  - 轉接程式沒有啟動時，按「桌面字幕」、翻譯、文法等功能會顯示一行提示，執行 `codex_bridge.bat` 後再按一次即可。
  - 重開機後若沒有設定自動啟動，請再執行 `codex_bridge.bat`。可用 `Invoke-RestMethod http://127.0.0.1:8771/health` 檢查連線，再用 `codex login status` 確認登入狀態。
- **Qwen4 / Gemma 4**：
  - 預設不連線到 Ollama。它在容器外執行，請先確認服務只使用 CPU 且主機記憶體足夠。要啟用時，在 `.env` 設定 `OLLAMA_URL=http://host.docker.internal:11434`，再執行 `docker compose up -d`。翻譯請求會指定 `num_gpu=0`。
  - 安裝 Ollama 後下載模型：`ollama pull qwen4:35b-a3b`、`ollama pull gemma4:12b`。
  - 模型名稱可以在 `docker-compose.yml` 用 `OLLAMA_MODEL`、`OLLAMA_MODEL2` 改。
  - 開機自動啟動 Ollama：`powershell -ExecutionPolicy Bypass -File tools\ollama_autostart.ps1`

## 小說資料夾格式

```
novels/
  mybook-part1/       001.txt 002.txt …
  mybook-part2/    395.txt 396.txt …   ← 同一本書可以分好幾個資料夾，用「-」前面的名稱合併
  another-book/    001.txt …
```

- 每個 .txt 是一章。第一行當標題，空行分段。
- 書名和朗讀聲音設定在 `app/server.py` 的 `BOOKS`（Kokoro 聲音例如 `af_heart`、`am_michael`）。

## 測試

```sh
pip install numpy
python -m unittest discover -s tests
node --test tests/*.js
```

不需要模型、金鑰或網路。檢索評測另外跑，見 [evals/](evals/README.zh-TW.md)。

## 檔案

| 路徑 | 用途 |
|---|---|
| `app/server.py` | 後端：清單、轉錄、翻譯、單字、小說轉語音 |
| `app/difficulty.py`、`app/episodes.js`、`app/episodes.css` | 單集難度量測與快取、頻道選集、批次工作及試聽 |
| `app/study.py`、`app/study.js`、`app/study.css` | 複習排程、學習首頁、遊戲與遊戲成績 |
| `app/adventures.py`、`app/adventure.js`、`app/adventure.css` | 單字冒險：故事的提示、檢查、保存與介面 |
| `app/missions.py`、`app/missions.js`、`app/missions.css` | AI 對話情境、任務判定與遊戲介面 |
| `app/search.py`、`app/search.html` | 逐字稿切段、索引、三種搜尋與搜尋頁 |
| `app/search_eval.py`、`evals/` | 檢索評測的題目、計分與結果 |
| `app/answer.py`、`app/answer_eval.py` | 根據段落回答、核對引句，以及回答評測 |
| `app/grammar.js` | 共用文法視窗、實際收聽計時 |
| `app/sample/`、`app/train.svg` | 入門短篇、逐字稿與首頁插圖 |
| `app/home.html` | 首頁（頻道／最新集數／擷取清單／小說／複習本） |
| `app/reader_template.html` | 跟讀頁（小說閱讀模式也是這一頁） |
| `app/codex_bridge.py` | 本機 Codex 和字幕轉接程式 |
| `app/captions.js`、`app/desktop_captions.py` | 跟讀頁同步與 Windows 桌面浮窗 |
| `app/library.js`、`app/library.css` | 擷取進度、播放器與清單輪播 |
| `app/build_dict.py`、`app/build_pron.py` | 建立離線字典（ECDICT、CMU 發音） |
| `start.bat` | 不用 Docker、直接用 Python 跑（選用） |
| `docker-compose.yml` | 單獨執行的設定：只綁 127.0.0.1:8770 |
| `compose.gpu.yml`、`compose.crawlers.yml` | 選配：用顯示卡、接共用入口（見「安裝」） |
| `library/` | 你的資料：逐字稿、音檔、資料庫（app 自動建立） |
| `models/` | Whisper、Kokoro、搜尋用的 embedding 模型 |

## 授權

MIT，見 [LICENSE](LICENSE)。

內附的短篇《The Last Train Home》是為了讓還沒有逐字稿的人直接試用而寫的原創稿，語音由
[Kokoro](https://github.com/hexgrad/kokoro) 在本機合成。這個 app 不散布任何 podcast 內容：
節目清單來自各節目自己的 RSS，逐字稿由你的機器轉錄後留在你的 `library/`。

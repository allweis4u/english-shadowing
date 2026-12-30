# Podcast Shadowing

[![Tests](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml/badge.svg)](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml)

[繁體中文](README.zh-TW.md)

A web app for shadowing English podcasts and audiobooks, run locally with Docker. No GPU
required — the container works on CPU, with no NVIDIA driver or CUDA installed.

Transcription and translation both run on your own machine. Transcripts, audio and your
saved words stay in `library/`; nothing is uploaded anywhere.

![The shadowing page, one sentence at a time](docs/reader-en.png)

![A brief of the whole episode, written by AI on request](docs/brief-en.png)

![Asking in Chinese and finding the English passage](docs/search.png)

The screenshots use the short story that ships with the app.

## What it does

- **Shows and new episodes** — pulls show listings from Apple Podcasts. Press **Transcribe audio**
  and faster-whisper transcribes the episode locally (small, CPU INT8).
  Difficulty rating for an episode is started by hand, never automatically.
- **The shadowing page**
  - Sentence-by-sentence highlighting, single-sentence looping, pause at each paragraph.
  - Desktop captions on Windows float the current English sentence above other windows.
  - Side-by-side translation (Traditional Chinese, Taiwan).
  - Tap a word to save it; Shift-drag to select a phrase; paragraphs can be bookmarked too.
  - Saved words carry a KK phonetic transcription, an example sentence and 🔊 playback.
- **Episode brief** — press a button for a connected summary of the whole episode in plain English, followed by
  numbered takeaways that jump to that point in the audio. Saved after the first time. Needs the AI bridge below.
- **Review book** — everything you saved, with the original audio clip for each sentence
  and a cover-the-translation self-test.
- **Novels** — reads chapter `.txt` files from `novels/`. Read as text, or press
  **Create audio** to have Kokoro synthesize audio locally and shadow it like a podcast.
- **Search** — ask in English or Chinese and jump to the moment it was said. Keyword (BM25) and
  multilingual embeddings, merged and then reranked, all on your CPU in about four seconds, longer when the computer is busy. On
  40 questions kept aside from tuning, the right passage is in the top five for 27. See [evals/](evals/README.md) for what works and what does not.
- **Answers from the passages** — press a button and the model answers from the top five results only, with quotes.
  Code checks that every quote really appears in its passage; with no real quote, the answer is not shown.
  Needs the AI bridge below.
- Listening progress, saved words and bookmarks live in `library/app.db` (SQLite).

There is also a daily review built on spaced repetition, a listening cloze exercise, an AI
grammar breakdown for any sentence that stays beside the text while the audio plays, and a game
room with a logic puzzle, an AI conversation mission at four CEFR levels, and **Word adventure**:
AI turns a few of your saved words into an interactive story where the right choice depends on
understanding them. Pick your own theme, then carry on with a sequel. Needs the AI bridge below.

The interface comes in English and Traditional Chinese. It follows your browser, and the EN/中文 button switches it. Learning notes written by AI (translations, grammar, difficulty) stay in Chinese. Terms are kept consistent by [docs/glossary.md](docs/glossary.md).

## Tests

```sh
pip install numpy
python -m unittest discover -s tests
node --test tests/*.js
```

No models, keys or network needed. The search evaluation is separate: see [evals/](evals/README.md).

## Requirements

- Windows with Docker Desktop (Linux containers)
- Python 3.10+ — for the setup script and the local bridge
- Optional:
  - [Codex CLI](https://developers.openai.com/codex/cli/) or Claude Code — difficulty
    analysis, translation, grammar breakdowns, word explanations and examples
  - [Ollama](https://ollama.com) — a CPU translation fallback you can switch on yourself

## Install

```powershell
# 1. Download the offline dictionary and Kokoro voice model; build library\dict.db
powershell -ExecutionPolicy Bypass -File tools\setup_data.ps1

# 2. (optional) point it at a novel folder
copy .env.example .env      # then set NOVELS_PATH

# 3. The local bridge, shared by desktop captions and the AI features
Start-Process .\codex_bridge.bat

# 4. Build and start
docker compose up -d --build
```

Open http://127.0.0.1:8770 .

The first transcription downloads the Whisper small model (about 500 MB) into `models/`.
On CPU this takes a while, and one episode is processed at a time.

### Optional

With an NVIDIA card (and the NVIDIA Container Toolkit), transcription is much faster:

```powershell
docker compose -f docker-compose.yml -f compose.gpu.yml up -d
```

It is a separate file because Docker refuses to start the service at all when it cannot
find the nvidia driver. `app/server.py` tries CUDA first and falls back to CPU small/int8,
so the app itself is fine either way.

To put it behind a shared `crawlers` network with another service as the entry point:

```powershell
docker compose -f docker-compose.yml -f compose.crawlers.yml up -d
```

Typing the same `-f` flags every time gets old; put them in `.env` instead (semicolons on
Windows, colons on macOS and Linux):

```
COMPOSE_FILE=docker-compose.yml;compose.gpu.yml
```

## Novel folder format

```
novels/
  mybook-part1/     001.txt 002.txt …
  mybook-part2/    395.txt 396.txt …   ← one book can span folders; the name before "-" merges them
  another-book/    001.txt …
```

Each `.txt` is one chapter. The first line is the title, blank lines separate paragraphs.
Titles and reading voices are configured in `BOOKS` in `app/server.py` (Kokoro voices such
as `af_heart` or `am_michael`).

## A note on content

This app distributes no podcast content. Show listings come from each podcast's own RSS
feed, and transcripts are produced by your machine and stay in your `library/`.

The bundled short story *The Last Train Home* is original, written so there is something to
try before your first transcript finishes; the audio was synthesized locally with
[Kokoro](https://github.com/hexgrad/kokoro).

The interface itself is in Traditional Chinese.

## Licence

MIT — see [LICENSE](LICENSE).

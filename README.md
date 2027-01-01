# Podcast Shadowing

[![Tests](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml/badge.svg)](https://github.com/allweis4u/english-shadowing/actions/workflows/tests.yml)

[繁體中文](README.zh-TW.md)

Ask in Chinese or English and jump to the moment a podcast said it, then practise that passage sentence by sentence.

- **Semantic search on a CPU.** Keyword (BM25) and multilingual embeddings, merged and reranked by a cross-encoder, in about four seconds.
- **Measured on questions kept aside.** The right passage is in the top five for 27 of 40, against 11 for keyword search alone. [What works and what does not](evals/README.md).
- **Answers with real quotes only.** The model answers from the passages found. Code checks that every quote really appears there, and hides the answer if none do.

Built with Python, ONNX Runtime, SQLite and plain JavaScript. Runs in Docker on your own machine, no GPU required.

![Asking in Chinese and finding the English passage](docs/search.png)

![The shadowing page, one sentence at a time](docs/reader-en.png)

![A brief of the whole episode, written by AI on request](docs/brief-en.png)

The screenshots use the short story that ships with the app.

## How search works

```mermaid
flowchart TD
    P[Podcast audio] -->|faster-whisper| T[Timed transcript]
    T --> C[Short passages]
    Q[Question in Chinese or English] --> K[Keyword search]
    Q --> V[Embedding search]
    C --> K
    C --> V
    K --> F[Merge by rank]
    V --> F
    F --> R[Cross-encoder reranks the top 50]
    R --> H[Top five, each linked to its moment in the audio]
    H -->|on request| A[Model answers from these five]
    A --> X{Quotes found<br>in the passages?}
    X -->|Yes| S[Show the answer with its quotes]
    X -->|None| N[Hide the answer]
```

| Method | Right passage in the top five | Time per question |
|---|---|---|
| Keyword | 11/40 | 3 ms |
| Embeddings | 23/40 | 5 ms |
| Merged | 21/40 | 10 ms |
| Merged, then reranked | **27/40** | about 2.7 s, 4 s in Docker |

These 40 questions were written before any reranker was tried and used once. About four in ten reworded questions
still fail. The transcripts are other people's podcasts, so they are not included and the numbers cannot be reproduced exactly.

## What runs where

- **On your machine:** audio, transcription, search, speech synthesis, and everything you save.
- **Online, only for the AI features:** translation, grammar, word explanations, difficulty, episode briefs, answers and the AI games
  send the text involved to Claude Code or Codex under your own login. Without one, listening, transcription and search still work.

## Also in the app

- **Shadowing:** sentence-by-sentence highlighting, looping, translation beside the text, and floating captions on Windows.
- **Vocabulary:** save a word or phrase with its phonetics, example and original audio, then review it on a spaced schedule.
- **Podcasts:** show listings from Apple Podcasts, with transcription started by you.
- **Books:** read chapter `.txt` files, or turn them into audio with Kokoro and shadow them like a podcast.
- **Games:** a listening cloze, a logic puzzle, AI conversations at four levels, and stories written from your saved words.

The interface comes in English and Traditional Chinese and follows your browser. Learning notes written by AI stay in Chinese.
Terms are kept consistent by [docs/glossary.md](docs/glossary.md).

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
  - [Claude Code](https://code.claude.com/docs/en/overview) or [Codex CLI](https://developers.openai.com/codex/cli/), signed in — the AI features listed above
  - [Ollama](https://ollama.com) — a local translation fallback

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
  mybook-part2/     101.txt 102.txt …   ← one book can span folders; the name before "-" merges them
  another-book/     001.txt …
```

Each `.txt` is one chapter. The first line is the title, blank lines separate paragraphs.
Titles and reading voices go in `library/books.json`, keyed by the folder name before "-". Without it, the
folder name is the title. Restart the app after changing it.

```json
{"mybook": {"title": "My Book", "voice": "am_michael"}}
```

## A note on content

This app distributes no podcast content. Show listings come from each podcast's own RSS
feed, and transcripts are produced by your machine and stay in your `library/`.

The bundled short story *The Last Train Home* is original, written so there is something to
try before your first transcript finishes; the audio was synthesized locally with
[Kokoro](https://github.com/hexgrad/kokoro).

## Where to look

| File | What it does |
|---|---|
| `app/search.py` | Passages, index, merging and reranking |
| `app/answer.py` | Answering from passages and checking the quotes |
| `app/search_eval.py`, `app/answer_eval.py`, `evals/` | Questions, scoring and results |
| `app/server.py` | Backend: transcription, translation, words, speech |
| `app/codex_bridge.py` | Local bridge to Claude Code or Codex |

## Licence

MIT — see [LICENSE](LICENSE).

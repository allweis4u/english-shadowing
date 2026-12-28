# Transcript search evaluation

[繁體中文](README.zh-TW.md)

Does the passage that answers a question show up in the results? This compares keyword search (BM25),
embeddings (multilingual-e5-small), the two merged by rank (RRF), and the merged list reranked by a
cross-encoder (bge-reranker-v2-m3). Everything runs on a local CPU.

```powershell
.venv\Scripts\python app\search_eval.py --new
```

## Results (2026-12-27, 23 transcripts, 3,286 passages)

There are two sets of questions. The 50 older ones were used to choose the method. The 40 new ones were
written and committed before any reranker was tried, and used once to check the result.
**The new-question column is the one to quote.**

Questions with the right passage in the top five:

| Method | New questions (held out) | Older questions (tuning) | Time per question |
|---|---|---|---|
| Keyword | 11/40 | 17/50 | 3 ms |
| Embeddings | 23/40 | 27/50 | 5 ms |
| Merged | 21/40 | 29/50 | 10 ms |
| Merged, then reranked | **27/40** | 43/50 | about 2.7 s (about 4 s in Docker) |

On the new questions, in the same order, the first result was right for 9, 13, 13 and 20, and MRR@10
was 0.24, 0.43, 0.41 and 0.59.

New questions by type, right passage in the top five:

| Method | English, reworded | Chinese, reworded | Names and proper nouns |
|---|---|---|---|
| Keyword | 3/16 | 0/16 | 8/8 |
| Embeddings | 8/16 | 8/16 | 7/8 |
| Merged | 5/16 | 8/16 | 8/8 |
| Merged, then reranked | 9/16 | 10/16 | 8/8 |

- Reranking helps: over the same candidates, the top five goes from 21 to 27 and the first result from 13 to 20.
- 86% on the older questions, 68% on the new ones. Part of that gap is what you overstate by reporting on
  the questions you tuned with; part may be that the two sets differ in difficulty.
- Merging did not beat embeddings alone: it won on one set and lost on the other.
- About four in ten reworded questions still fail. If the answer is not in the merged top 50, reranking cannot recover it.

## Answering from the passages (2026-12-27)

`app/answer_eval.py` gives the top five passages to the model (through Claude Code, on its default model) and checks which passages
it quotes. It uses the 40 new questions plus 10 whose subject never comes up in the podcasts. One run, 27 transcripts and 3,856 passages:
four more transcripts than in the search results above, so the two are not directly comparable.

| Situation | Questions | What happened |
|---|---|---|
| The labelled passage was in the top five | 28 | 26 quoted it, 2 quoted another passage |
| The labelled passage was not in the top five | 12 | 5 said there was no answer, 7 quoted another passage |
| The subject never comes up | 10 | all 10 said there was no answer |

- Quoting another passage is not always wrong. In most of those nine the quoted passage is next to the labelled one or
  makes the same point, but that is Claude's reading of them, not a person's.
- No quote was made up in this run, so the check had nothing to remove. It is covered by unit tests instead.
- After the prompt was changed to answer in the language of the question, the same 50 were run again on 2026-12-28. Labelled passage in the top five:
  26 of 28 quoted it, 2 quoted another passage, 0 gave no answer. Not in the top five: 6 said there was no answer, 6 quoted another passage.
  Subject never comes up: all 10 said so. Every answer was in the language of its question (25 of the 50 are English).
- The check proves the quote is real, not that the answer reads it correctly. Nobody has graded that yet.

## What was tried

| Change | Outcome |
|---|---|
| Passages of 60, 120 or 220 words | 60 gave the best MRR for embeddings and merged; top-five rates were about the same |
| Reranker model and depth (older questions) | Large model over the top 50: 43/50, over the top 30: 39/50. Small model (mmarco-mMiniLMv2-L12): 38/50 at both |
| Ignoring words found in over 5% of passages | Chinese questions improved (merged MRR 0.30 to 0.37), English got worse (top five 11 to 8), so it applies only to questions containing Chinese |

## Limits

- The transcripts are other people's podcasts, so they are not included. The questions, scoring code and
  results are here, but you cannot reproduce these exact numbers without your own transcripts and questions.
- Claude wrote the questions while looking at randomly drawn passages, avoiding their wording on purpose.
  The answers have not been checked one by one by a person.
- Deliberate rewording puts keyword search at a disadvantage, which is why the question types are listed separately.
- Answers are stored as an episode and a time range. A hit must cover half of the shorter of the two, so
  passages can be cut differently without relabelling.
- After seeing results, the answer ranges of three older questions were corrected. No new question was changed.
- The small reranker is about seven times faster and scored 26/40 on the new questions, one fewer. The large
  one was chosen on the older questions and that choice was not revisited; the small one is reasonable if speed matters.

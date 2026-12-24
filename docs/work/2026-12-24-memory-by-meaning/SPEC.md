# SPEC — The assistant remembers everything and uses the memories that fit

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat |
| **Status** | Done |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

Request (Marko, 2026-12-24): she cannot remember only 10 things, she must remember them all, each in its area; asked about
clothes she must not bring up food.

## 1. Today (verified in code, main 50cb6147)

- The owner's memories are saved **without a vector**. `memory.search` and `memory_recall` match words only: «what am I
  allergic to?» does not find «does not eat peanuts».
- The prompt gets at most 10 memories (`agent_loop`, quick answer, external brain), chosen by weight and date, never by what
  he asked. The others are only a count.
- Areas: a memory joins an area when its similarity to the description is over 0.55, a number that fits no model: with
  `embeddinggemma:300m` no memory ever joins an area, with `embeddinggemma-2` and `granite` r2 every memory joins all of them.
  «general» was added to all, so the area filter let everything through.
- Text goes to every model as it is, while most models are trained with an opening phrase that tells a question from a text.
- Changing the memory model leaves the vectors of the old one behind: those documents are no longer found.

## 2. Goal

Every memory counts, whatever their number. A turn uses the ones about how to treat the owner, always, plus the ones that fit
what he asked. It works with any memory model he picks.

## 3. Scope and design

1. **Opening phrases** (`embedding_phrases.py`, Oracle): model family → phrase for a question and for a text. Unknown model:
   none. A vector made with phrases is tagged `provider/model#p1`, so it never mixes with one made without. A search also
   compares the question with the vectors still tagged `provider/model`, until they are made again.
2. **Vector on every memory**, made by Oracle when it saves one.
3. **Which memories fit** (`memory_relevance.py`): similarity of the question to every memory, ranked in Postgres. The bar is
   measured on the model itself, not a fixed number: ten built-in pairs give the similarity of texts that have nothing to do
   with each other; a memory passes when it is 1.5 deviations above it and in the upper half between the typical memory and
   the best one. At most `oracle.memory.per_answer` (8). The areas Oracle saw in the message are read with it: alone, the
   Italian for «what do I put on today?» brings no clothes.
4. **Areas**: the nearest area, plus those as near as it (within half a deviation). «general» = how to treat the owner and who
   he is; it is an area like the others and no longer added to all. More areas (clothing, home, people, pets, vehicle,
   entertainment). «general» has several descriptions (one was not enough to recognise «keep answers short») and wins only
   when clearly nearer, because its memories go with every answer. `oracle.memory.domain_threshold` goes away.
5. **Prompt**: «general» memories stay in the fixed part (max 15, the prompt cache holds); the ones that fit go next to the
   message, with the count of the others and `memory.search` to find them.
6. **Search** (`memory.search`, `memory_recall`): by meaning first, then by words.
7. **Vectors made again** (`memory_vectors.py`): when some memories, document passages or documents lack the vector of the
   model in use, a background thread makes them, with their area. Started by a chat turn, a save or the start of Oracle, no
   timer. It stops when the model does not answer; the next start tries again.
8. **No model answering**: matching by words, then the most important ones (as before), with a `[🔄]` log.

Not in scope: skills learned by Athena (their vector is the centre of many sessions: it cannot be made again from a text; they
keep working while the old model stays in the chain) and the opening phrases of cloud memory models (Gemini).

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: she knows all he told her and brings up only what fits.
2. Owner module (R1): Oracle (choice, vectors), Archive (storage, ranking).
3. Configuration: `oracle.memory.per_answer`; areas already a setting; `domain_threshold` removed.
4. Push or poll: event driven (turn, save, start). No timer.
5. Who confirms: nothing leaves, nothing is deleted.
6. WebUI and Telegram: same Memory page and tools; areas are right.
7. Undo: a memory's text never changes, only its vector and area.
8. Docs that change: hestia-oracle.md, hestia-archive.md, swagger, ARCHITECTURE, flow map, TESTING.
9. Texts: new setting label and help translated.

## 5. Acceptance criteria
- 85 memories, 45 questions in Italian and 45 in English, real Ollama: the right memory is among the chosen ones at least 9
  times out of 10 with `embeddinggemma:300m-qat-q4_0`, with about 4 chosen.
- With 60 memories, a question about clothes puts no food memory in the prompt when a clothing one fits.
- Changing the model: every memory and passage gets the new vector without a restart.
- No model reachable: the chat still answers with memories.

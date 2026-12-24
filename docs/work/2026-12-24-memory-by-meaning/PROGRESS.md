# PROGRESS

- [x] Method tried on 85 memories with 6 real models (floor measured on the model, half gap, cap 8)
- [x] Archive: vectors patch, stale documents, lists without vectors
- [x] Oracle: phrases, vectors on save, choice, areas, search
- [x] Oracle: vectors made again in the background
- [x] Tests (unit + live Postgres + real Ollama)
- [x] Docs, swagger, translations, precheck
- [ ] PR green and merged

## Real run (2026-12-24)
Archive on Postgres with pgvector, Ollama, 90 memories in Italian (45 with a question in Italian and one in English), the code of
the chat (`MemoryService.choose`), on a cloud computer:

| Model | Right memory chosen IT / EN | Memories chosen | Time per message | Vectors of all made again |
|---|---|---|---|---|
| `embeddinggemma:300m-qat-q4_0` | 96% / 96% | 3.8 / 1.8 | 73 ms | 6 s |
| `qwen3-embedding:0.6b` | 89% / 98% | 4.7 / 3.5 | 126 ms | 23 s |

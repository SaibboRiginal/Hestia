# SPEC — Any local model, searched and downloaded where it is chosen

| | |
|---|---|
| **Version** | 1.6 |
| **Source** | user via external chat (Marko 2026-12-24, on the Memory step of the setup of his Raspberry: «Deve essere dinamico. Se io voglio scaricare un modello, deve scaricarmi quel modello. Punto.») |
| **Status** | Approved by Marko 2026-12-24, in progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code, main `5c7c78dc`)

- Setup → Memory lists the embedding models already in Ollama plus ONE suggestion (`EMBEDDING_MODEL`); another one
  cannot be downloaded from there. Setup → Models has a small link «Another Ollama model» with a free text: no search,
  no size, a wrong name is found out only when the download fails.
- Brain → Models (settings) lists the installed models or a free text, and never downloads.
- A vector shorter than Archive's 768 numbers is dropped by Archive: those models silently leave the memory without
  search. Longer ones are cut and normalised by Oracle.

## 2. Goal

Wherever a local model is chosen, the owner searches or types any name, sees its versions with their size and whether
they suit this computer, and downloads one there, with its progress.

## 3. Scope and design

- **Oracle `core/services/model_library.py`** (Oracle is the only one that knows the model programs):
  - `search(q, use)`: the Ollama library (`ollama.com/search`, the embedding filter for the memory; empty text = the
    most used ones) and, with a text, Hugging Face (`/api/models?filter=gguf`), read live. No list kept by Hestia. An
    exact name (`qwen3:4b`, `user/model`, `hf.co/user/repo:Q4_K_M`) or a pasted page address is recognised too.
  - `versions(name, use, …)`: every version with its size (Ollama's tags page, else the registry manifest; the GGUF
    files on Hugging Face) and `fit`: `ok` · `slow` (does not fit the graphics card) · `heavy` (more than the memory
    left) · `disk` (does not fit the disk: the only one that cannot be downloaded) · empty = computer unknown.
  - The computer comes from Hephaestus (`/api/setup/state`), which now reads memory and free disk live on Linux.
    Another computer's Ollama is not measured: only the sizes are shown.
  - Only fixed hosts are called (ollama.com, registry.ollama.ai, huggingface.co) with a checked name.
- **Download**: `llm_setup.pull(model, provider, url, use)` through `hestia_common.downloads`, on any Ollama found at
  home. A model removed by hand from Ollama can be downloaded again. After the download Ollama says what the model
  does: one that cannot be used for the memory (or for the chat) is said plainly.
- **Vectors**: shorter than 768 → completed with zeros (the similarity stays exactly the same); a text longer than the
  model reads is cut by Ollama instead of failing.
- **One component**: `<hxk-models>` in the plugin SDK, like `<hxk-connections>`. Setup (Models with its modes, Memory)
  through the wrapper `<hx-models>`, Brain → Models under every chain that has an Ollama provider.
- **Recommended first** (v1.1): chosen by the comparison in Italian and English of the same day; shown with size and fit,
  only those that suit the computer, in an order that depends on it (4 GB, PC, PC with a graphics card; v1.3). The setup preselects the first one for the memory when nothing was ever chosen.
- A memory model is tried once downloaded: some files download but do not start, and it is said there.
- Found on the way: the memory's model was never downloaded when only cloud services were chosen for the chat; a 4 GB
  computer got a 6.6 GB chat model preselected. Both fixed.
- **Listening and Voice** (v1.2): Echo has the same doors (`/api/voice/library…`), so the same element draws them. All Piper
  voices are in the list; the search adds faster-whisper models and voices published by others. The id says where the
  files come from. «Does it suit» is shared (`hestia_common.model_fit`).
- **Voice on a small computer** (v1.6): only local speech models are heavy, so a «central» home installs Echo too. There the
  untouched chains are light ones after the cloud, the setup recommends what suits the computer, each cloud service has a
  link to its key page and one line on its cost, and a voice that does not answer is said with what to do («Later»).
- LM Studio, Jan, llama.cpp and vLLM download from their own window: their models stay listed as before.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: use the model he wants without a terminal.
2. Owner module (R1): Oracle (models), Hephaestus only says what the computer is like.
3. Configuration: none.
4. Push or poll; automatic and manual: search on typing; the progress is read only while a download is running.
5. Who confirms: the owner's tap on «Download»; the assistant keeps its tool `models_download`.
6. WebUI and Telegram: component above; the tool `models_search` gives names and sizes in chat and Telegram.
7. Stop, correct, undo: «Stop» beside the progress, «Delete» on the Downloads page.
8. Docs that change: `hestia-oracle.md`, `hestia-hephaestus.md`, `hestia-webui.md`, `hestia-shared.md`, swagger, flow map.
9. Texts: English + `tr`, Italian in the catalog.

## 5. Acceptance criteria
- [x] In Memory, searching «bge» shows models not on the computer; one is downloaded there and is chosen.
- [x] A name that does not exist is said at once, before any download.
- [x] On a 4 GB computer a 5 GB model is marked as too heavy; one bigger than the disk cannot be started.
- [x] A 384-wide and a 1024-wide model both find the right text in Archive.
- [x] The same component in Models, Memory and Brain → Models.

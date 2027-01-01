# SPEC — Models and voice: one page, one way

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat (2027-01-01; points 3, 5, 6, 7, 20b, 32, 56, 57 of his real test of 1.2.0) |
| **Status** | Done, waiting for his real run |

## 1. Today (verified in code, main at 1ecd761)

| Point | What he saw | State on main |
|---|---|---|
| 3a | «Save and try» leaves the window open, unclear whether it is saved | still so |
| 3b | the try says nothing while it lasts | still so; the Claude program answers a whole call, without saying how long |
| 3c | «Update the list of models» tells its result elsewhere and never shows the models | still so |
| 3d | Ollama removed cannot be connected again | still so: `llm_providers.get("ollama")` resolves the bare type name, so it reads as configured; and a program saved from the window takes the type `openai`, whatever it is |
| 3e | llama-server offered though nothing installs it; raw error shown | still so |
| 3f | changing a model = add + remove | still so |
| 3g | «Add a model» stays open after the choice | still so |
| 3h | «No model» for the memory: no reason, no way out; double removal | written on `claude/project-thread-0lyckn`, never tried |
| 5 | icon backgrounds seen on some rows only | the six tones exist but the blue and green ones blend with the card |
| 6 | permission of an ElevenLabs key | said after the refusal (PR #247); nothing tells what to choose before |
| 7 | ElevenLabs voices: raw ids as filters, English notes, a wall of names | still so |
| 20b | a service without key or not reachable is shown as available | still so for cloud services of the usual standard (DeepSeek): `available()` asks the key only of Gemini and Anthropic |
| 32 | limits per service | done (PR #245, #249) |
| 56 | thinking level per model | chosen per conversation (PR #259); in the lists only Automatic / Always / Never |
| 57 | real cost | costs are there only for who reports them; no comparison |
| — | voice: the page is «Providers, Chains, Module uses, Standards», the setup a third layout | his rule of 2026-11-06: one pattern with the same components for models, memory and voice |

## 2. Goal

Whoever can choose a model can choose a voice: same page, same windows, same words. Each action says it is done and closes;
each fault says why and offers the way out. What the use costs elsewhere is known with real numbers.

## 3. Scope and design

1. **One page in the SDK**: `ModelChoice` (`webui-sdk/src/kit/choice.ts`), a base element with the jobs, their ordered lists, the
   picker, the services and their window. Oracle's `<oracle-models>` and Echo's `<echo-models>` are this element with their own
   address, title and extras; both are used by their page and by the guided setup. Gone: `<echo-blocks>`, `<hxk-chain>`,
   `setup-chain`, `setup-pick`, `models.component` of the site.
2. **Windows** (3a, 3b, 3c, 3g): a good try closes the window, says «Saved, and it works» and marks the service's row; a fault
   keeps it open. While it tries, what it is doing and the seconds. «Update the list» shows the models found in the window, the new ones marked.
3. **Programs at home** (3d, 3e): every program is always offered, with its state (found / off, with «Install»); the type comes
   from what was found. llama-server is shown only when it answers or is in a list.
4. **Change in place** (3f): a tap on the name of a model opens the list of the models; the one chosen takes its place.
5. **Empty list** (3h): why, and a button that does it (download the advised model, or connect a service).
6. **Icons** (5): one look for every row, same colour, same background.
7. **Thinking level** (56): each model of a list keeps its own level, only among those it has; the list «What I do on my own»
   holds the ones of the background. The level picked in a conversation wins. A use that asks for no thinking keeps none.
8. **A service that cannot answer** (20b): without key = not available, skipped with no request; not reachable = all its models rest
   two minutes together and the row says so.
9. **Voice** (6, 7): Echo answers the same doors under `/api/voice/models`; voices with a readable name, woman / man, language and
   character in the owner's language; the advised ones first, «Show all» for the rest; «Listen» on each; the credit left beside.
   Each service says what to choose when its key is created.
10. **Cost elsewhere** (57): `Consumption → Usage`, «What it would have cost»: the same tokens (chat and background apart) at the
    price list of each pay-per-use service, per day and month, cached tokens counted, prices with their date
    (`core/services/price_list.py`, corrected by the setting «Model prices»). The same list prices the calls that reported no cost.
11. **Same faults elsewhere** (1.1): a refused voice key is kept as such until it changes; the setup opened again shows the voice as done (21d);
    a double press on a removal is one removal on every page of the modules; icon backgrounds checked on 96 pages in two themes.

Not here: installer (0, 1), Gemini by subscription (58), sign in with Google (78).

## 4. New feature checklist
1. Real job for the owner: choose who answers, listens and speaks without reading a manual; decide between subscription and pay per use.
2. Owner module (R1): Oracle (models), Echo (voice); the page is the SDK's.
3. Configuration: `thinking` of a step takes a level; no new setting, no env.
4. Push or poll: lists are read when opened.
5. Who confirms: every change is the owner's; nothing is filled in a list he touched.
6. WebUI: one element; Telegram: unchanged (`models_choose`).
7. Stop, correct, undo: what is removed can be added again from the same window.
8. Docs: hestia-oracle, hestia-echo, hestia-webui, hestia-shared, swagger, DESIGN-SYSTEM, flow map, ARCHITECTURE.
9. Texts: English wrapped in `tr`, Italian in the catalog.

## 5. Acceptance criteria
- Each row of §1 tried on a running copy, with pictures looked at on computer and phone, light and dark.
- Setup: Models, Listening and Voice are the same element; a list nobody touched fills itself with what is connected.
- Ollama removed → «Connect» → there again, with its type.
- A cloud service without key is never called and reads as not available.

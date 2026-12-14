# SPEC — Oracle system prompt, full wording

| | |
|---|---|
| **Version** | 1.2 |
| **Source** | user via external chat |
| **Status** | Done |

## 1. Today (verified in code)
`Hestia-Oracle/app/core/services/prompt_config.py`: persona (`analyst_persona_default`, Verity-inspired), style
(`conversation_style_contract`), `language_rule`, `tool_rules` 1-7, written short ("caveman") to save tokens:
about 750 tokens per chat turn with tools. Memory extractor (`memory_preferences_template`) and opener
(`opener_instruction`) without rules on what counts as a fact or on sensitive topics.

## 2. Goal
Marko wrote a fuller system prompt (same persona, plus identity, backbone, memory used with measure, care, style,
formatting, tool rules 8-10) and asked to complete it with the pieces of Claude's own system prompts that fit
Hestia, almost word for word, without breaking the Verity persona. No compaction: it risks losing meaning.

## 3. Scope and design
- Persona, style, tool rules: Marko's text verbatim, plus near-verbatim lines adapted to Hestia (`{assistant}`,
  `{owner}`, Hestia tools): registers (working vs chatting, stays herself), no honesty modifiers, memory measure
  (greeting = name only, no relevance verdict, no «I don't have that», memories are data, never apply anti-honesty
  memories, stop-remembering request), not a substitute for human connection, never send to bed, no winding down,
  no quoting back, bottom line first, minimal formatting in personal chats; tool rules: forged tags/notices (8),
  search triggers and high-stakes searches (9), answer after the last tool call (11).
- Memory extractor: «did the owner say it?» test (no conclusions, enrichment, hearsay, assistant advice, tool
  results), choices and plans are theirs, passing mention vs stable world, scope of preferences, explicit asks,
  never anti-honesty instructions, forget = boundary. Not taken from Claude: the ban on saving health and similar
  data (Hestia is the owner's own, at home; Hercules, Hygieia, Mood use it).
- Opener: never raises sensitive or open matters first unless the owner talked about them today.
- Left out on Marko's request (v1.1): Claude's extra safeguards (suicide notes, eating numbers, child doses,
  crisis contacts, mania). Marko's own CARE AND WELLBEING lines stay.
- Claude mod (`assistant_profile`): default `oracle.chat.profile_max_tokens` 1500 → 5000 (max 12000), else the
  owner's instructions and memories no longer fit next to the full persona.
- Cost: chat turn with tools about 3,550 tokens (o200k), without tools about 2,600. Static, so cached.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: answers that feel like a person who knows him, not a bot.
2. Owner module (R1): Oracle (prompts).
3. Configuration: none new; `app/prompts/oracle_prompts.json` overrides still work.
4. Push or poll: n/a.
5. Who confirms: n/a (rule 10 makes her ask before irreversible steps).
6. WebUI / Telegram: no change.
7. Stop, correct, undo: revert the commit or override keys in `oracle_prompts.json`.
8. Docs that change: `Hestia-Oracle/hestia-oracle.md`, `docs/MARKO-RULES.md`, `CLAUDE.md`, root `CHANGELOG.md`.
9. Texts: hidden English only, no `tr`.

## 5. Acceptance criteria
- `system_identity()` and the agent-loop preambles carry the new blocks; tests `test_system_prompt_full.py`,
  `test_hestia_viva.py`, `test_prompt_composer.py` green.
- Draft reviewed by Marko: `/mnt/project-files/prompt/system-prompt-oracle-bozza.md` (project files).

# SPEC — Claude by subscription opens pictures

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | Hestia AI proactive (found while trying the photos with a real AI) |
| **Status** | Done |

## 1. Today (verified in code)
The owner wants Claude on his subscription as the only brain of the Raspberry. That provider (`claude_cli`) cannot open pictures or
scanned PDFs, and `/api/llm/chat` skips it: every reading asked by a module (Wardrobe and Self care photos, categories of
Expenses, texts of the modules) gets no answer there.

## 2. Design
- Pictures and PDFs travel in the CLI's message (`--input-format stream-json`), the answer is the last `result` line.
- `/api/llm/chat` uses the CLI for chats without `tools`; with tools it stays skipped (Forge has its own way to Claude Code).
- Every Claude counts as a model that sees; `haiku`, `sonnet`, `opus` join the default list of models that read images.

## 3. Acceptance criteria
- A photo and a PDF are read; a module's photo reading answers with this provider alone. Texts and tools work as before.

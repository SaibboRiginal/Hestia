# SPEC — Photos and files to the right place

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat, 2026-12-23 and 2026-12-24 |
| **Status** | Go given 2026-12-24; merged only after 1.1.0 is published |

## 1. Today (verified in code)
- A chat photo reaches Wardrobe or Self care only when the message has one of their words («new item», «cream»): a photo has no
  text to look in. Without words it is described and goes only in the search archive of the chat, text only: the original is lost.
- Expenses takes one file, the bank statement PDF. A photographed receipt goes nowhere.
- Documents (Calliope) keeps originals in folders, but only what is uploaded from its page.

## 2. Goal
The owner sends a photo or a file, also without a word. Hestia understands what it is, keeps the original, puts what she read in the
right area and shows it, with «Undo» and «Change place».

## 3. Scope and design
1. **Contract** (`attachment_handlers`, generic, Oracle knows no domain): a module adds `about` (what belongs there, English), and if
   it wants them read by Oracle `fields`; `keep: true` = also searchable from the chat. The answer may add `read: false` (nothing usable
   in the file: the normal answer follows), `title`, `undo {method, path, query}` and `more [{tool, args, label}]` (one-tap next steps).
2. **Oracle `core/document/filing.py`**: words first, as today; otherwise one look of the documents model chooses a place among those
   declared. A question about the file («what do you think of this jacket?») files nothing. Sure → done at once; unsure → the normal
   answer, with the places as buttons. Nothing recognised (a view, people) → as today.
3. **Undo and change**: the filing is kept in Archive (`oracle-store`, kind `filing`). Tools `file_undo`, `file_move`: the buttons use
   them and so does the chat («no, it is an expense»). A move writes in the new place before undoing the old one.
4. **Expenses**: receipt → shop, date, total, category, with its picture on the transaction. The same payment already there (mail, phone,
   statement) is not written twice; a statement or a phone notice that comes later is linked to it, counted once.
5. **Documents**: bills, contracts, warranties, reports → original in a folder by kind, with who, amount, due date. A due date ahead → button
   «Remind me», two days before.
6. **Wardrobe, Self care**: as they were, plus `about`, `undo`, `read`.
7. Several photos together (Telegram album, several files from the site): one at a time, the caption is for all.

8. **Claude by subscription** (the brain the owner plans): it could not open pictures, and the modules' photo readings
   (`/api/llm/chat`) skipped it. Pictures and PDFs now travel in the CLI's message (`--input-format stream-json`); a chat without
   tools goes through it too, with tools it stays skipped.

Who decides: the owner chose «saved at once, with Undo» (2026-12-24). Nothing leaves the house (R10).

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: asked twice.
2. Owner module (R1): each area keeps its own things; Oracle only looks and hands over.
3. Configuration: none.
4. Push or poll: the owner sends it.
5. Who confirms: see above.
6. WebUI and Telegram: buttons under the answer on both.
7. Stop, correct, undo: `file_undo`, `file_move`, words in chat.
8. Docs that change: oracle, plutus, calliope, wardrobe, hygieia, telegram, webui, ARCHITECTURE, AI-GUIDE, flow map, swagger.
9. Texts: English, Italian catalogs.

## 5. Acceptance criteria
- Receipt, garment, cream, bill without a word → the right area, on site and Telegram; undo leaves nothing behind.
- The same receipt twice, or already told by the bank, is one expense.
- A question about a photo files nothing. A model that does not answer → the answer of today.

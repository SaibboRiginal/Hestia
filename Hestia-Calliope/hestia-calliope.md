# Hestia-Calliope 📄

**Role:** Real documents («Documents», Cindy 21) — the assistant writes a small HTML draft, Calliope makes a PDF, a
Word or an Excel file with one of three shared themes, checks it and keeps it
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · reportlab · python-docx · openpyxl · pypdf
**Port:** 19027 · Dossier: `docs/work/2026-10-24-whole-cindy-brainstorm/` (W5)

---

## Responsibility

- Draft: `h1–h3, p, ul/ol/li, table/tr/th/td, b/strong, i/em, br` (plain text = paragraphs on blank lines). One parser
  → blocks; the three renderers read the same blocks, so the formats say the same thing.
- Themes `classic` (Times, blue), `modern` (Helvetica, teal, default = Themis `calliope.theme`), `sober`
  (Helvetica, grey). PDF: A4, title and date on top, page numbers. Excel: every table is a sheet named by the heading
  before it, numbers as numbers (Italian decimals), header row frozen; the rest goes to a «Notes» sheet.
- **Final check** before delivering: the file opens again, has pages/sheets, contains the title (PDF/Word) and every
  `must_contain` text. A failed check returns `created: false` with what is missing and keeps nothing.
- Files in Archive blobs (`owner_module: calliope`), records in Archive `office-store` (kind `document`).
  Tool answers carry `display.files` (`hestia_common.display.file`): Telegram sends the file under the card.
- Export/import section `documents` (with the files).

## API (`/api/office`)

`GET/POST /api/office` `{title, html, format pdf|docx|xlsx, theme?, must_contain?}` · `GET /{id}` ·
`GET /{id}/file` (download) · `DELETE /{id}` (for good). List: `?trash=true` adds the trash; it always carries `folders`. For the WebUI page:
`GET /{id}/b64` (`{name, mime, data_b64}`).

## Tools (Telegram area «Documents»)

`document_create`, `document_created_list`, `document_created_send`, `document_created_delete`, `document_read`, `document_move`, `document_rename`.

## WebUI plugin

Page **Documents** (`calliope-docs`, a file explorer: see below). Built from `ui/` in the image (`hestia_common.module_kit` `kit.webui`).

## Tests

`Hestia-Calliope/tests/test_calliope.py` (every format × theme, check, blobs, endpoints).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Search everything (2026-11-28)

Provider «Documents» for the WebUI «Search everything» box: `GET /api/office/search/items?q=` (documents made by the assistant, by title and file name). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### File explorer (2026-12-22, dossier `docs/work/2026-12-22-pages-redesign` §3.2)

- The page (`ui/src/explorer.ts`) works like the computer's explorer: folders in the side bar (`host.side`), back/forward/up, path, search in
  the folder and in the ones inside, «List»/«Icons» and column order (both remembered), several files chosen with Ctrl/Shift, right button or long touch,
  rename in place, drag from the computer (15 MB each) and from folder to folder, preview on the right, pages read in the site, keyboard.
- Records of `office-store`: `document` (+ `folder`, `by` assistant|owner, `updated_at`, `trashed_at`), `folder` {name, parent, trashed_at},
  `text` (the HTML a document was made from, same id: what `document_read` gives back).
- Trash: nothing leaves it by itself; a folder goes and comes back with its content; `DELETE /{id}` and `DELETE /trash` are for good.
- `core/preview.py`: pages as JPEG (`/{id}/pages`, `/{id}/picture?page=&width=`) with PDFium; Word, Excel and texts are laid out with the module's own
  PDF renderer, so the preview shows the content, not Word's exact layout. Pictures stay in memory only.
- API: `POST /upload`, `POST /folders`, `POST /entries/move|trash|restore` (documents and folders together), `PATCH /entries/{id}`, `POST /{id}/copy`,
  `POST /{id}/send` (Hermes event with `files`, `_origin` telegram: Telegram sends the file under the message).
- Tools: `document_create` takes `folder` and `document` (new content, same place and id); new `document_read`, `document_move`, `document_rename`;
  `document_created_delete` puts in the trash. Every tool finds a document by id or title.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

A document is found in the owner's words (`hestia_common.search.named`); more than one match is listed back.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): the same bytes are one file in Archive: a file goes only with the last document that holds it; PDFs write every European letter (Liberation fonts in the image) and skip pictograms; a cell can hold paragraphs, loose HTML is read; phone and card numbers stay as written in Excel and «650,00» passes the final check; a table taller than a page is split; downloads keep any letter in the file name; old Windows texts are read.

**2026-12-24** (dossier `docs/work/2026-12-24-photos-to-the-right-place`): papers photographed or sent in chat. Oracle sees that it is a
bill, a contract, a warranty, a medical report… and reads the fields; `POST /api/office/attachments` (`core/papers.py`) keeps the original in the
folder of its kind (made when missing), with `facts` {kind, from, date, amount, currency, due, summary} on the `document` record: shown beside the
preview, given by `document_read` and `document_created_list`, found by the search. A date ahead → the answer offers «Remind me on …» (`reminder_add`, two
days before at 9). The very same file is not kept twice. Undo deletes it for good.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»; file sizes come from the SDK (`bytes`).

- **What is open, for the assistant** (2027-01-01): the pages tell the site the document or the folder chosen (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.

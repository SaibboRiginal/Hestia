# SPEC — Installing and linking, everything from the page

| | |
|---|---|
| **Version** | 1.3 |
| **Source** | user via external chat |
| **Status** | In progress: built, their look waits for the owner's choice |

## 1. Today (verified in code)
- The installer asks nothing and prints in a console for up to an hour; a wrong guess means «run it again with…».
- The site is http only. A browser gives the microphone only to https or to the computer itself (`localhost`): from any
  other computer of the home, dictation and «Talk» cannot work, and nothing says why.
- «Machines» asks for a raw command typed in a terminal, in English; its words are not understood.

## 2. Goal
One command starts; everything else is a step in a page, with a button for each thing that goes wrong. A computer is
linked with one file to open. The microphone works on every computer of the home.

## 3. Scope and design

### 3.1 The safe address (https)
- The WebUI serves https by itself, next to http, on the container's port 19443. No proxy in front: who is at home keeps
  being recognised by the real address of the connection.
- Hestia makes her **own authority** once (`/app/data/https`, key readable only by its owner) and signs one certificate per
  name or address of home. The authority can vouch **only** for home names and private networks (name constraints): whoever
  stole its key could not pretend to be another site.
- Every computer trusts it once, from the page `/secure`: on Windows a file to open and one «Yes», on Apple a profile, on
  Linux the certificate. Page and file answer only at home. Phones use the app, already on a safe address.
- From then on the site opened on http goes by itself to https; where the certificate is not trusted it stays on http and
  works as before. Where the microphone is missing, the button leads to `/secure` and then back.
- The installer opens 443 and 80 when nobody uses them (address without a number), otherwise https stays on 19443. An
  update from the page never touches them: the defaults in the compose file cannot collide with anything.
- A home that had made its https by hand (container `hestia_https`, Caddy): its authority is **kept**, so computers that
  trusted it have nothing to do; the container goes, its folder and volume stay. If it cannot be read, nothing changes.
- Certificate failure of any kind = http only, as before.

### 3.2 The installation in the page
The command starts a tiny page (before Docker exists) at the same address the site will have. Questions first, each with
the answer already chosen for that computer; then one progress (MB, time left); the site, the archive and the assistant
first, the rest after, while the owner already chats. A problem is shown there with its button. It resumes after a closed
page or a power cut. The console asks only the password, once. Same questions on Windows, Mac and Linux; the options of
the command stay for unattended use.

Built as version A of the drawings (one question at a time, the advised one), until the owner picks; the page is one file, so another
look does not touch the rest. Port 19099 and not the one of the site: the page stays open and alive while the site starts.
One server for every system (Python), the scripts stay the only ones that install. «Advise, then ask»: local models are
advised only with a graphics card.

### 3.3 Linking a computer
One file to open, with address and code inside; it also trusts the safe address and prepares the web search that starts
with the computer. At the end the page says «linked». Plain names («this is the home of Hestia», «you are here»).

Built (owner's choice: installation A, computers C). Page `/computers` in place of «Machines» and «Connection»; `/computers/link` asks
which computer and what it lends, `/link` is the same page for the other computer, open, where only the code is written. On
Windows the file (`GET /api/webui/link/file`) holds the certificate of home and one call of `install.ps1 -Join -Central`: with
`-Helper` only the reading of sites (Python and three folders, no Docker), otherwise the whole satellite. The Hub checks the
code when the file runs: one use, five tries, twelve hours, because Docker may ask for a restart in between. On Mac and Linux
one line to paste: a downloaded file there does not open with two clicks. A computer linked again takes the place of its silent line.

### 3.4 The phone that says whether he is home
Checked: an app that lives in the browser sees neither the Wi-Fi nor the notices of the phone in the background, so Hestia's
own app cannot do it. One free program (MacroDroid) and one link for each thing to tell, the key inside: nothing to compose.
The WebUI receives it, because the old address answered only on Hestia's own computer. «Out» needs the address from outside.
The line that explains the github.io address in the Google step was already there (dossier `2026-12-31-faults-of-1-2-0`).

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: talking to Hestia from any computer; installing without a console.
2. Owner module (R1): WebUI (its own door); installers.
3. Configuration: two infrastructure variables written by the installer (`HESTIA_HTTPS_PORT`, `HESTIA_HTTP_DOOR`); no switch.
4. Push or poll; automatic and manual: automatic.
5. Who confirms: the computer itself asks before trusting.
6. WebUI and Telegram: page `/secure`; nothing for Telegram (already https).
7. Stop, correct, undo: the certificate «Hestia Home» is removed like any other; deleting `/app/data/https` makes a new one.
8. Docs that change: `hestia-webui.md`, `SETUP.md`, `ARCHITECTURE.md`, `swagger.yml`, `.env.example`, `TESTING.md` no.
9. Texts: English in code, Italian in the catalog.

## 5. Acceptance criteria
- [x] https answers with a certificate the browser accepts once the authority is trusted, by name and by number.
- [x] The authority cannot sign for a site outside home (refused by OpenSSL).
- [x] A browser that does not trust it stays on http, sees the steps; one that does moves by itself and has the microphone.
- [x] A hand-made Caddy is replaced and a client that trusted its authority gets a valid answer, nothing to do again.
- [x] 443 taken by another program, or refused by the system: the site starts with https on 19443.
- [ ] `Hestia.cmd` opened on a real Windows; the profile on a real Mac.
- [ ] §3.4 tried with a real phone.
- [x] From nothing on Linux through the page alone, with the published images: talking after 45 s on a fast line, the rest after.
- [x] Internet missing, another Hestia on, wrong folder, start from nothing: solved in the page.
- [ ] The same on a real Windows (CI: the page with a stand-in, the script without doing anything), on the Raspberry.
- [x] §3.3 in a browser with a stand-in of the home: both ways, «linked», phone. File made by the real site.
- [ ] §3.3 on a real Windows, from the file to «linked».

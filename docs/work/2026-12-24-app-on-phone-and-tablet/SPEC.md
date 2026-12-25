# SPEC — Hestia on phone and tablet: installed, offline, recognised devices

| | |
|---|---|
| **Version** | 1.6 |
| **Source** | user via external chat (2026-12-24, go given the same day) |
| **Status** | Approved, trial on the owner's phone first |

## 1. Today (verified in code)
- `sw.js` caches the shell, the catalog and the plugin bundles, but a browser runs a service worker only on https or
  localhost: from `http://hestia.local:19015` on a phone nothing works offline.
- Only Hercules has a local copy and a queue (`Hestia-Hercules/ui/src/data.ts`).
- One access token for everybody (`TokenManager`), none asked on the home network (`LocalAccess`).
- The quick tunnel has a new random address at every creation; Telegram knows a public address only from the env.

## 2. Goal
The owner installs Hestia once on phone and tablet (Android, Chrome or Edge) and opens it at home, away or without
network, with every tap instant. No domain, no paid service. Each device is recognised, with its own access.

## 3. Scope and design
1. **One fixed address.** The app is published on GitHub Pages (`https://saibboriginal.github.io/Hestia/`): only the
   empty app, never data. It knows one or more addresses of Hestia (home, tunnel) and uses the one that answers.
   Home is plain http: the browser allows it from https with the «local network» permission (Local Network Access)
   for `.local` names and private addresses. Measured on Chrome 159: `fetch`, images and WebSocket work once
   granted; from the service worker it failed, so the sync runs in the page.
   The app carries no page of its own: it keeps those of the installed Hestia (signed list, each file checked), so pages
   and services always have the same version. Hestia proves who she is at each connection, with the address she was asked at.
2. **Connection state** always visible (at home · from outside · not connected, how many things wait), one action
   «Connect me»: home, then the last tunnel, else Telegram with a ready start command; the new address arrives by
   link and by Web Push, signed with the key exchanged when the device was approved. The home address can be edited.
3. **Shared local copy and queue** in the WebUI's one door for module calls (`PluginsService.call`), so no page is
   rewritten: with a slow or missing network a page opens with the last answer kept on the device and reads itself
   again when the real one arrives. A write the module lists waits on the device and leaves by itself, in order, with
   an id (sending twice does it once) and the time it really happened. What was not opened for longest leaves first,
   over 500 MB (fixed). The app also takes by itself what every page reads when it opens, for today and tomorrow, and a
   page draws as done what still waits. Hercules keeps its own copy of a live session, which already works this way.
   The owner's look (theme, style, characters, favourites, order) lives in Themis and is part of the copy, read before
   the first drawing: every device looks the same at once.
   **Never kept on the device: expenses, costs, bank data**; a module declares what may be kept, and without a
   declaration nothing of it is. Prices inside the other modules are taken out before writing.
4. **Devices**: a key pair made on the device, not exportable; the server keeps the public part. List with client
   type (app, site, Telegram), place, last access, permissions; block and remove. A new device is approved with a
   matching number, once, at home too; from outside, or when approving from Telegram, also with the code of an
   authenticator app (TOTP, checked here). Recovery codes. «I lost a device» blocks it, stops Telegram commands and
   closes the tunnel; blocking asks no code, reactivating does.
5. The home page of the app and the pages of the day belong to the task «the day in one tap».

### Access, how it works (step B)
- **The app** (https address): ECDSA P-256 key made with WebCrypto, not exportable, in IndexedDB. Every request is signed
  (method, path, body hash, time, one-use number): nothing copied from the wifi can be used again. The chat's WebSocket
  opens with a one-use ticket asked with a signed request; pictures are fetched signed, then shown.
- **The site at `http://hestia.local`**: the browser has no WebCrypto on plain http, so that device gets a long random
  secret of its own instead of a key (only its hash is stored). Weaker than the app: said on the devices page.
- `DeviceRegistry` in the WebUI backend, stored next to `token_state.json`; used by `TokenAuthMiddleware` and `ChatHub`
  in place of «home = free». The link of Telegram approves the device that opens it (with the code), it no longer is a
  token for everybody. Mini App sessions stay.
- CORS and Local Network Access: the fixed address becomes an allowed origin, always with a signed request.
- First device ever, or no device left: approved from the machine Hestia runs on (installer) or with a recovery code,
  so an update never locks the owner out.

Limits told to the owner: the copy on a stolen device is erased only when it is online again; the home wifi is http,
so who is already in the network can read the traffic; a bot cannot know from which device Telegram is used.

### The other doors of the house

Recognising devices is worth nothing if the rest of the house stays open: until now every module published its port on
the home network, and the Hub (`19001`) hands over anything to whoever asks. So:

- `docker-compose*.yml` publishes every port on `127.0.0.1` only. The home network sees the site (`19015`) and the Hub's
  second door (`19031`), which answers only to machines linked with a pairing code (`Hestia-Hub/src/modules/door.py`);
- a satellite opens no module port: the central one reaches its modules through that door, at an address with a key made
  from the pairing token;
- the site's internal calls (`/api/webui/admin/*`, `/api/notify`, `/api/settings/*`, `/api/ai/mcp`) answer only to
  Hestia's own containers (`LocalAccess.IsInside`), no longer to the whole home network.

### Order
A. Trial page at the fixed address (install, home over wifi, offline, shortcuts, notification, link from Telegram).
B. Devices and access. C. Local copy and queue. D. «Connect me». E. The real app replaces the trial page.

If the trial fails on a real phone: the same pages inside an Android app.

## 4. New feature checklist
1. Real job: use the day's pages from the phone, anywhere. 2. Owner module: WebUI (devices, connection); each module
declares its offline data. 3. Themis: length of the access. 4. Push (Web Push) for the new address.
5. The owner approves devices; the assistant never does. 6. WebUI page «Devices», Telegram «connettimi».
7. Block and reactivate; every queued write has an undo. 8. hestia-webui.md, SETUP.md, swagger. 9. `tr` + catalog.

## 5. Acceptance criteria
- On the owner's OnePlus and Samsung: installed app opens in airplane mode and reaches Hestia on the home wifi.
- A blocked device is refused at once, at home and from outside; a copied request cannot be used again.
- No expense, cost or bank row is found in the browser storage.

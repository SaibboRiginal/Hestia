# SPEC — Devices: asked once, recognised for good

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (2026-12-31) |
| **Status** | Corrections done; the new parts (§4) wait for the owner's choice |

## 1. Before (verified in code)
- Approving from outside, letting a blocked device in and resuming Telegram always wanted the authenticator's code, also
  with none linked: no way forward.
- The browser deleted its secret at any 401, also a module's own; a tab opened before the recognition deleted the secret
  the other tab had just received, so every new tab asked again as a new device.
- http, https and each address keep separate storage: one computer, several lines. Asking again always made a new line.
- A page closed between approval and answer left a line that belonged to nobody.
- Telegram offered a login code that opens nothing once a device is recognised.
- A tablet that shows the «desktop site» was listed as a computer.

## 2. Goal
A device is approved once and stays that one. The code is asked only of who has an authenticator.

## 3. Design
See `Hestia-WebUI/hestia-webui.md`, «Devices and access». The hardware (MAC) address is not readable by a web page.
Rules kept: nobody not recognised can approve; the session inside Telegram cannot approve without the code; blocking closes
every way in of the device; the cookie opens nothing by itself.

## 4. New parts proposed, not built
Second confirmation away from home without an authenticator; link that opens Telegram; who is online now; notice with
the buttons.

## 5. New feature checklist
Corrections only: no new setting, no new module. Docs: hestia-webui.md, hestia-telegram.md, SETUP.md, swagger. Texts via `tr`.

## 6. Acceptance criteria
`tools/cloud_test/flows_devices.py` all right; in a browser: old tab, new tab, lost storage, reload while waiting.

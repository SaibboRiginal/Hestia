# SPEC — Devices: asked once, recognised for good

| | |
|---|---|
| **Version** | 2.0 |
| **Source** | user via external chat (2026-12-31) |
| **Status** | Built; the owner's real run pending |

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

## 4. New session like Google (v2.0)
The owner: as Google does it, with no accounts, no email and no password; the only services are Telegram and a free
authenticator app. What Google does ([prompts](https://support.google.com/accounts/answer/7026266),
[2-Step Verification](https://support.google.com/accounts/answer/185839)) and what it became here:

| Google | Hestia |
|---|---|
| Prompt on a phone already in: device, place, yes or no | Notice on Telegram and window on every open page: name, at home or outside |
| Number to match | Always: three numbers on Telegram, the wrong one refuses |
| «No, it's not me» | «It is not me», and «Block it» under every entry |
| Second step, then the device is trusted | Authenticator's code typed on the new device, once; nothing without an authenticator |
| «Try another way», backup codes | Recovery codes |
| List of devices and sessions | «Devices and access», with who is online now, and links that open the app and the bot |

## 5. New feature checklist
No new setting, no new module; Hermes gains `_optional`. Docs: hestia-webui.md, hestia-hermes.md, hestia-telegram.md, SETUP.md, swagger. Texts via `tr`.

## 6. Acceptance criteria
`tools/cloud_test/flows_devices.py` all right; in a browser: old tab, new tab, lost storage, reload while waiting; with a Telegram
stand-in: right number, wrong number, «It is not me», «Block it», code asked once.

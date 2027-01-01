# PROGRESS

## 3.1 Safe address
- [x] Authority, certificates per name, https next to http (`HomeCertificate.cs`, `Program.cs`)
- [x] `/secure` page, file for Windows / Apple / others, automatic move to https, microphone buttons
- [x] Compose ports, `install.sh`, `install.ps1`: doors 443/80, hand-made Caddy taken over, fallback
- [x] Tried: browser with and without trust, takeover of a real Caddy container, door taken, door refused
- [ ] Not tried: real Windows (`Hestia.cmd`, `install.ps1` takeover), real Mac

## 3.2 Installation in the page
- [x] Drawings, three versions: waiting for the owner's choice (built: A)
- [x] Page, server, answers, progress, problems with buttons, resume; base first, the rest after; strip on the site
- [x] Linux from nothing with the published images; `tools/release/page_check.py` in CI on the three systems
- [ ] Real Windows with the restart of WSL2, Raspberry from another device with the code

## 3.3 Linking a computer
- [x] Drawings, three versions: waiting for the owner's choice
- [x] File with address and code, «linked» at the end, texts of `link.py`, new page in place of Machines (C), tried in a browser with a stand-in
- [ ] The file on a real Windows, up to «linked»

## 3.4 Smaller ones
- [x] Google step line (already there), Android phone with ready links
- [ ] Not tried: a real phone with MacroDroid

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../../docs/assets/banner-dark.png">
    <img src="../../docs/assets/banner-light.png" alt="Hestia" width="100%">
  </picture>
</p>

# Hestia in Claude

<img src=".claude-plugin/icon.png" alt="" width="64" align="right">

A band above Claude's prompt that turns **Claude into Hestia only when you want**. Off by default: nothing of
Hestia reaches your chats and it costs no context. Switch it on and Claude speaks with Hestia's personality,
your tone and instructions, and what Hestia remembers about you — the same things Hestia uses herself, read
live from your Hestia. What Claude learns about you goes back into Hestia's memory.

| Mode | What Claude gets |
|---|---|
| **Off** (`off`) | nothing: plain Claude, Hestia's tools refused |
| **Claude** (`tools`) | Hestia's tools (development tasks, system health, settings proposals, memory), Claude's own voice |
| **{your assistant}** (`on`) | the tools, plus the assistant's personality, your instructions and a short memory digest |

The band is one row: the mark, who answers, the state (green, amber or red dot), the buttons. `/hestia help` explains each one.

«Hestia» on the band is the app; your assistant is called by the name you gave it.

The state is a summary: *All fine*, or only the parts to fix (press it for the details). When something is wrong
**Fix** appears, or **Start** if Hestia does not answer: Claude looks for the fault on the computer it runs on and starts or
restarts Hestia's containers. It asks before anything else (updates, settings, code) and never deletes data. Claude Code must run on
Hestia's own computer for this.

Every button asks for a confirmation first, so a press by mistake does nothing.

Buttons: **Remember** (Claude saves the lasting facts of this chat into Hestia), **Memory**, **Development**.
**Switch it on in a new chat**, without touching the others:

- start the message by calling your assistant: «Hi Nova, …», «Ciao Hestia, …» or just «Hestia, …». It is on before Claude reads the
  message. It happens only in a chat where you have not chosen yet, and «Hestia does not start» does not count: that talks about the app.
- or send `/hestia`: on; again: off.

Type `/hes` and Claude lists every choice with what it does: `/hestia-remember`, `-memory`, `-status`, `-development`, `-fix`, `-tools`, `-help`.

The long form still works: `/hestia on · tools · off · remember [fact] · memory [words] · status · development · fix [what is wrong] · import-memory · refresh · help`
(the words of your language work too, e.g. `/hestia strumenti`). The band's texts follow Hestia's *Language* setting
(read from Hestia the first time it is switched on; Italian until then).
`import-memory` shows the personal facts in Claude's own memory and saves them into Hestia only after your ok.

## Install

Needs Claude Code 2.1.299 or later (the first version that draws this band). In a Claude Code session:

```
/plugin marketplace add SaibboRiginal/Hestia
/plugin install hestia@hestia
```

From a shell: `claude plugin marketplace add SaibboRiginal/Hestia` then `claude plugin install hestia@hestia`.
Claude app: Settings → Plugins → **Add** → Add marketplace, address `SaibboRiginal/Hestia` → install **hestia**.

The install asks for **Hestia address** (`http://localhost:19015` when Claude runs on Hestia's own
computer, else your public address, e.g. `https://hestia.example.org`, with nothing after it; change it later with
`/plugin configure hestia@hestia`) and the starting mode. The band is drawn by Claude Code (terminal, and the Code tab
of the desktop app); a plain claude.ai chat draws no band, there use the connector and `claude-plugins/claude-ai`.

`localhost` works only in a **local** session on Hestia's own computer. The Claude app's *Add custom connector* window refuses
it, because connectors start from Anthropic's servers: cancel it, or give a public `https://` address there for cloud sessions.

The first time, switch Hestia on and press **Connect** on the band: your browser opens Hestia's consent page (*Accessi AI*):
press *Consenti*. You can revoke it there at any time.

## Privacy

The plugin talks only to **your own** Hestia, at the address you give, through Hestia's MCP door with the
OAuth grant you approve. It sends nothing anywhere else and stores nothing outside Claude's own session
state, except your language and your assistant's name, kept in the plugin's own store on your computer. While the mode is *off* it makes no network call at all. Notes Claude saves are listed on Hestia's
*Memoria* page, where you can delete them.

## Develop

```
claude --plugin-dir claude-plugins/hestia     # run it from the repo
claude plugin validate claude-plugins/hestia
claude plugin test claude-plugins/hestia
```

Design and decisions: `docs/work/2026-10-30-hestia-in-claude/SPEC.md`.

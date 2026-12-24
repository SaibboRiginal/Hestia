// «hestia» mod: Hestia inside Claude, only when you switch her on.
// SPEC docs/work/2026-10-30-hestia-in-claude. One door: Hestia's MCP (OAuth on «Accessi AI»); the mod holds no
// logic of Hestia's own, it switches, draws and forwards. Persona, instructions and memory come from Oracle's
// tool `assistant_profile`, so changing them in Hestia changes Claude at the next turn.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { HestiaAction, HestiaAsk, HestiaMode, HestiaPane, HestiaProfile, HestiaRow, HestiaStatus, HestiaVoice } from '../types'
import * as it from '../locales/it'

const mode = atom({ plugin: 'hestia', key: 'mode' } as const, null)
const profile = atom({ plugin: 'hestia', key: 'profile' } as const, null)
const status = atom({ plugin: 'hestia', key: 'status' } as const, null)
const notes = atom({ plugin: 'hestia', key: 'notes' } as const, 0)
const pane = atom({ plugin: 'hestia', key: 'pane' } as const, null)
const busy = atom({ plugin: 'hestia', key: 'busy' } as const, '')
const voice = atom({ plugin: 'hestia', key: 'voice' } as const, null)
const asking = atom({ plugin: 'hestia', key: 'asking' } as const, null)

const PANE = 'hestia-pane'
// One word each: off, or who answers. The assistant is `{assistant}`, the name the owner chose.
const MODES: { id: HestiaMode; label: string }[] = [
  { id: 'off', label: 'Off' },
  { id: 'tools', label: 'Claude' },
  { id: 'hestia', label: '{assistant}' },
]
const PANES: Record<HestiaPane, string> = { memory: 'Memory', status: 'Status', development: 'Development', help: 'How it works' }
// Each choice is also a command of its own, so typing «/hes» lists them all with what they do.
const SHORTCUTS: { verb: string; does: string; hint?: string }[] = [
  { verb: 'remember', does: 'Saves in the memory of {assistant} the lasting facts of this chat, or the one you write', hint: '[fact]' },
  { verb: 'memory', does: 'What {assistant} remembers about you', hint: '[words]' },
  { verb: 'status', does: 'Says whether all of Hestia works' },
  { verb: 'development', does: 'The latest changes to Hestia that were asked for' },
  { verb: 'fix', does: 'Claude finds what is wrong with Hestia and repairs it', hint: '[what is wrong]' },
  { verb: 'tools', does: 'Claude keeps answering, and can use Hestia' },
  { verb: 'help', does: 'How it works' },
]
const COMMANDS = 'on · tools · off · remember · memory · status · development · fix · import-memory · refresh · help'

// Texts people read: English here, translated by the owner's language (Hestia's «Language» setting, carried by
// `assistant_profile`); Italian until Hestia has answered once, like hestia_common.i18n.
const CATALOGS: Record<string, { messages: Record<string, string>; words: Record<string, string[]>; greetings: string[] }> = { it }
const FALLBACK: HestiaVoice = { language: 'it', name: 'Hestia' }

// `{assistant}` is always filled; the other holes come from the caller.
export const tr = (lang: HestiaVoice, text: string, holes: Record<string, string | number> = {}): string => {
  const out = CATALOGS[lang.language.slice(0, 2)]?.messages[text] ?? text
  const all: Record<string, string | number> = { assistant: lang.name, ...holes }
  return out.replace(/\{(\w+)\}/g, (hole, k: string) => (k in all ? String(all[k]) : hole))
}

// What the owner typed after /hestia, in English or in any language with a catalog.
export const verbOf = (typed: string): string => {
  const w = typed.toLowerCase()
  for (const cat of Object.values(CATALOGS)) {
    for (const [verb, said] of Object.entries(cat.words)) if (said.includes(w)) return verb
  }
  return w
}

// The first message that calls the assistant by name switches her on: «Hestia, …», «Ciao Hestia …». Without a greeting the
// name must be set apart («Hestia non parte» talks about the app, not to it).
const GREETINGS = ['hi', 'hello', 'hey', 'ok', 'good morning', 'good evening']
const HUMAN = ['composer', 'bridge', 'sdk', 'unclassified']
const literal = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
export const callsHer = (text: string, name: string): boolean => {
  const hello = [...GREETINGS, ...Object.values(CATALOGS).flatMap(c => c.greetings)].map(literal).join('|')
  const who = `(?:${literal(name)}|h?estia)`
  return new RegExp(`^\\s*(?:(?:${hello})[\\s,!]+${who}(?![\\p{L}\\p{N}_-])|${who}\\s*(?:[,;:!?…]|\\.(?!\\S)|$))`, 'iu').test(text)
}

// The language and the assistant's name, kept across sessions so the band is right also before Hestia is on.
const VOICE_KEY = 'voice'
async function langOf($: EngineInterface): Promise<HestiaVoice> {
  return (await read($, voice)) ?? FALLBACK
}

async function recallVoice($: EngineInterface): Promise<void> {
  try {
    const kept = (await $.store.get(VOICE_KEY)) as Partial<HestiaVoice> | undefined
    if (typeof kept?.language !== 'string' || typeof kept.name !== 'string' || !kept.name) return
    const known: HestiaVoice = { language: kept.language, name: kept.name }
    await update($, voice, now => now ?? known)
  } catch {
    // No store: the band speaks with the defaults until Hestia answers.
  }
}

async function keepVoice($: EngineInterface, fresh: HestiaVoice): Promise<void> {
  const known = await read($, voice)
  if (known?.language === fresh.language && known.name === fresh.name) return
  await update($, voice, () => fresh)
  try {
    await $.store.set(VOICE_KEY, fresh)
  } catch {
    // Not kept: read again from Hestia next time.
  }
}

// The profile's own `name`; a Hestia without that field still says it in the profile's contract.
export const nameOf = (out: Record<string, unknown>): string =>
  (String(out.name ?? '') || /YOU ARE (.+?) INSIDE CLAUDE/.exec(String(out.text ?? ''))?.[1] || '').trim() || FALLBACK.name

const PROFILE_TTL_MS = 10 * 60 * 1000
const STATUS_TTL_MS = 60 * 1000
const ACCENT = '#C9793A'
const GREY = '#8A8F98' // icons: one grey that reads on both themes
// Hestia's mark, the same as the WebUI's <hx-logo>: the hearth seen from above.
const logo = (ring: string, fire: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="20" height="20">` +
  `<circle cx="16" cy="16" r="12.5" fill="none" stroke="${ring}" stroke-width="3"/><circle cx="16" cy="16" r="5.5" fill="${fire}"/></svg>`
// The state's dot, drawn: the desktop app has shown a coloured text as nothing.
const DOTS: Record<string, string> = Object.fromEntries(
  Object.entries({ success: '#3FA66A', warning: '#D99A2B', error: '#D9534F' }).map(([tone, fill]) => [
    tone, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8" width="8" height="8"><circle cx="4" cy="4" r="3.5" fill="${fill}"/></svg>`,
  ]),
)
const LOGO = logo('#C9793A', '#E9A15B')
const LOGO_OFF = logo(GREY, GREY)
// The WebUI's stroke icons (icon.component.ts): bookmark, brain, pulse, code.
const icon = (path: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="${GREY}" ` +
  `stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`
const ACTIONS: { id: HestiaAction; label: string; icon: string }[] = [
  { id: 'remember', label: 'Remember', icon: icon('M6 3h12v18l-6-4-6 4z') },
  { id: 'memory', label: 'Memory', icon: icon('M9 3a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a2 2 0 0 0-3-2zM15 3a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1') },
  { id: 'status', label: 'Status', icon: icon('M2 12h4l3-8 4 16 3-8h6') },
  { id: 'development', label: 'Development', icon: icon('M16 18l6-6-6-6M8 6l-6 6 6 6') },
]
// What people call each part, as hestia_common.areas.MODULE_LABELS; a part with no name here keeps its own.
const PARTS: Record<string, string> = {
  hub: 'System map', archive: 'Archive', argus: 'System health', athena: 'Thoughts', chronos: 'Agenda',
  hecate: 'Accounts and devices', hephaestus: 'Development', hermes: 'Notifications', iris: 'Email', metis: 'Improvement',
  oracle: 'Assistant', themis: 'Settings', mcp: 'Commands', echo: 'Voice', atlas: 'Web search', scout: 'House hunting',
  hercules: 'Training', hygieia: 'Self care', wardrobe: 'Wardrobe', plutus: 'Expenses', kairos: 'Deadlines',
  hera: 'People', demeter: 'Nutrition', lares: 'Home', apollo: 'Images', aphrodite: 'Look', calliope: 'Documents',
  psyche: 'Mood', webui: 'Site', telegram: 'Telegram',
}
// How far a change to Hestia is, as on Hestia's own Development page.
const JOBS: Record<string, string> = {
  new: 'new', proposed: 'to approve', scheduled: 'scheduled', queued: 'queued', running: 'in progress', reviewing: 'automatic review',
  waiting_limit: 'waiting for Claude’s limit', awaiting_review: 'changes to review', approved: 'being applied', merging: 'being applied',
  merged: 'applied', deployed: 'in use', failed: 'failed', rejected: 'rejected', rolled_back: 'undone', no_changes: 'no changes',
}
const partOf = (lang: HestiaVoice, name: string): string => tr(lang, PARTS[name.toLowerCase()] ?? name)
const stateOf = (lang: HestiaVoice, state: string): string => tr(lang, state === 'degraded' ? 'works badly' : 'does not answer')
const namesOf = (lang: HestiaVoice, st: HestiaStatus, room: number): string => {
  const names = st.bad.map(b => partOf(lang, b.name))
  return names.slice(0, room).join(', ') + (names.length > room ? ` +${names.length - room}` : '')
}
// The state in one sentence: all fine, or only what is wrong.
const summaryOf = (lang: HestiaVoice, st: HestiaStatus): string =>
  st.needsLogin
    ? tr(lang, 'Hestia is on: press «Connect» on the band.')
    : !st.online
    ? tr(lang, 'Hestia does not answer: it may be stopped. Claude can start it.')
    : st.bad.length
      ? tr(lang, '{up} parts of {all} work. To fix: {parts}', { up: st.all - st.bad.length, all: st.all, parts: namesOf(lang, st, 3) })
      : tr(lang, 'All fine: the {all} parts of Hestia answer', { all: st.all })
const DOUBLE_PRESS_MS = 700 // a double click on a button must not land on «Confirm»
// The «?» pane: the same things in full.
const HELP: { title: string; detail: string }[] = [
  { title: 'Off', detail: 'Plain Claude: nothing of Hestia comes in and its tools are blocked.' },
  { title: 'Claude', detail: 'Claude stays Claude, and can use Hestia: the memory, the state, the work on the code, the settings.' },
  { title: '{assistant}', detail: 'You talk with {assistant}: personality, your instructions, the memories about you, and all the tools of Hestia.' },
  { title: 'In a new chat', detail: 'Start the message with «Hi {assistant}» and it switches on by itself. Or send /hestia: on, and off again.' },
  { title: 'Remember', detail: 'Claude rereads this conversation and saves in the memory of {assistant} the lasting facts about you.' },
  { title: 'Memory', detail: 'What {assistant} remembers about you. You can also write a fact to save.' },
  { title: 'Status', detail: 'The parts of Hestia, and whether each one is on.' },
  { title: 'Development', detail: 'The latest changes to Hestia that were asked for, and how far they are.' },
  { title: 'Fix', detail: 'Appears when something is wrong, or as «Start» when Hestia is stopped: Claude finds the fault on this computer and repairs it.' },
  { title: 'Confirm', detail: 'The buttons always ask before doing anything: a press by mistake does nothing.' },
]

// A Hestia tool, from this plugin's server or one the user added by hand: same Hestia, same switch.
export const isHestiaTool = (name: string): boolean => /^mcp__[^_]*_*.*hestia.*__/i.test(name)

export const parseResult = (result: { content: { type: string; text?: string }[]; isError: boolean; structuredContent?: unknown }): unknown => {
  if (result.structuredContent && typeof result.structuredContent === 'object') return result.structuredContent
  const text = result.content.map(b => (b.type === 'text' ? b.text ?? '' : '')).join('')
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}


// How many facts a `memory_note` run by Claude has saved: some may be known already. An answer it cannot read counts as one.
export const savedBy = (result: unknown): number => {
  const inner = (result as { content?: unknown } | null)?.content ?? result
  const blocks = Array.isArray(inner) ? inner : [{ type: 'text', text: typeof inner === 'string' ? inner : JSON.stringify(inner ?? '') }]
  const out = parseResult({ content: blocks, isError: false }) as { saved?: unknown } | null
  return Array.isArray(out?.saved) ? out.saved.length : 1
}

// Claude Code asks for `<address>/mcp`: an address that ends with «/» or already with «/mcp» never answers.
export const goodAddress = (url: string): boolean => /^https?:\/\/[^\s/]+(?:\/.*[^/])?$/i.test(url) && !/\/mcp$/i.test(url)

// Hidden prompts Claude reads: English; Claude answers in the owner's language (the profile's language rule).
export const IMPORT_PROMPT =
  "Read your Claude memory about me (my personal CLAUDE.md in ~/.claude and your memory files). " +
  "Extract ONLY lasting personal facts about me: preferences, habits, constraints, people, plans. " +
  "No work, code, paths, client project names, secrets or passwords. " +
  "Show them as a numbered list, short sentences in the third person, and do NOT save them: wait for my ok. " +
  "On my ok call the Hestia tool memory_note (at most 10 facts per call, one per line, topic «claude memory»). " +
  "Talk to me in my language."

export const REMEMBER_PROMPT =
  "Save into Hestia (tool memory_note) the lasting facts about me that came up in this conversation: " +
  "short sentences in the third person, no temporary work, code or secrets. If there are none, say so in one line, " +
  "in my language."

// Claude looks after Hestia as its own app: where it lives, and what it must never touch.
const CARE =
  "Hestia is the owner's app: Docker containers labelled com.docker.compose.project (names hestia_*), usually on this " +
  "computer. Look with `docker ps -a` and `docker logs --tail 100 <container>`; the labels " +
  "com.docker.compose.project.working_dir and .config_files of a container say its folder and compose files. " +
  "If its tools answer, system_status and system_log say more. " +
  "Start a stopped container with `docker start`, unblock one with `docker restart`: the data stays. " +
  "Touch only Hestia's containers. Never delete containers, volumes, images or folders, never `down -v` or prune, " +
  "never read or print .env. Anything beyond start and restart (update, rebuild, re-create, settings, code): say what " +
  "and why, and wait for the owner's ok."

export const CARE_SECTION = "HESTIA ON THIS COMPUTER (when the owner asks to start, check or repair it):\n" + CARE

export const fixPrompt = (problem: string): string =>
  "Repair Hestia now. " + problem + "\n" + CARE + "\n" +
  "I confirmed: find the cause, then start or restart what is needed without asking again. If Docker itself is off, start it " +
  "(Docker Desktop on Windows and Mac) and wait for it. If Hestia is not on this computer, say so and stop. " +
  "Then check that every part answers, and tell me in one or two lines, in plain words and in my language, " +
  "what was wrong, what you did and whether all is fine now."

type Cfg = { start: HestiaMode; configured: boolean; wrong: boolean }

// A turn cannot be asked for from inside a command's own hook (the engine refuses it): it is, right after.
function handToClaude($: EngineInterface, text: string): void {
  $.clock.after(100, () => void $.prompt.submit({ text }))
}

async function currentMode($: EngineInterface, cfg: Cfg): Promise<HestiaMode> {
  return (await read($, mode)) ?? cfg.start
}

async function call($: EngineInterface, tool: string, args: Record<string, unknown> = {}): Promise<unknown> {
  const lang = await langOf($)
  const server = await $.mcp.connect('hestia')
  if (!server.isConnected) throw new Error(tr(lang, 'Hestia is not connected'))
  const result = await $.mcp.call(server.server, tool, args)
  const value = parseResult(result)
  if (result.isError) throw new Error(typeof value === 'string' ? value : tr(lang, 'Hestia answered with an error'))
  return value
}

// By itself, between turns, a Hestia that is off or not yet allowed says nothing: the band already shows it.
async function loadProfile($: EngineInterface, force = false): Promise<HestiaProfile | null> {
  const cached = await read($, profile)
  const now = await $.clock.now()
  if (!force && cached && now - cached.at < PROFILE_TTL_MS) return cached
  try {
    const out = (await call($, 'assistant_profile', { client: 'claude' })) as Record<string, unknown>
    const fresh: HestiaProfile = {
      revision: String(out.revision ?? ''),
      text: String(out.text ?? ''),
      tokens: Number(out.tokens_estimate ?? 0),
      memories: Number(out.memories ?? 0),
      at: now,
    }
    if (!fresh.text) return cached
    await keepVoice($, { language: String(out.language ?? '') || FALLBACK.language, name: nameOf(out) })
    await update($, profile, () => fresh)
    return fresh
  } catch (err) {
    if (force) $.ui.toast(tr(await langOf($), 'Unavailable: {error}', { error: (err as Error).message }))
    return cached
  }
}

async function loadStatus($: EngineInterface, force = false): Promise<void> {
  const cached = await read($, status)
  const now = await $.clock.now()
  if (!force && cached?.online && !cached.bad.length && now - cached.at < STATUS_TTL_MS) return
  const next: HestiaStatus = { online: false, needsLogin: false, all: 0, bad: [], queue: null, at: now }
  try {
    const door = await $.mcp.connect('hestia')
    next.needsLogin = !door.isConnected && door.reason === 'auth'
    const health = (await call($, 'system_status')) as Record<string, unknown>
    const parts = Object.entries((health.services ?? {}) as Record<string, Record<string, unknown>>)
    next.online = true
    next.all = parts.length || Number(health.healthy_count ?? 0) + Number(health.unhealthy_count ?? 0)
    next.bad = parts
      .filter(([, r]) => r.status !== 'up')
      .map(([name, r]) => ({ name, state: String(r.status ?? ''), error: String(r.error ?? '') }))
    const forge = (await call($, 'forge_status')) as Record<string, unknown>
    next.queue = Array.isArray(forge.queue) ? forge.queue.length : null
  } catch {
    // Offline, or Forge alone not answering: the band says what is known.
  }
  await update($, status, () => next)
}

// The first time, Hestia asks the owner to allow Claude. The engine never opens that page by itself: its own command does.
const LOGIN_MS = 10 * 60 * 1000
async function connect($: EngineInterface): Promise<void> {
  const lang = await langOf($)
  $.ui.toast(tr(lang, 'Press «Allow» in the browser.'))
  let done = false
  try {
    done = (await $.process.run(['claude', 'mcp', 'login', 'plugin:hestia:hestia'], { timeoutMs: LOGIN_MS })).exitCode === 0
  } catch {
    // No `claude` command here, or nobody pressed: the toast says how to go on.
  }
  $.ui.toast(tr(lang, done ? 'Connected: open a new session.' : 'Not connected: try again.'))
}

// Hands the repair to Claude, with what is known about the fault.
async function fix($: EngineInterface, what = ''): Promise<string> {
  const st = await read($, status)
  const known = !st
    ? 'Its state is not known: check it.'
    : !st.online
      ? 'It does not answer at all: it is probably stopped.'
      : st.bad.length
        ? 'Not working: ' + st.bad.map(b => `${b.name} (${b.state}${b.error ? `: ${b.error.slice(0, 200)}` : ''})`).join('; ') + '.'
        : 'At the last check every part answered.'
  handToClaude($, fixPrompt(what ? `${known} The owner says: ${what}` : known))
  return tr(await langOf($), 'Claude is looking at what is wrong with Hestia.')
}

// A button arms the question; only «Confirm», and not the second half of a double click, does the thing.
async function ask($: EngineInterface, id: HestiaAsk): Promise<void> {
  const at = await $.clock.now()
  await update($, asking, () => ({ id, at }))
}

async function confirmAsked($: EngineInterface): Promise<void> {
  const pending = await read($, asking)
  if (!pending || (await $.clock.now()) - pending.at < DOUBLE_PRESS_MS) return
  await update($, asking, () => null)
  if (pending.id === 'remember') $.ui.toast(await remember($, ''))
  else if (pending.id === 'fix') $.ui.toast(await fix($))
  else await openPane($, pending.id)
}

const questionOf = (lang: HestiaVoice, id: HestiaAsk, st: HestiaStatus | null): string =>
  tr(lang, id === 'fix' ? (st?.online ? 'Fix' : 'Start') : ACTIONS.find(a => a.id === id)!.label) + '?'

async function setMode($: EngineInterface, cfg: Cfg, next: HestiaMode): Promise<string> {
  await update($, mode, () => next)
  await update($, asking, () => null)
  if (next === 'off') return tr(await langOf($), 'Hestia is off: Claude is just Claude again.')
  if (!cfg.configured) return tr(await langOf($), "Hestia's address is missing: set it in /config, section hestia.")
  if (cfg.wrong) return tr(await langOf($), "Hestia's address must look like http://localhost:19015, with nothing after it: correct it in /config, section hestia.")
  // The profile is read in both modes: its language drives the band; only «hestia» puts its text in the prompt.
  const got = await loadProfile($, true)
  await loadStatus($, true)
  const lang = await langOf($)
  if (next === 'tools') return tr(lang, "Hestia's tools are on, Claude's voice.")
  return got
    ? tr(lang, "I'm {assistant}. ({tokens} profile tokens, {memories} memories)", { tokens: got.tokens, memories: got.memories })
    : tr(lang, 'Hestia does not answer: Claude keeps answering until it is back.')
}

let opening = 0
async function openPane($: EngineInterface, kind: HestiaPane, query = ''): Promise<void> {
  const mine = ++opening // a slow answer never lands in the pane opened after it
  await update($, pane, () => ({ kind, rows: [], error: '', loading: kind !== 'help' }))
  void $.ui.open({ id: PANE, title: tr(await langOf($), `Hestia · ${PANES[kind]}`) })
  if (kind === 'help') return
  try {
    let rows: HestiaRow[] = []
    if (kind === 'memory') {
      const out = (await call($, 'memory_recall', { query })) as Record<string, unknown>
      const list = Array.isArray(out.memories) ? out.memories : Array.isArray(out.result) ? out.result : []
      rows = list.map((m: Record<string, unknown>) => ({ title: String(m.fact ?? ''), detail: String(m.since ?? '') }))
    } else if (kind === 'status') {
      await loadStatus($, true)
      const st = await read($, status)
      const saved = await read($, notes)
      const lang = await langOf($)
      if (st) {
        rows = [{ title: summaryOf(lang, st), detail: '' },
          ...st.bad.map(b => ({ title: partOf(lang, b.name), detail: stateOf(lang, b.state) })),
          ...(st.queue ? [{ title: tr(lang, '{n} jobs queued', { n: st.queue }), detail: '' }] : []),
          ...(saved ? [{ title: tr(lang, '{n} memories saved here', { n: saved }), detail: '' }] : [])]
      }
    } else {
      const out = (await call($, 'forge_tasks', { limit: 15 })) as Record<string, unknown>
      const list = Array.isArray(out.tasks) ? out.tasks : []
      const lang = await langOf($)
      rows = list.map((t: Record<string, unknown>) => ({
        title: String(t.request ?? t.title ?? t.id ?? ''),
        detail: tr(lang, JOBS[String(t.state ?? '')] ?? String(t.state ?? '')),
      }))
    }
    if (mine === opening) await update($, pane, () => ({ kind, rows, error: '' }))
  } catch (err) {
    if (mine === opening) await update($, pane, () => ({ kind, rows: [], error: (err as Error).message }))
  }
}

async function remember($: EngineInterface, text: string): Promise<string> {
  const lang = await langOf($)
  const facts = text.trim()
  if (!facts) {
    handToClaude($, REMEMBER_PROMPT)
    return tr(lang, 'Asking Claude to save the facts of this conversation in the memory of {assistant}.')
  }
  try {
    const out = (await call($, 'memory_note', { facts, topic: 'from Claude' })) as Record<string, unknown>
    const saved = Array.isArray(out.saved) ? out.saved.length : 0
    await update($, notes, n => n + saved)
    return saved ? tr(lang, 'Saved in the memory of {assistant} ({n}).', { n: saved }) : tr(lang, '{assistant} already knew it.')
  } catch (err) {
    return tr(lang, 'Not saved: {error}', { error: (err as Error).message })
  }
}

async function runVerb($: EngineInterface, cfg: Cfg, verb: string, arg: string): Promise<{ text: string }> {
  const off = async () => (await currentMode($, cfg)) === 'off'
  const offText = async () => ({ text: tr(await langOf($), 'Hestia is off: switch it on with /hestia.') })
  switch (verb) {
    // Alone it is a switch: on, or off again.
    case '':
      return { text: await setMode($, cfg, (await off()) ? 'hestia' : 'off') }
    case 'on':
    case 'hestia':
      return { text: await setMode($, cfg, 'hestia') }
    case 'tools':
      return { text: await setMode($, cfg, 'tools') }
    case 'off':
      return { text: await setMode($, cfg, 'off') }
    case 'remember':
      if (await off()) return offText()
      return { text: await remember($, arg) }
    case 'memory':
    case 'status':
    case 'development': {
      if (await off()) return offText()
      await openPane($, verb, arg)
      const lang = await langOf($)
      return { text: tr(lang, '{pane} pane open.', { pane: tr(lang, PANES[verb]).toLowerCase() }) }
    }
    // Works while off too: a stopped Hestia is started from here.
    case 'fix':
    case 'start':
      return { text: await fix($, arg) }
    case 'import-memory':
      if (await off()) return offText()
      handToClaude($, IMPORT_PROMPT)
      return { text: tr(await langOf($), 'Preparing the preview of Claude’s memory: nothing is saved without your ok.') }
    case 'help':
      await openPane($, 'help')
      return { text: tr(await langOf($), '{pane} pane open.', { pane: `«${tr(await langOf($), PANES.help)}»` }) }
    case 'refresh': {
      const got = await loadProfile($, true)
      await loadStatus($, true)
      const lang = await langOf($)
      return { text: got ? tr(lang, 'Profile refreshed ({revision}).', { revision: got.revision }) : tr(lang, 'Hestia does not answer.') }
    }
    default: {
      const m = await currentMode($, cfg)
      const lang = await langOf($)
      return { text: tr(lang, 'Hestia: {mode}. Commands: {commands}', { mode: tr(lang, MODES.find(o => o.id === m)!.label), commands: COMMANDS }) }
    }
  }
}

export const register: Register = (on, options) => {
  const cfg: Cfg = {
    start: (['off', 'tools', 'hestia'] as const).find(m => m === options.default_mode) ?? 'off',
    configured: typeof options.url === 'string' && options.url.trim() !== '',
    wrong: typeof options.url === 'string' && options.url.trim() !== '' && !goodAddress(options.url),
  }

  on('session.start', async ($, e, next) => {
    await recallVoice($)
    const lang = await langOf($)
    await $.command.register({
      name: 'hestia',
      description: tr(lang, 'Switches Hestia on or off in this chat'),
    })
    for (const s of SHORTCUTS) {
      await $.command.register({ name: `hestia-${s.verb}`, description: tr(lang, s.does), ...(s.hint ? { argumentHint: tr(lang, s.hint) } : {}) })
    }
    // Nothing reaches Hestia while off: no network, no consent prompt in sessions that never use her.
    if ((await currentMode($, cfg)) !== 'off' && cfg.configured) void loadProfile($)
    // A fault shows up by itself. Only while Hestia answers: a stopped or not yet allowed one is not called over and over.
    $.clock.every(STATUS_TTL_MS, async () => {
      if ((await currentMode($, cfg)) !== 'off' && (await read($, status))?.online) await loadStatus($, true)
    })
    return next(e)
  })

  on('command.run', { command: 'hestia' }, async ($, e) => {
    const [typed = '', ...rest] = e.args.trim().split(/\s+/)
    return runVerb($, cfg, verbOf(typed), rest.join(' '))
  })
  for (const { verb } of SHORTCUTS) on('command.run', { command: `hestia-${verb}` }, ($, e) => runVerb($, cfg, verb, e.args.trim()))

  // Called by name in a chat where nobody chose yet: she is on before Claude reads the message. An «off» pressed by hand stays.
  on('prompt.submit', async ($, e, next) => {
    if (cfg.configured && !e.command && !e.isMeta && HUMAN.includes(e.origin.kind) && (await read($, mode)) === null
      && cfg.start !== 'hestia' && callsHer(e.text, (await langOf($)).name)) {
      $.ui.toast(await setMode($, cfg, 'hestia'))
    }
    return next(e)
  })

  // Off: Hestia's tools stay behind ToolSearch (the engine's own rule for MCP) and their calls are refused.
  on('tool.check', async ($, e, next) => {
    if (isHestiaTool(e.tool) && (await currentMode($, cfg)) === 'off') {
      return { decision: 'deny', reason: 'Hestia is off in this session: ask to switch it on with /hestia.' }
    }
    return next(e)
  }).catch(($, e, next) => (next.called ? next(e) : { decision: 'deny' as const }))

  // On: how to look after Hestia; when the assistant answers, also Oracle's own persona, instructions and memories.
  on('prompt.compose', async ($, e, next) => {
    const composed = await next(e)
    const m = await currentMode($, cfg)
    if (m === 'off') return composed
    const care = { id: 'hestia:care', text: CARE_SECTION, scope: 'session' as const }
    const got = m === 'hestia' ? await read($, profile) : null
    if (!got?.text) return { sections: [...composed.sections, care] }
    return {
      sections: [...composed.sections, care, { id: 'hestia:persona', text: got.text, scope: 'session' as const }],
    }
  })

  // A note Claude saved counts on the band; a profile older than its TTL is refreshed between turns.
  on('turn.complete', async ($, e, next) => {
    const m = await currentMode($, cfg)
    if (m !== 'off') {
      void loadProfile($)
      void loadStatus($)
    }
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    if (isHestiaTool(e.tool) && e.tool.endsWith('__memory_note') && !ran.isError && ran.deny === undefined) {
      const saved = savedBy(ran.result)
      await update($, notes, n => n + saved)
    }
    return ran
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    if (e.props.hasSurvey) return below
    const t = $.ui.resolve(e)
    const { Box, Text, Button } = t
    const m = await currentMode($, cfg)
    const st = await read($, status)
    const wait = await read($, busy)
    const lang = await langOf($)
    const lit = m !== 'off'
    const asked = lit ? (await read($, asking))?.id ?? null : null

    const pick = (id: HestiaMode) => async () => {
      await update($, busy, () => id)
      const text = await setMode($, cfg, id)
      await update($, busy, () => '')
      $.ui.toast(text)
    }
    // Dot + a word or two: all fine, or only what is wrong. Pressing it opens the details.
    const known = lit && cfg.configured && !cfg.wrong && !wait ? st : null
    const login = known?.needsLogin === true
    const broken = known !== null && !login && (!known.online || known.bad.length > 0)
    const [tone, line] = !cfg.configured
      ? ['warning', tr(lang, 'Address missing')]
      : cfg.wrong
      ? ['warning', tr(lang, 'Address to correct')]
      : known === null
        ? ['warning', tr(lang, 'Connecting…')]
        : known.needsLogin
          ? ['warning', tr(lang, 'To connect')]
          : !known.online
            ? ['error', tr(lang, 'Stopped')]
            : known.bad.length
              ? ['warning', namesOf(lang, known, 1)]
              : ['success', tr(lang, 'All fine')]

    // Seen in the desktop app (2026-12-22): it already frames the band, paints a background as a hard square, and showed
    // a white text on a filled box as nothing. So no frame, fill or coloured text of ours: its own buttons, and Svg.
    const Svg = e.surface === 'desktop' && 'Svg' in t ? t.Svg : null

    const draw = (rich: boolean) => (
      <Box flexDirection="row" columnGap={2} alignItems="center" flexWrap="wrap" flexGrow={1}>
        {Svg ? (
          <Svg source={lit ? LOGO : LOGO_OFF} alt="Hestia" width={20} height={20} />
        ) : (
          <Text color={lit ? ACCENT : undefined} dimColor={!lit}>◉</Text>
        )}
        <Box flexDirection="row" gap={1} alignItems="center">
          {MODES.map(o =>
            m === o.id ? (
              <Button key={`mode-${o.id}`} label={tr(lang, o.label)} variant={lit ? 'primary' : 'secondary'} onPress={pick(o.id)} />
            ) : (
              <Button key={`mode-${o.id}`} label={tr(lang, o.label)} plain dimColor onPress={pick(o.id)} />
            ),
          )}
        </Box>
        {lit && (
          <Box flexDirection="row" gap={1} alignItems="center">
            {Svg ? <Svg source={DOTS[tone]!} alt="" width={8} height={8} /> : <Text color={tone}>●</Text>}
            {login ? (
              <Button key="connect" label={tr(lang, 'Connect')} variant="primary" onPress={() => connect($)} />
            ) : known ? (
              <Button key="status" label={line} plain dimColor onPress={() => ask($, 'status')} />
            ) : (
              <Text dimColor>{line}</Text>
            )}
            {broken && !asked && (
              <Button key="fix" label={tr(lang, known.online ? 'Fix' : 'Start')} onPress={() => ask($, 'fix')} />
            )}
          </Box>
        )}
        <Box flexGrow={1} />
        {asked ? (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Text>{questionOf(lang, asked, st)}</Text>
            <Button key="confirm" label={tr(lang, 'Yes')} variant="primary" onPress={() => confirmAsked($)} />
            <Button key="cancel" label={tr(lang, 'No')} plain dimColor onPress={() => update($, asking, () => null)} />
          </Box>
        ) : (
          lit && !login && (
            <Box flexDirection="row" gap={1} alignItems="center">
              {ACTIONS.filter(a => a.id !== 'status').map(a =>
                rich && Svg ? (
                  <Button key={a.id} label={tr(lang, a.label)} plain onPress={() => ask($, a.id)}>
                    <Box flexDirection="row" gap={1} alignItems="center">
                      <Svg source={a.icon} alt="" width={15} height={15} />
                      <Text dimColor size="footnote">{tr(lang, a.label)}</Text>
                    </Box>
                  </Button>
                ) : (
                  <Button key={a.id} label={tr(lang, a.label)} plain dimColor onPress={() => ask($, a.id)} />
                ),
              )}
            </Box>
          )
        )}
      </Box>
    )
    // A Claude Code that refuses drawn buttons still gets the band, with native ones.
    let band
    try {
      band = draw(true)
    } catch {
      band = draw(false)
    }
    return below ? (
      <Box flexDirection="column">
        {band}
        {below}
      </Box>
    ) : (
      band
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const t = $.ui.resolve(e)
    const { Box, Text, Button } = t
    const view = await read($, pane)
    const lang = await langOf($)
    if (!view) return <Text dimColor>{tr(lang, 'Nothing to show.')}</Text>
    if (view.kind === 'help') {
      return (
        <Box flexDirection="column" gap={1}>
          {HELP.map(item => (
            <Box key={`help-${item.title}`} flexDirection="column">
              <Text weight="semibold">{tr(lang, item.title)}</Text>
              <Text dimColor>{tr(lang, item.detail)}</Text>
            </Box>
          ))}
        </Box>
      )
    }
    const st = view.kind === 'status' ? await read($, status) : null
    const broken = st !== null && !st.needsLogin && (!st.online || st.bad.length > 0)
    const askedFix = broken && (await read($, asking))?.id === 'fix'
    const room = Math.max(3, (e.viewport?.rows ?? 24) - 6)
    const Input = 'Input' in t ? t.Input : null
    const input =
      view.kind === 'memory' && Input ? (
        <Input
          key="note"
          placeholder={tr(lang, 'Write a fact to remember and press Enter')}
          onSubmit={async (text: string) => {
            $.ui.toast(await remember($, text))
            await openPane($, 'memory')
          }}
        />
      ) : null
    return (
      <Box flexDirection="column" gap={0}>
        {input}
        {view.error !== '' && <Text color="red">{tr(lang, 'Unavailable: {error}', { error: view.error })}</Text>}
        {view.error === '' && view.rows.length === 0 && <Text dimColor>{tr(lang, view.loading ? 'Loading…' : 'Nothing to show.')}</Text>}
        {view.rows.slice(0, room).map((r, i) => (
          <Box key={`row-${i}`} flexDirection="row" gap={1}>
            <Text>{r.title}</Text>
            {r.detail !== '' && <Text dimColor>{r.detail}</Text>}
          </Box>
        ))}
        {askedFix && (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Text>{questionOf(lang, 'fix', st)}</Text>
            <Button key="confirm" label={tr(lang, 'Yes')} variant="primary" onPress={() => confirmAsked($)} />
            <Button key="cancel" label={tr(lang, 'No')} plain dimColor onPress={() => update($, asking, () => null)} />
          </Box>
        )}
        <Box flexDirection="row" gap={1}>
          <Button key="refresh" label={tr(lang, 'Refresh')} onPress={() => openPane($, view.kind)} />
          {broken && !askedFix && (
            <Button key="fix" label={tr(lang, st.online ? 'Fix' : 'Start')} variant="primary" onPress={() => ask($, 'fix')} />
          )}
        </Box>
      </Box>
    )
  })
}

// «hestia» mod: Hestia inside Claude, only when you switch her on.
// SPEC docs/work/2026-10-30-hestia-in-claude. One door: Hestia's MCP (OAuth on «Accessi AI»); the mod holds no
// logic of Hestia's own, it switches, draws and forwards. Persona, instructions and memory come from Oracle's
// tool `assistant_profile`, so changing them in Hestia changes Claude at the next turn.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { HestiaMode, HestiaPane, HestiaProfile, HestiaRow, HestiaStatus } from '../types'
import * as it from '../locales/it'

const mode = atom({ plugin: 'hestia', key: 'mode' } as const, null)
const profile = atom({ plugin: 'hestia', key: 'profile' } as const, null)
const status = atom({ plugin: 'hestia', key: 'status' } as const, null)
const notes = atom({ plugin: 'hestia', key: 'notes' } as const, 0)
const pane = atom({ plugin: 'hestia', key: 'pane' } as const, null)
const busy = atom({ plugin: 'hestia', key: 'busy' } as const, '')

const PANE = 'hestia-pane'
const MODES: { id: HestiaMode; label: string }[] = [
  { id: 'off', label: 'Off' },
  { id: 'tools', label: 'Tools' },
  { id: 'hestia', label: 'Hestia' },
]
const PANES: Record<HestiaPane, string> = { memory: 'Memory', status: 'Status', development: 'Development', help: 'How it works' }
const COMMANDS = 'on · tools · off · remember · memory · status · development · import-memory · refresh · help'

// Texts people read: English here, translated by the owner's language (Hestia's «Language» setting, carried by
// `assistant_profile`); Italian until Hestia has answered once, like hestia_common.i18n.
const CATALOGS: Record<string, { messages: Record<string, string>; words: Record<string, string[]> }> = { it }
const FALLBACK = 'it'

export const tr = (lang: string, text: string, holes: Record<string, string | number> = {}): string => {
  const out = CATALOGS[lang.slice(0, 2)]?.messages[text] ?? text
  return out.replace(/\{(\w+)\}/g, (all, k: string) => (k in holes ? String(holes[k]) : all))
}

// What the owner typed after /hestia, in English or in any language with a catalog.
export const verbOf = (typed: string): string => {
  const w = typed.toLowerCase()
  for (const cat of Object.values(CATALOGS)) {
    for (const [verb, said] of Object.entries(cat.words)) if (said.includes(w)) return verb
  }
  return w
}

async function langOf($: EngineInterface): Promise<string> {
  return (await read($, profile))?.language || FALLBACK
}
const PROFILE_TTL_MS = 10 * 60 * 1000
const STATUS_TTL_MS = 60 * 1000
const ACCENT = '#A8602A' // white text on it stays readable, light theme and dark
const IDLE = '#6B7079'
const GREY = '#8A8F98' // icons: one grey that reads on both themes
// Hestia's mark, the same as the WebUI's <hx-logo>: the hearth seen from above.
const logo = (ring: string, fire: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="20" height="20">` +
  `<circle cx="16" cy="16" r="12.5" fill="none" stroke="${ring}" stroke-width="3"/><circle cx="16" cy="16" r="5.5" fill="${fire}"/></svg>`
const LOGO = logo('#C9793A', '#E9A15B')
const LOGO_OFF = logo(GREY, GREY)
// The WebUI's stroke icons (icon.component.ts): bookmark, brain, pulse, code.
const icon = (path: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="${GREY}" ` +
  `stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`
type Action = 'remember' | 'memory' | 'status' | 'development'
const ACTIONS: { id: Action; label: string; icon: string }[] = [
  { id: 'remember', label: 'Remember', icon: icon('M6 3h12v18l-6-4-6 4z') },
  { id: 'memory', label: 'Memory', icon: icon('M9 3a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a2 2 0 0 0-3-2zM15 3a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1') },
  { id: 'status', label: 'Status', icon: icon('M2 12h4l3-8 4 16 3-8h6') },
  { id: 'development', label: 'Development', icon: icon('M16 18l6-6-6-6M8 6l-6 6 6 6') },
]
// One line each: shown in the band under the pointer.
const HINTS: Record<HestiaMode | Action, string> = {
  off: 'Plain Claude, without Hestia',
  tools: "Claude talks, with Hestia's tools",
  hestia: 'Hestia answers, and knows you',
  remember: 'Saves what came up about you here',
  memory: 'What Hestia remembers about you',
  status: 'Which parts of Hestia are on',
  development: 'The latest work on Hestia',
}
// The «?» pane: the same things in full.
const HELP: { title: string; detail: string }[] = [
  { title: 'Off', detail: 'Plain Claude: nothing of Hestia comes in and her tools are blocked.' },
  { title: 'Tools', detail: 'Claude stays Claude, and can use Hestia: her memory, her state, the work on her code, her settings.' },
  { title: 'Hestia', detail: 'Claude answers as Hestia: her personality, your instructions, what she remembers about you, and all her tools.' },
  { title: 'Remember', detail: 'Claude rereads this conversation and saves in Hestia the lasting facts about you.' },
  { title: 'Memory', detail: 'What Hestia remembers about you. You can also write a fact to save.' },
  { title: 'Status', detail: 'The parts of Hestia, and whether each one is on.' },
  { title: 'Development', detail: 'The latest changes to Hestia that were asked for, and how far they are.' },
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

type Cfg = { start: HestiaMode; configured: boolean }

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
      language: String(out.language ?? '') || FALLBACK,
      at: now,
    }
    if (!fresh.text) return cached
    await update($, profile, () => fresh)
    return fresh
  } catch (err) {
    $.ui.toast(tr(await langOf($), 'Unavailable: {error}', { error: (err as Error).message }))
    return cached
  }
}

async function loadStatus($: EngineInterface, force = false): Promise<void> {
  const cached = await read($, status)
  const now = await $.clock.now()
  if (!force && cached && now - cached.at < STATUS_TTL_MS) return
  const lang = await langOf($)
  const next: HestiaStatus = { online: false, services: '', queue: null, at: now }
  try {
    const health = (await call($, 'system_status')) as Record<string, unknown>
    const up = Number(health.healthy_count ?? 0)
    const down = Number(health.unhealthy_count ?? 0)
    next.online = true
    next.services = down ? tr(lang, '{up}/{all} services running', { up, all: up + down }) : tr(lang, 'All running')
    const forge = (await call($, 'forge_status')) as Record<string, unknown>
    next.queue = Array.isArray(forge.queue) ? forge.queue.length : null
  } catch {
    // Offline, or Forge alone not answering: the band says what is known.
  }
  await update($, status, () => next)
}

async function setMode($: EngineInterface, cfg: Cfg, next: HestiaMode): Promise<string> {
  await update($, mode, () => next)
  if (next === 'off') return tr(await langOf($), 'Hestia is off: Claude is just Claude again.')
  if (!cfg.configured) return tr(await langOf($), "Hestia's address is missing: set it in /config, section hestia.")
  // The profile is read in both modes: its language drives the band; only «hestia» puts its text in the prompt.
  const got = await loadProfile($, true)
  await loadStatus($, true)
  const lang = await langOf($)
  if (next === 'tools') return tr(lang, "Hestia's tools are on, Claude's voice.")
  return got
    ? tr(lang, "I'm Hestia. ({tokens} profile tokens, {memories} memories)", { tokens: got.tokens, memories: got.memories })
    : tr(lang, 'Hestia does not answer: I stay Claude until she is back.')
}

async function openPane($: EngineInterface, kind: HestiaPane, query = ''): Promise<void> {
  await update($, pane, () => ({ kind, rows: [], error: '' }))
  void $.ui.open({ id: PANE, title: tr(await langOf($), `Hestia · ${PANES[kind]}`) })
  if (kind === 'help') return
  try {
    let rows: HestiaRow[] = []
    if (kind === 'memory') {
      const out = (await call($, 'memory_recall', { query })) as Record<string, unknown>
      const list = Array.isArray(out.memories) ? out.memories : Array.isArray(out.result) ? out.result : []
      rows = list.map((m: Record<string, unknown>) => ({ title: String(m.fact ?? ''), detail: String(m.since ?? '') }))
    } else if (kind === 'status') {
      const out = (await call($, 'system_status')) as Record<string, unknown>
      const services = (out.services ?? {}) as Record<string, Record<string, unknown>>
      rows = Object.entries(services).map(([name, r]) => ({ title: name, detail: String(r.status ?? '') }))
      await loadStatus($, true)
    } else {
      const out = (await call($, 'forge_tasks', { limit: 15 })) as Record<string, unknown>
      const list = Array.isArray(out.tasks) ? out.tasks : []
      rows = list.map((t: Record<string, unknown>) => ({
        title: String(t.request ?? t.title ?? t.id ?? ''),
        detail: `${String(t.id ?? '').slice(0, 8)} · ${String(t.state ?? '')}`,
      }))
    }
    await update($, pane, () => ({ kind, rows, error: '' }))
  } catch (err) {
    await update($, pane, () => ({ kind, rows: [], error: (err as Error).message }))
  }
}

async function remember($: EngineInterface, text: string): Promise<string> {
  const lang = await langOf($)
  const facts = text.trim()
  if (!facts) {
    void $.prompt.submit({ text: REMEMBER_PROMPT })
    return tr(lang, 'Asking Claude to save the facts of this conversation into Hestia.')
  }
  try {
    const out = (await call($, 'memory_note', { facts, topic: 'from Claude' })) as Record<string, unknown>
    const saved = Array.isArray(out.saved) ? out.saved.length : 0
    await update($, notes, n => n + saved)
    return saved ? tr(lang, 'Remembered in Hestia ({n}).', { n: saved }) : tr(lang, 'Hestia already knew it.')
  } catch (err) {
    return tr(lang, 'Not saved: {error}', { error: (err as Error).message })
  }
}

export const register: Register = (on, options) => {
  const cfg: Cfg = {
    start: (['off', 'tools', 'hestia'] as const).find(m => m === options.default_mode) ?? 'off',
    configured: typeof options.url === 'string' && options.url.trim() !== '',
  }

  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'hestia',
      description: `Hestia: ${COMMANDS}`,
      argumentHint: '[on|tools|off|remember|memory|status|development|import-memory|refresh|help]',
    })
    // Nothing reaches Hestia while off: no network, no consent prompt in sessions that never use her.
    if ((await currentMode($, cfg)) !== 'off' && cfg.configured) void loadProfile($)
    return next(e)
  })

  on('command.run', { command: 'hestia' }, async ($, e) => {
    const [typed = '', ...rest] = e.args.trim().split(/\s+/)
    const arg = rest.join(' ')
    const verb = verbOf(typed)
    const off = async () => (await currentMode($, cfg)) === 'off'
    const offText = async () => ({ text: tr(await langOf($), 'Hestia is off: switch her on with /hestia on or /hestia tools.') })
    switch (verb) {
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
      case 'import-memory':
        if (await off()) return offText()
        void $.prompt.submit({ text: IMPORT_PROMPT })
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
        return { text: tr(lang, 'Hestia: {mode}. Commands: {commands}', { mode: tr(lang, m), commands: COMMANDS }) }
      }
    }
  })

  // Off: Hestia's tools stay behind ToolSearch (the engine's own rule for MCP) and their calls are refused.
  on('tool.check', async ($, e, next) => {
    if (isHestiaTool(e.tool) && (await currentMode($, cfg)) === 'off') {
      return { decision: 'deny', reason: 'Hestia is off in this session: ask to switch her on with /hestia on.' }
    }
    return next(e)
  }).catch(($, e, next) => (next.called ? next(e) : { decision: 'deny' as const }))

  // On as Hestia: one session section with Oracle's own persona, instructions and memory digest.
  on('prompt.compose', async ($, e, next) => {
    const composed = await next(e)
    if ((await currentMode($, cfg)) !== 'hestia') return composed
    const got = await read($, profile)
    if (!got?.text) return composed
    return {
      sections: [...composed.sections, { id: 'hestia:persona', text: got.text, scope: 'session' as const }],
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
      await update($, notes, n => n + 1)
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
    const count = await read($, notes)
    const wait = await read($, busy)
    const lang = await langOf($)
    const lit = m !== 'off'

    const pick = (id: HestiaMode) => async () => {
      await update($, busy, () => id)
      const text = await setMode($, cfg, id)
      await update($, busy, () => '')
      $.ui.toast(text)
    }
    const act = (id: Action) => async () => {
      if (id === 'remember') $.ui.toast(await remember($, ''))
      else await openPane($, id)
    }

    // Dot + words: what Hestia is doing now; off says what off means.
    const [tone, line] = !lit
      ? ['', tr(lang, HINTS.off)]
      : !cfg.configured
        ? ['warning', tr(lang, "Set Hestia's address in /config")]
        : wait || st === null
          ? ['warning', tr(lang, 'Connecting Hestia…')]
          : !st.online
            ? ['error', tr(lang, 'Unavailable')]
            : ['success', [st.services, st.queue ? tr(lang, '{n} jobs queued', { n: st.queue }) : '',
                count ? tr(lang, '{n} memories saved here', { n: count }) : '']
                .filter(Boolean)
                .join(' · ')]

    // VS Code and the phone draw only a button's label: there, native buttons keep the chosen mode visible.
    const canRich = e.surface === 'desktop' || e.surface === 'terminal'
    const framed = e.surface === 'desktop'
    const Svg = 'Svg' in t ? t.Svg : null
    const mark = Svg ? (
      <Svg source={lit ? LOGO : LOGO_OFF} alt="Hestia" width={20} height={20} />
    ) : (
      <Text color={lit ? ACCENT : undefined} dimColor={!lit}>◉</Text>
    )

    const draw = (rich: boolean) => {
      const modes = MODES.map(o => {
        const chosen = m === o.id
        const label = tr(lang, o.label)
        return (
          <Box key={`tip-${o.id}`} hover={{ scope: `hestia-${o.id}` }}>
            {rich ? (
              <Button key={`mode-${o.id}`} label={label} plain onPress={pick(o.id)}>
                <Box paddingX={1} backgroundColor={chosen ? (lit ? ACCENT : IDLE) : undefined}>
                  <Text color={chosen ? '#FFFFFF' : undefined} weight={chosen ? 'semibold' : 'regular'}>{label}</Text>
                </Box>
              </Button>
            ) : (
              <Button key={`mode-${o.id}`} label={label} variant={chosen ? 'primary' : undefined} dimColor={!chosen} onPress={pick(o.id)} />
            )}
          </Box>
        )
      })
      const actions = ACTIONS.map(a => (
        <Box key={`tip-${a.id}`} hover={{ scope: `hestia-${a.id}` }}>
          {rich && framed && Svg ? (
            <Button key={a.id} label={tr(lang, a.label)} plain onPress={act(a.id)}>
              <Box flexDirection="row" gap={1} alignItems="center">
                <Svg source={a.icon} alt="" width={15} height={15} />
                <Text dimColor size="footnote">{tr(lang, a.label)}</Text>
              </Box>
            </Button>
          ) : (
            <Button key={a.id} label={tr(lang, a.label)} plain dimColor onPress={act(a.id)} />
          )}
        </Box>
      ))
      const hints = [...MODES, ...(lit ? ACTIONS : [])].map(o => (
        <Box key={`hint-${o.id}`} display="none" hover={{ scope: `hestia-${o.id}`, display: 'flex' }}>
          <Text dimColor italic size="footnote" wrap="truncate-end">{tr(lang, HINTS[o.id])}</Text>
        </Box>
      ))

      const row = (
        <Box flexDirection="row" columnGap={2} alignItems="center" flexWrap="wrap" flexGrow={1}>
          {mark}
          <Box flexDirection="row" backgroundColor={framed ? 'promptBorder' : undefined}>{modes}</Box>
          <Box flexDirection="row" gap={1} alignItems="center">
            {tone !== '' && <Text color={tone}>●</Text>}
            <Text dimColor size="footnote">{line}</Text>
          </Box>
          <Box flexGrow={1} flexShrink={1} minWidth={0} overflow="hidden">{hints}</Box>
          <Box flexDirection="row" gap={2} alignItems="center">
            {lit && actions}
            <Button key="help" label="?" plain dimColor onPress={() => openPane($, 'help')} />
          </Box>
        </Box>
      )
      return framed ? (
        <Box borderStyle="round" borderColor="promptBorder" paddingX={1} paddingY={0.25}>{row}</Box>
      ) : (
        row
      )
    }
    // A Claude Code that refuses drawn buttons still gets the band, with native ones.
    let band
    try {
      band = draw(canRich)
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
        {view.error === '' && view.rows.length === 0 && <Text dimColor>{tr(lang, 'Loading…')}</Text>}
        {view.rows.slice(0, room).map((r, i) => (
          <Box key={`row-${i}`} flexDirection="row" gap={1}>
            <Text>{r.title}</Text>
            {r.detail !== '' && <Text dimColor>{r.detail}</Text>}
          </Box>
        ))}
        <Box flexDirection="row" gap={1}>
          <Button key="refresh" label={tr(lang, 'Refresh')} onPress={() => openPane($, view.kind)} />
        </Box>
      </Box>
    )
  })
}

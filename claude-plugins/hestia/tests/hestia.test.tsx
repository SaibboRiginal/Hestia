import { expect, test } from 'claude-code/testing'
import { callsHer, goodAddress, savedBy } from '../hooks/register'

// The engine beneath the mod: Hestia's MCP answers like Hestia-MCP does (text block + structuredContent).
const answers: Record<string, unknown> = {
  assistant_profile: { revision: 'r1', text: 'You are Hestia, a personal assistant.', tokens_estimate: 9, memories: 2, language: 'en' },
  system_status: { healthy_count: 9, unhealthy_count: 0, services: {} },
  forge_status: { queue: ['a', 'b'] },
  memory_note: { saved: [{ fact: 'Likes coffee' }], skipped: [] },
}

declare const setTimeout: (fn: (value?: any) => void, ms: number) => unknown
let connected = true
let refusal: 'failed' | 'auth' = 'failed'
let ran: string[][] = []
let clock = 1_000
let opened: string[] = []
let sent: string[] = []
let listed: string[] = []
const engine = (on: any) => {
  on('command.register', (_: unknown, e: any) => (listed.push(`${e.name}: ${e.description}`), { value: { command: e.name } }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('mcp.connect', () => ({ value: connected ? { isConnected: true, server: 'plugin:hestia:hestia' } : { isConnected: false, reason: refusal, message: '' } }))
  on('mcp.call', (_: unknown, e: { tool: string }) => {
    const out = answers[e.tool] ?? {}
    return { value: { content: [{ type: 'text', text: JSON.stringify(out) }], isError: false, structuredContent: out } }
  })
  on('prompt.compose', () => ({ sections: [{ id: 'intro', text: 'You are Claude.', scope: 'shared' }] }))
  on('tool.check', () => ({ decision: 'allow' }))
  on('ui.open', (_: unknown, e: any) => { opened.push(e.id); return { value: { isPlaced: true } } })
  on('prompt.submit', (_: unknown, e: any) => { sent.push(e.text); return { text: e.text } })
  on('process.run', (_: unknown, e: any) => { ran.push([...e.argv]); return { value: { exitCode: 0, stdout: '', stderr: '' } } })
  on('clock.every', () => new Promise(() => {})) // no period passes by itself in a test
  on('clock.after', () => new Promise(done => setTimeout(() => done({ value: undefined }), 20)))
  on('clock.now', () => ({ value: clock }))
  on('ui.render', ($: any, e: any) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
}

const soon = () => new Promise(done => setTimeout(done, 60)) // what is handed to Claude goes right after the press
const OPTIONS = { options: { url: 'https://hestia.example.org', default_mode: 'off' } }
const TOOL = 'mcp__plugin_hestia_hestia__memory_recall'
const compose = { model: 'm', promptModel: 'm', surfaces: [], tools: [], outputStyle: null, traits: [] }

test('off: no persona and Hestia tools refused', OPTIONS, async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const sections = (await $.prompt.compose(compose as any)).sections
  expect(sections.map(s => s.id)).toEqual(['intro'])
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('deny')
  expect((await $.tool.check({ tool: 'Bash', input: { command: 'ls' } } as any)).decision).toBe('allow')
})

test('Hestia: persona section from assistant_profile, tools allowed', OPTIONS, async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const { text } = await $.command.run({ command: 'hestia', args: 'on' } as any)
  expect(text).toContain("I'm Hestia")
  const sections = (await $.prompt.compose(compose as any)).sections
  expect(sections.at(-1)?.id).toBe('hestia:persona')
  expect(sections.at(-1)?.text).toContain('You are Hestia')
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('allow')
})

test('tools: tools without persona; remember saves through memory_note', OPTIONS, async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'hestia', args: 'tools' } as any)
  expect((await $.prompt.compose(compose as any)).sections.map(s => s.id)).toEqual(['intro', 'hestia:care'])
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('allow')
  const { text } = await $.command.run({ command: 'hestia', args: 'remember Likes coffee' } as any)
  expect(text).toBe('Saved in the memory of Hestia (1).')
})

test('the band draws the three modes on every surface, and switches', OPTIONS, async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({
      plugin: 'hestia', surface, component: 'AbovePrompt', requestId: 'band',
      props: { hasSurvey: false, isWorking: false, maxRows: 10, bodyColumns: 80, scroll: { offset: 0, bodyRows: 10 } },
    } as any)
    expect(await ui.find({ key: 'mode-off' })).toBeDefined()
    expect(await ui.find({ key: 'mode-hestia' })).toBeDefined()
    expect(await ui.find({ key: 'remember' })).toBeUndefined()
    await ui.unmount()
  }
})

test('texts follow the owner language from the profile; Italian words work after /hestia', OPTIONS, async ($, on) => {
  answers.assistant_profile = { ...(answers.assistant_profile as object), language: 'it' }
  engine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const { text } = await $.command.run({ command: 'hestia', args: 'strumenti' } as any)
  expect(text).toBe('Strumenti di Hestia attivi, voce di Claude.')
  const saved = await $.command.run({ command: 'hestia', args: 'ricorda Ama il caffè' } as any)
  expect(saved.text).toBe('Salvato nella memoria di Hestia (1).')
  answers.assistant_profile = { ...(answers.assistant_profile as object), language: 'en' }
})

test('on: every button on the band; /hestia help explains, also while off', OPTIONS, async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const args of ['off', 'on']) {
    await $.command.run({ command: 'hestia', args } as any)
    for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
      const ui = await $.ui.mount({
        plugin: 'hestia', surface, component: 'AbovePrompt', requestId: 'band',
        props: { hasSurvey: false, isWorking: false, maxRows: 10, bodyColumns: 80, scroll: { offset: 0, bodyRows: 10 } },
      } as any)
      for (const key of ['remember', 'memory', 'status', 'development']) {
        if (args === 'on') expect(await ui.find({ key })).toBeDefined()
        else expect(await ui.find({ key })).toBeUndefined()
      }
      await ui.unmount()
    }
  }
  const { text } = await $.command.run({ command: 'hestia', args: 'help' } as any)
  expect(text).toContain('How it works')
  const pane = await $.ui.mount({ plugin: 'hestia', surface: 'desktop', component: 'Pane', requestId: 'hestia-pane', props: {} } as any)
  expect(JSON.stringify(await pane.drawn())).toContain('Plain Claude: nothing of Hestia comes in')
  await pane.unmount()
})

const BAND = {
  plugin: 'hestia', surface: 'desktop', component: 'AbovePrompt', requestId: 'band',
  props: { hasSurvey: false, isWorking: false, maxRows: 10, bodyColumns: 80, scroll: { offset: 0, bodyRows: 10 } },
} as any

test('every button asks first: only a confirmation, never a double click, does it', OPTIONS, async ($, on) => {
  opened = []
  sent = []
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.command.run({ command: 'hestia', args: 'on' } as any)
  const done = () => opened.length + sent.length
  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    for (const key of ['remember', 'memory', 'status', 'development']) {
      const before = done()
      await ui.press({ key })
      expect(await ui.find({ key: 'confirm' })).toBeDefined()
      if (key !== 'status') expect(await ui.find({ key })).toBeUndefined()
      await ui.press({ key: 'confirm' }) // the second half of a double click
      expect(done()).toBe(before)
      expect(await ui.find({ key: 'confirm' })).toBeDefined()
      await ui.press({ key: 'cancel' })
      expect(await ui.find({ key: 'confirm' })).toBeUndefined()
      expect(done()).toBe(before)
      await ui.press({ key })
      clock += 1_000
      await ui.press({ key: 'confirm' })
      await soon()
      expect(done()).toBe(before + 1)
      expect(await ui.find({ key: 'confirm' })).toBeUndefined()
    }
    await ui.unmount()
  }
})

test('the band uses the name the owner gave the assistant, from the field or from the profile text', OPTIONS, async ($, on) => {
  const before = answers.assistant_profile as object
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const [profile, name] of [
    [{ text: 'YOU ARE Luna INSIDE CLAUDE (the owner decides)' }, 'Luna'],
    [{ text: 'YOU ARE Luna INSIDE CLAUDE (the owner decides)', name: 'Anna Maria' }, 'Anna Maria'],
  ] as const) {
    answers.assistant_profile = { ...before, ...profile }
    const { text } = await $.command.run({ command: 'hestia', args: 'on' } as any)
    expect(text).toContain(`I'm ${name}`)
    await $.command.run({ command: 'hestia', args: 'off' } as any)
    const ui = await $.ui.mount(BAND) // off: the name stays
    const drawn = JSON.stringify(await ui.drawn())
    expect(drawn).toContain(name)
    await ui.unmount()
  }
  answers.assistant_profile = before
})

test('the state is a summary, and a repair goes to Claude only once confirmed', OPTIONS, async ($, on) => {
  const before = answers.system_status
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const band = async (status: unknown) => {
    answers.system_status = status
    await $.command.run({ command: 'hestia', args: 'tools' } as any)
    const ui = await $.ui.mount(BAND)
    return { ui, drawn: JSON.stringify(await ui.drawn()) }
  }
  const fine = await band({ services: { hub: { status: 'up' }, chronos: { status: 'up' } } })
  expect(fine.drawn).toContain('All fine')
  expect(await fine.ui.find({ key: 'fix' })).toBeUndefined()
  await fine.ui.unmount()

  sent = []
  const bad = await band({ services: { hub: { status: 'up' }, chronos: { status: 'down', error: 'timeout' } } })
  expect(bad.drawn).toContain('Agenda')
  await bad.ui.press({ key: 'fix' })
  expect(sent.length).toBe(0)
  clock += 1_000
  await bad.ui.press({ key: 'confirm' })
  await soon()
  expect(sent.length).toBe(1)
  expect(sent[0]).toContain('chronos (down: timeout)')
  await bad.ui.unmount()

  await $.command.run({ command: 'hestia', args: 'status' } as any)
  const pane = await $.ui.mount({ plugin: 'hestia', surface: 'desktop', component: 'Pane', requestId: 'hestia-pane', props: {} } as any)
  const rows = JSON.stringify(await pane.drawn())
  expect(rows).toContain('Agenda')
  expect(rows).not.toContain('System map') // what works is not listed
  expect(await pane.find({ key: 'fix' })).toBeDefined()
  await pane.unmount()
  answers.system_status = before
})

test('a stopped Hestia: «Start» on the band, and /hestia start works while off', OPTIONS, async ($, on) => {
  connected = false
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  sent = []
  await $.command.run({ command: 'hestia', args: 'avvia' } as any)
  await soon()
  expect(sent.length).toBe(1)
  await $.command.run({ command: 'hestia', args: 'tools' } as any)
  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'fix' })
  clock += 1_000
  await ui.press({ key: 'confirm' })
  await soon()
  expect(sent[1]).toContain('probably stopped')
  await ui.unmount()
  connected = true
})

test('Hestia on but not allowed yet: «Connect» starts the sign-in, never a repair', OPTIONS, async ($, on) => {
  connected = false
  refusal = 'auth'
  ran = []
  sent = []
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.command.run({ command: 'hestia', args: 'tools' } as any)
  const ui = await $.ui.mount(BAND)
  expect(await ui.find({ key: 'fix' })).toBeUndefined()
  await ui.press({ key: 'connect' })
  expect(ran).toEqual([['claude', 'mcp', 'login', 'plugin:hestia:hestia']])
  expect(sent.length).toBe(0)
  await ui.unmount()
  connected = true
  refusal = 'failed'
})

test('/hestia alone switches on and off; every choice is a command with its own line', OPTIONS, async ($, on) => {
  listed = []
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  expect(listed.map(l => l.split(':')[0])).toEqual(['hestia', ...['remember', 'memory', 'status', 'development', 'fix', 'tools', 'help'].map(v => `hestia-${v}`)])
  for (const line of listed) expect(line).not.toContain('{')
  expect((await $.command.run({ command: 'hestia-remember', args: 'Likes coffee' } as any)).text).toContain('/hestia')
  expect((await $.command.run({ command: 'hestia', args: '' } as any)).text).toContain("I'm Hestia")
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('allow')
  expect((await $.command.run({ command: 'hestia-remember', args: 'Likes coffee' } as any)).text).toContain('(1)')
  await $.command.run({ command: 'hestia', args: '' } as any)
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('deny')
})

test('only a message that calls her by name counts', async () => {
  for (const said of ['Ciao Hestia come stai', 'ciao estia', 'Hestia, cosa faccio oggi?', 'HESTIA', 'Hey Nova!', 'Nova: che tempo fa', 'Buongiorno, Nova']) {
    expect([said, callsHer(said, 'Nova')]).toEqual([said, true])
  }
  for (const said of ['Hestia non parte', 'ciao', 'Ciao Hestiana', 'apri Hestia', 'Hestia.sln non compila', 'novanta', 'Ciao Claude, guarda Hestia', '/hestia', 'Hestia-WebUI: errore']) {
    expect([said, callsHer(said, 'Nova')]).toEqual([said, false])
  }
})

test('called by name in a new chat she is on for that very message; never after an off by hand', OPTIONS, async ($, on) => {
  engine(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.prompt.submit({ text: 'Fix the login page', origin: { kind: 'composer' } } as any)
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('deny')
  await $.prompt.submit({ text: 'Ciao Hestia, come va?', origin: { kind: 'composer' } } as any)
  expect((await $.prompt.compose(compose as any)).sections.at(-1)?.id).toBe('hestia:persona')
  await $.command.run({ command: 'hestia', args: '' } as any)
  await $.prompt.submit({ text: 'Ciao Hestia', origin: { kind: 'composer' } } as any)
  expect((await $.tool.check({ tool: TOOL, input: {} } as any)).decision).toBe('deny')
})

test('an address that cannot answer is said at once', { options: { url: 'http://localhost:19015/', default_mode: 'off' } }, async ($, on) => {
  engine(on)
  expect(['http://localhost:19015', 'https://h.example.org', 'https://x.org/hestia'].every(goodAddress)).toBe(true)
  expect(['http://localhost:19015/', 'http://localhost:19015/mcp', 'localhost:19015', 'https://x.org/a/'].some(goodAddress)).toBe(false)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const { text } = await $.command.run({ command: 'hestia', args: 'on' } as any)
  expect(text).toMatch(/http:\/\/localhost:19015/)
})

test('memories saved by Claude are counted one by one', async () => {
  expect(savedBy({ content: [{ type: 'text', text: '{"saved":[{"fact":"a"},{"fact":"b"}]}' }] })).toBe(2)
  expect(savedBy([{ type: 'text', text: '{"saved":[],"skipped":["a"]}' }])).toBe(0)
  expect(savedBy('{"saved":[1,2,3]}')).toBe(3)
  expect(savedBy({ saved: [1] })).toBe(1)
  expect(savedBy('Saved.')).toBe(1)
})

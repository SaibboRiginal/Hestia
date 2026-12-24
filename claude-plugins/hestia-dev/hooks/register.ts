// «hestia-dev» guards (docs/work/2026-10-30-hestia-in-claude §3.8): CLAUDE.md «never touch .env, tokens, data/
// folders; never commit secrets» made a refusal instead of a hope. Only inside a Hestia checkout.
import type { EngineInterface, Register } from 'claude-code'

// .env and its variants (.env.example is the documented template and stays editable), any data/ folder.
export const PROTECTED = /(^|[\\/])(\.env(\.(?!example$)[^\\/]+)?|data)($|[\\/])/
// Compared as strings: a build without one of these tools still loads the guard.
const FILE_TOOLS = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit'])
const TOKEN_LIKE = /(hst_|hso_|hsr_)[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|\b\d{8,10}:[A-Za-z0-9_-]{35}\b/

// The part of the path inside the Hestia checkout that holds the file («Hestia-Hub/data/x»); null elsewhere, so a «data»
// folder of another project, or one above the checkout (D:\\data\\Hestia), is never refused.
async function insideHestia($: EngineInterface, path: string): Promise<string | null> {
  const full = /^([a-z]:)?[\\/]/i.test(path) ? path : `${await $.session.cwd()}/${path}`
  const parts = full.replace(/\\/g, '/').split('/')
  for (let i = parts.length - 1; i > 0; i--) {
    if (await $.fs.exists([...parts.slice(0, i), 'docker-compose.global.yml'].join('/'))) return parts.slice(i).join('/')
  }
  return null
}

export const register: Register = on => {
  on('tool.call', async ($, e, next) => {
    if (!FILE_TOOLS.has(String(e.tool))) return next(e)
    const path = String((e as { file_path?: string; notebook_path?: string }).file_path ?? (e as { notebook_path?: string }).notebook_path ?? '')
    const inside = path ? await insideHestia($, path) : null
    if (inside === null) return next(e)
    if (PROTECTED.test(inside)) return { deny: `hestia-dev: ${path} is a secret or data path; CLAUDE.md says never touch it.` }
    const w = e as { content?: string; new_string?: string; new_source?: string; edits?: { new_string?: string }[] }
    const text = [w.content, w.new_string, w.new_source, ...(Array.isArray(w.edits) ? w.edits.map(x => x?.new_string) : [])].filter(Boolean).join('\n')
    if (TOKEN_LIKE.test(text)) return { deny: 'hestia-dev: this text looks like a token or key; secrets go in .env only.' }
    return next(e)
  }).catch(($, e, next) => (next.called ? next(e) : { deny: 'hestia-dev: its guard failed.' }))

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    if (/\bgit\s+push\b/.test(e.command) && (await insideHestia($, `${await $.session.cwd()}/x`)) !== null && !/precheck\.py/.test(e.command)) {
      $.ui.toast('Hestia: run python tools/governance/precheck.py before pushing (0 failed).')
    }
    return next(e)
  })
}

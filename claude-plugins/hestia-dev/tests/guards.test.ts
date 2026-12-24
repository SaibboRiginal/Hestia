import { expect, test } from 'claude-code/testing'

test('secrets and data paths are refused, normal files pass', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.toast', () => ({ value: undefined }))
  on('fs.exists', (_: unknown, e: any) => ({ value: e.path === '/data/repo/docker-compose.global.yml' }))
  const env = await $.tool.call({ tool: 'Edit', file_path: '/data/repo/.env', old_string: 'a', new_string: 'b' } as any)
  expect((env as any).deny).toBeDefined()
  const data = await $.tool.call({ tool: 'Write', file_path: '/data/repo/Hestia-Archive/data/db.sqlite', content: 'x' } as any)
  expect((data as any).deny).toBeDefined()
  const token = await $.tool.call({ tool: 'Write', file_path: '/data/repo/a.py', content: 'T = "hst_abcdefghijklmnopqrstuvwxyz"' } as any)
  expect((token as any).deny).toBeDefined()
  const example = await $.tool.call({ tool: 'Edit', file_path: '/data/repo/.env.example', old_string: 'a', new_string: 'b' } as any)
  expect((example as any).deny).toBeUndefined()
  const ok = await $.tool.call({ tool: 'Write', file_path: '/data/repo/Hestia-Oracle/app/main.py', content: 'x = 1' } as any)
  expect((ok as any).deny).toBeUndefined()
  // The checkout itself may live under a «data» folder; another project is not ours to guard.
  const other = await $.tool.call({ tool: 'Write', file_path: '/work/shop/data/list.csv', content: 'x' } as any)
  expect((other as any).deny).toBeUndefined()
})

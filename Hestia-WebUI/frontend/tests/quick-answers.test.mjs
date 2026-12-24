/** Quick maths of the «Search everything» box (docs/work/2026-12-23-three-review-rounds): numbers as each language writes them. */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const dir = fileURLToPath(new URL('../src/app/features/plugins/', import.meta.url));
const out = join(mkdtempSync(join(tmpdir(), 'quick-')), 'quick.mjs');
const { outputFiles } = await build({
  stdin: { contents: "export * from './quick-answers';", resolveDir: dir, loader: 'ts' },
  bundle: true, format: 'esm', write: false, tsconfigRaw: { compilerOptions: { experimentalDecorators: true } },
});
writeFileSync(out, outputFiles[0].text);
const { quickMath } = await import(pathToFileURL(out).href);
const result = (q, locale) => quickMath(q, locale)?.split(' = ')[1].replace(/\u00a0|\u202f/g, ' ');

test('thousands and decimals follow the language', () => {
  assert.equal(result('1.250*2', 'it'), '2500');
  assert.equal(result('1.250,5*2', 'it'), '2501');
  assert.equal(result('1.234.567+0', 'it'), '1.234.567');
  assert.equal(result('1,250*2', 'en'), '2,500');
  assert.equal(result('1.250*2', 'en'), '2.5');
});

test('a point or a comma is still a decimal where it cannot be a thousands mark', () => {
  assert.equal(result('0.125*8', 'it'), '1');
  assert.equal(result('3,5*2', 'it'), '7');
  assert.equal(result('3.5*2', 'it'), '7');
  assert.equal(result('200 + 15%', 'it'), '230');
});

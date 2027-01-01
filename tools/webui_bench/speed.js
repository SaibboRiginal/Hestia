/* How much work the home gives to a phone, with and without the characters and the effects.
 *
 *   cd Hestia-WebUI/frontend && npx ng build && cd -
 *   node tools/webui_bench/speed.js              nobody, both, snow (about a minute)
 *   node tools/webui_bench/speed.js pet assistant   only these
 *
 * A Pixel 7 with the processor slowed down 6 times (a cheap phone). «busy» = share of the time the page's own thread
 * works: over 100 minus what the browser needs it skips frames. «late» = frames that took more than 25 ms.
 * The picture is painted by the processor here, on a phone by its graphics chip: good to compare cases, not as a true number. */
const { spawn } = require('child_process');
const path = require('path');
const { chromium, devices } = require('playwright');

const CASES = {
  nobody: { PET: '0', ASSISTANT: '0' },
  assistant: { PET: '0' },
  pet: { ASSISTANT: '0' },
  both: {},
  falling: { EFFECT: 'snow' },
  leaves: { EFFECT: 'leaves' },
  garland: { GARLAND: 'lights' },
  snow: { EFFECT: 'snow', TOPPING: 'snow', GARLAND: 'lights' },
};
const SLOW = 6, SECONDS = 3;
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function measure(page, cdp, act) {
  const read = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(m => [m.name, m.value]));
  await page.evaluate(() => { const g = window.gaps = []; let t = performance.now(); window.counting = true;
    const f = () => { const n = performance.now(); g.push(n - t); t = n; if (window.counting) requestAnimationFrame(f); }; requestAnimationFrame(f); });
  const a = await read(), from = Date.now();
  await act();
  const b = await read(), s = (Date.now() - from) / 1000;
  const gaps = await page.evaluate(() => { window.counting = false; return window.gaps; });
  const pct = k => Math.round((b[k] - a[k]) / s * 100);
  return { busy: pct('TaskDuration'), script: pct('ScriptDuration'), layout: pct('LayoutDuration') + pct('RecalcStyleDuration'),
           late: `${gaps.filter(g => g > 25).length}/${gaps.length}`, worst: Math.round(Math.max(...gaps)) };
}

(async () => {
  const want = process.argv.slice(2), rows = [];
  const browser = await chromium.launch();
  let port = 8130;
  for (const [name, env] of Object.entries(CASES)) {
    if (!(want.length ? want : ['nobody', 'both', 'snow']).includes(name)) continue;
    const server = spawn('python3', [path.join(__dirname, 'server.py')], { env: { ...process.env, PORT: String(++port), ...env }, stdio: ['ignore', 'pipe', 'inherit'] });
    await new Promise(r => server.stdout.once('data', r));
    const page = await (await browser.newContext({ ...devices['Pixel 7'] })).newPage(), cdp = await page.context().newCDPSession(page);
    await page.addInitScript(() => localStorage.setItem('hestia_setup_done', '1'));
    await cdp.send('Performance.enable');
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: SLOW });
    await page.goto(`http://127.0.0.1:${port}/`);
    await sleep(4000);
    rows.push({ name, what: 'rest', ...await measure(page, cdp, () => sleep(SECONDS * 1000)) });
    rows.push({ name, what: 'scroll', ...await measure(page, cdp, async () => {
      for (const end = Date.now() + SECONDS * 1000; Date.now() < end;)
        for (const d of [-500, 500]) await cdp.send('Input.synthesizeScrollGesture', { x: 200, y: 560, yDistance: d, speed: 900, gestureSourceType: 'touch' });
    }) });
    rows.push({ name, what: 'writing', ...await measure(page, cdp, async () => {
      await page.locator('textarea').first().tap();
      for (const end = Date.now() + SECONDS * 1000; Date.now() < end;) { await page.keyboard.type('a'); await sleep(120); }
    }) });
    await page.close();
    server.kill();
  }
  await browser.close();
  console.table(rows);
})();

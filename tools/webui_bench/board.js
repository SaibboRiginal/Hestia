/* The blocks of the home and of the widgets page, moved and resized by hand: a mouse on a computer, a finger on a phone.
 *
 *   cd Hestia-WebUI/frontend && npx ng build && cd -
 *   node tools/webui_bench/board.js [folder for the pictures]      about 30 seconds, ends with «ok» or what is wrong */
const { spawn } = require('child_process');
const path = require('path');
const { chromium, devices } = require('playwright');
const out = process.argv[2], wrong = [];
const check = (ok, what) => { if (!ok) wrong.push(what); };

/** Boxes of the blocks on screen, in their order of place; nobody on another, nobody outside. */
const read = page => page.evaluate(() => {
  const b = [...document.querySelectorAll('hx-board')].find(n => n.clientWidth), r = b.getBoundingClientRect();
  return { left: r.left, right: r.right, blocks: [...b.children].filter(n => n.dataset.block && !n.hidden).map(n => { const q = n.getBoundingClientRect(); return { id: n.dataset.block, x: q.x, y: q.y, w: q.width, h: q.height }; }) };
});
const tidy = (b, name) => {
  check(b.blocks.length > 3, `${name}: ${b.blocks.length} blocks`);
  for (const p of b.blocks) { check(p.x >= b.left - 1 && p.x + p.w <= b.right + 1, `${name}: ${p.id} goes out`); for (const q of b.blocks) if (p.id < q.id && p.x < q.x + q.w - 1 && q.x < p.x + p.w - 1 && p.y < q.y + q.h - 1 && q.y < p.y + p.h - 1) wrong.push(`${name}: ${p.id} on ${q.id}`); }
};

async function hands(page, touch) {
  const cdp = touch && await page.context().newCDPSession(page);
  const send = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
  return async (from, to, hold) => {
    if (!touch) { await page.mouse.move(...from); await page.mouse.down(); await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, { steps: 5 }); await page.mouse.move(...to, { steps: 5 }); await page.mouse.up(); }
    else { await send('touchStart', ...from); if (hold) await page.waitForTimeout(260); for (let i = 1; i <= 10; i++) await send('touchMove', from[0] + (to[0] - from[0]) * i / 10, from[1] + (to[1] - from[1]) * i / 10); await send('touchEnd'); }
    await page.waitForTimeout(300);
  };
}

(async () => {
  const browser = await chromium.launch(), port = 8140;
  await Promise.all([['phone', '/', 1], ['pc', '/', 0], ['phone-widgets', '/home', 1], ['pc-widgets', '/home', 0]].map(async ([name, url, touch], n) => {
    const server = spawn('python3', [path.join(__dirname, 'server.py')], { env: { ...process.env, PORT: String(port + n), PET: '0', EFFECT: 'snow' }, stdio: ['ignore', 'pipe', 'inherit'] });
    await new Promise(r => server.stdout.once('data', r));
    const page = await (await browser.newContext(touch ? devices['Pixel 7'] : { viewport: { width: 1366, height: 900 } })).newPage();
    page.on('pageerror', e => wrong.push(`${name}: ${e.message}`));
    await page.addInitScript(() => localStorage.setItem('hestia_setup_done', '1'));
    await page.goto(`http://127.0.0.1:${port + n}${url}`);
    await page.waitForFunction(() => [...document.querySelectorAll('hx-board')].some(b => b.clientWidth && b.children.length > 3));
    await page.waitForTimeout(1500);
    const shot = what => out && page.screenshot({ path: path.join(out, `board-${name}-${what}.png`) }), pull = await hands(page, touch);
    tidy(await read(page), `${name} at first`); await shot('first');
    await page.getByRole('button', { name: url === '/' ? 'Arrange' : 'Edit', exact: true }).click();
    await page.evaluate(() => document.querySelector('hx-board').scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(400);
    const a = (await read(page)).blocks[0];
    await pull([a.x + a.w - 6, a.y + a.h - 6], [a.x + a.w + (touch ? 190 : 230), a.y + a.h + 70]);
    let b = await read(page), now = b.blocks.find(q => q.id === a.id);
    tidy(b, `${name} resized`); check(now.w > a.w + 60 && now.h > a.h + 40, `${name}: the corner does not resize (${Math.round(a.w)}x${Math.round(a.h)} → ${Math.round(now.w)}x${Math.round(now.h)})`);
    const last = b.blocks[1];
    await pull([now.x + 60, now.y + 20], [last.x + last.w / 2, last.y + last.h / 2 + 10], true);
    b = await read(page); tidy(b, `${name} moved`);
    const at = b.blocks.find(q => q.id === a.id);
    check(Math.abs(at.y - now.y) + Math.abs(at.x - now.x) > 20, `${name}: the block does not move`);
    await shot('arranging');
    await page.evaluate(() => document.querySelector('hx-board').shadowRoot.querySelector('[data-do=done]').click());
    await page.waitForTimeout(500);
    await page.reload();
    await page.waitForFunction(() => [...document.querySelectorAll('hx-board')].some(q => q.clientWidth && q.children.length > 3));
    await page.waitForTimeout(1200);
    b = await read(page); tidy(b, `${name} reloaded`);
    const again = b.blocks.find(q => q.id === a.id);
    check(Math.abs(again.w - at.w) < 3 && Math.abs(again.h - at.h) < 3, `${name}: the size is not kept`);
    await shot('after');
    server.kill();
  }));
  await browser.close();
  console.log(wrong.length ? wrong.join('\n') : 'ok');
  process.exit(wrong.length ? 1 : 0);
})();

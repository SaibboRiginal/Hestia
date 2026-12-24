"""Every button of the WebUI, pressed for real (area ``buttons`` of ``cloud_test.py flows``).

For every page (pages of the modules, Home, chat, Settings, system pages, one detail page of each kind) it lists what can
be pressed inside the shadow roots too, and for each one: fresh page, a real click, then looks at what happened. A button
is reported when the click can't reach it (covered, outside the screen), when nothing at all happens, when a script
breaks, a call fails, or a red notice shows. What a click opens (dialog, menu, drawer) is crawled the same way, with
its fields filled in like a person would. The phone pass checks that each thing can really be touched.

  python tools/cloud_test.py flows buttons                  everything (~15 min, 4 browsers)
  BUTTONS_PAGES="/p/scout/houses /home" … flows buttons     only these pages
Data on the bench is changed and deleted: run it last. Report: .cloud-test/flows/buttons.json
"""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import time

# Pressing these would stop, update or open the bench itself: listed as «not pressed», checked by reach only.
INTERNAL = re.compile(r"\b(alt\d?|pl|f)::|\bNone\b|\bnull\b|Traceback|[a-z]+_[a-z]+_[a-z]+")
NOT_PRESSED = re.compile(r"riavvia|aggiorna hestia|ripristina|installa|esci$|log out|arresta|spegni il|fuori casa|tunnel|"
                         r"scarica modell|avvia (il )?backup|svuota tutto|elimina tutt", re.I)
# Whatever a button is called, these never leave the browser: a public tunnel, an update, a restart, an install.
NEVER_SENT = re.compile(r"/(tunnel|update/(apply|back|answer)|restart|install|rollback|brain/pull|voice/pull|(models|voice)/library/downloads)(/|\?|$)")
# Calls of the frame around the page: the page is ready without them.
BACKGROUND = re.compile(r"/hubs?/|/webui/settings$|central-settings|/presence|/counts|/finance/summary|/ui/chats|appearance/now|/now\b")
FOLLOWED: set = set()
SAME, ALIKE, DEPTH = 2, 10, 3          # same label · same look with other labels · dialogs inside dialogs

COLLECT = r"""(scope) => {
  const deep = []; const up = e => e.parentElement || (e.getRootNode && e.getRootNode().host) || null;
  const walk = r => { for (const e of r.querySelectorAll('*')) { deep.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
  walk(document);
  const within = (e, sel) => { for (let x = e; x; x = up(x)) if (x.matches && x.matches(sel)) return x; return null; };
  const OVER = '[role=dialog],[role=menu],.menu,.dlg,.pop,.modal,.drawer,dialog,.sheet';
  const over = deep.filter(e => e.matches(OVER) && e.getClientRects().length);
  const shown = e => { const s = getComputedStyle(e), b = e.getBoundingClientRect();
    return b.width > 0 && b.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.pointerEvents !== 'none'; };
  const label = e => { const h = e.getRootNode().host;
    const t = [e.getAttribute('aria-label'), e.innerText, e.textContent, e.title, e.placeholder, h && h.getAttribute('label'), h && h.title, h && h.innerText, h && h.getAttribute('icon'), e.name].find(x => x && x.trim()) || '';
    return t.replace(/\s+/g, ' ').trim().slice(0, 70); };
  const out = []; let i = 0; window.__press = [];
  for (const e of deep) {
    const css = getComputedStyle(e);
    const native = e.matches('button,a[href],summary,select,input[type=checkbox],input[type=radio],input[type=range],input[type=color],[role=button],[role=tab],[role=switch],[role=menuitem],[role=option]');
    const pointer = !native && css.cursor === 'pointer' && up(e) && getComputedStyle(up(e)).cursor !== 'pointer' && !within(e, 'label,button,a,summary');
    if (!native && !pointer) continue;
    if (!shown(e)) continue;
    const inOver = !!within(e, OVER);
    if (scope === 'main' ? (!within(e, 'main') || inOver) : scope === 'over' ? !inOver : (within(e, 'main') || inOver)) continue;
    const off = e.disabled || e.getAttribute('aria-disabled') === 'true';
    const host = e.getRootNode().host; let look = (host ? host.tagName : '') + '|' + e.tagName + '|' + (e.getAttribute('class') || '').replace(/\b(on|active|selected|sel|open)\b/g, '').trim();
    if (e.tagName === 'A') look += '|' + e.getAttribute('href');
    window.__press.push(e);
    out.push({ i: i++, tag: e.tagName.toLowerCase(), type: e.type || '', text: label(e), look, off, title: e.title || '',
               href: e.tagName === 'A' ? e.getAttribute('href') : null, on: /\b(on|active|selected)\b/.test(e.getAttribute('class') || '') || e.getAttribute('aria-selected') === 'true' || e.getAttribute('aria-pressed') === 'true' || e.getAttribute('aria-current') === 'page' });
  }
  return { items: out, over: over.length };
}"""
STATE = r"""() => { let s = ''; const walk = r => { for (const e of r.querySelectorAll('*')) {
    if (e.closest && e.closest('app-characters,hx-characters,app-appearance-layer,.toast')) continue;
    s += e.tagName + (e.getAttribute('class') || '') + (e.getAttribute('aria-expanded') || '') + (e.getAttribute('aria-pressed') || '') + (e.getAttribute('aria-selected') || '') + (e.open === true ? 'o' : '') + (e.checked === true ? 'c' : '');
    if (e.matches('input,textarea,select')) s += e.value;
    for (const n of e.childNodes) if (n.nodeType === 3) s += n.textContent;
    if (e.shadowRoot) walk(e.shadowRoot); } };
  walk(document); let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return h + ':' + s.length + ':' + Math.round([...document.querySelectorAll('main *')].reduce((a, e) => a + e.scrollTop, 0)) + ':' + (document.activeElement && document.activeElement.tagName); }"""
TOASTS = r"""() => [...document.querySelectorAll('.toast')].map(t => (t.dataset.tone || '') + ': ' + (t.querySelector('.txt') || t).textContent.trim())"""
SPIN = r"""() => { let n = 0; const walk = r => { for (const e of r.querySelectorAll('*')) { if (/spinner/i.test(e.tagName + (e.getAttribute('class') || '')) && e.getClientRects().length) n++;
  if (e.shadowRoot) walk(e.shadowRoot); } }; walk(document); return n; }"""
FILL = r"""() => { const OVER='[role=dialog],.dlg,.pop,.modal,.drawer,dialog,.sheet'; const up = e => e.parentElement || (e.getRootNode && e.getRootNode().host) || null;
  let n = 0; const walk = r => { for (const e of r.querySelectorAll('*')) { if (e.shadowRoot) walk(e.shadowRoot);
    if (!e.matches('input,textarea,select') || e.disabled || e.readOnly || !e.getClientRects().length) continue;
    let x = e; while (x && !(x.matches && x.matches(OVER))) x = up(x); if (!x) continue;
    if (e.value && e.type !== 'checkbox') continue;
    const v = { number: '3', date: '2026-12-24', time: '18:30', 'datetime-local': '2026-12-24T18:30', url: 'https://example.org/prova', email: 'prova@example.org', tel: '3330000000', color: '#aa3300', month: '2026-12', week: '2026-W52' }[e.type];
    if (['checkbox', 'radio', 'file', 'range', 'password'].includes(e.type)) continue;
    if (e.tagName === 'SELECT') { const o = [...e.options].find(o => o.value && !o.disabled); if (!o) continue; e.value = o.value; }
    else { const p = Object.getOwnPropertyDescriptor(e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, 'value'); p.set.call(e, v || 'Prova banco'); }
    e.dispatchEvent(new Event('input', { bubbles: true, composed: true })); e.dispatchEvent(new Event('change', { bubbles: true })); n++; } };
  walk(document); return n; }"""


def key(it: dict) -> tuple:
    return it["tag"], it["look"], it["text"]


class Crawl:
    def __init__(self, web: str, page):
        self.web, self.pg, self.found = web, page, []
        self.calls: list = []
        self.breaks: list = []
        self.effects: list = []
        self.went: set = set()
        self.clean = ""
        self.flying = 0
        page.route(NEVER_SENT, lambda r: r.fulfill(status=200, json={"status": "ok"}) if r.request.method != "GET" else r.continue_())
        page.on("pageerror", lambda e: self.breaks.append(str(e)[:300]))
        page.on("console", lambda m: self.breaks.append("console: " + m.text[:300]) if m.type == "error" and "Failed to load" not in m.text else None)
        page.on("request", lambda r: self._sent(r))
        page.on("response", lambda r: self.calls.append((r.request.method, r.url.replace(web, "")[:200], r.status)) if r.request.resource_type in ("fetch", "xhr") else None)
        page.on("requestfinished", lambda r: self._done(r))
        page.on("requestfailed", lambda r: self._done(r))
        page.on("popup", lambda p: (self.effects.append("window"), p.close()))
        page.on("download", lambda d: self.effects.append("download"))
        page.on("filechooser", lambda f: self.effects.append("file"))
        page.on("dialog", lambda d: (self.effects.append("browser dialog"), d.dismiss()))

    def _sent(self, r):
        if r.resource_type in ("fetch", "xhr") and not BACKGROUND.search(r.url):
            self.flying += 1

    def _done(self, r):
        if r.resource_type in ("fetch", "xhr") and not BACKGROUND.search(r.url):
            self.flying = max(0, self.flying - 1)

    def quiet(self, least: int = 250, most: float = 8) -> bool:
        self.pg.wait_for_timeout(least)
        end, calm = time.time() + most, 0
        while time.time() < end:
            calm = calm + 1 if not self.flying else 0
            if calm >= 3:
                return True
            self.pg.wait_for_timeout(80)
        return False

    def open(self, url: str) -> None:
        """The page as new; when the last press changed nothing the same page is kept."""
        if self.clean == url and self.pg.url == self.web + url:
            return
        self.clean = ""
        self.flying = 0
        self.pg.goto(self.web + url, wait_until="load", timeout=30000)
        self.quiet(350)
        end, last = time.time() + 10, -1                      # drawn to the end: nothing turning, no new thing to press
        while time.time() < end:
            n = -1 if self.pg.evaluate(SPIN) else len(self.items("main"))
            if n == last and n >= 0:
                break
            last = n
            self.pg.wait_for_timeout(250)

    def items(self, scope: str) -> list[dict]:
        return self.pg.evaluate(COLLECT, scope)["items"]

    def handle(self, it: dict, scope: str):
        """The same thing again on a fresh page: same tag, look and words, same place among its twins."""
        for _ in range(24):                                          # a list that arrives a moment later
            same = [x for x in self.items(scope) if key(x) == it["key"]]
            if len(same) > it["nth"]:
                break
            self.pg.wait_for_timeout(250)
        else:
            return None
        return self.pg.evaluate_handle("i => window.__press[i]", same[it["nth"]]["i"]).as_element()

    def pick(self, items: list[dict]) -> list[dict]:
        labels: dict = {}
        looks: dict = {}
        out = []
        for it in items:
            k = key(it)
            nth = labels[k] = labels.get(k, -1) + 1
            looks.setdefault(it["look"], set()).add(it["text"])
            if nth < SAME and len(looks[it["look"]]) <= ALIKE:
                out.append({**it, "key": k, "nth": nth})
        return out

    def report(self, path: list, what: str, **more) -> None:
        self.found.append({"page": self.url, "path": [p["text"] or p["look"] for p in path], "what": what, **more})

    def press(self, it: dict, scope: str, path: list) -> str:
        """Click and tell what happened: the words of the effect, '' when nothing did."""
        el = self.handle(it, scope)
        if not el:
            return "gone"
        before, url = self.pg.evaluate(STATE), self.pg.url
        toasts = set(self.pg.evaluate(TOASTS))
        self.calls.clear(), self.breaks.clear(), self.effects.clear()
        try:
            if it["tag"] == "select":
                vals = el.evaluate("e => [...e.options].filter(o => !o.disabled && o.value !== e.value).map(o => o.value)")
                if not vals:
                    return "one choice"
                el.select_option(value=vals[0], timeout=3000)
            elif it["type"] == "range":
                el.press("ArrowRight", timeout=3000)
            else:
                el.click(timeout=3000)
        except Exception as exc:
            text = str(exc)
            m = re.search(r"(<[^>]+>)[^\n]*(?:intercepts pointer events)", text)
            self.report(path, "can't be pressed: " + (m[1][:120] if m else text.splitlines()[0][:160]))
            return "unreachable"
        calm = self.quiet()
        after = self.pg.evaluate(STATE)
        said = [t for t in self.pg.evaluate(TOASTS) if t not in toasts]
        red = [t for t in said if t.startswith("danger")]
        # «already marked» (409) told in a calm notice is an answer, not a failure
        bad = [c for c in self.calls if c[2] >= 400 and not (c[2] == 409 and said and not red)]
        if self.breaks:
            self.report(path, "script error", detail=[*dict.fromkeys(self.breaks)][:3])
        if bad or red:
            self.report(path, "failed", calls=[*dict.fromkeys(bad)][:4], notice=red)
        if not calm:
            self.report(path, "still waiting after 8 s", calls=self.calls[-3:])
        wrote = [c for c in self.calls if c[0] != "GET"]
        if self.pg.url != url:
            self.went.add(self.pg.url.replace(self.web, ""))
            return "page"
        if self.effects:
            return self.effects[0]
        if wrote:
            return "saved"
        if after != before:
            return "changed"
        return "read" if self.calls else ("" if not it["on"] else "already on")

    def crawl(self, url: str, path: list | None = None, scopes: list | None = None, log: list | None = None) -> None:
        path, scopes, log = path or [], scopes or [], log if log is not None else []
        self.url = url
        if len(path) >= DEPTH:
            return
        scope = "over" if path else "main"
        self.open(url)
        for p, s in zip(path, scopes):
            el = self.handle(p, s)
            if not el:
                return
            el.click(timeout=3000)
            self.quiet()
        todo = self.pick(self.items(scope))
        fresh = self.pg.evaluate(STATE)
        for it in todo:
            here = [*path, it]
            if it["off"]:
                log.append({"page": url, "path": [p["text"] for p in here], "did": "off"})
                if not path:
                    continue
            if NOT_PRESSED.search(it["text"]):
                log.append({"page": url, "path": [p["text"] for p in here], "did": "not pressed"})
                continue
            to = (it["href"] or "").split("#")[0]
            if to.startswith("/") and not path:                     # a link: followed once in the whole run, then only touched
                if to in FOLLOWED or to == url:
                    try:
                        self.open(url)
                        el = self.handle(it, scope)
                        el and el.click(trial=True, timeout=2500)
                        log.append({"page": url, "path": [it["text"]], "did": "link"})
                    except Exception as exc:
                        self.report(here, "can't be pressed: " + str(exc).splitlines()[0][:160])
                    continue
                FOLLOWED.add(to)
            try:
                self.open(url)
                ok = True
                for p, s in zip(path, scopes):
                    el = self.handle(p, s)
                    if not el:
                        ok = False
                        break
                    el.click(timeout=3000)
                    self.quiet()
                if not ok:
                    log.append({"page": url, "path": [p["text"] for p in here], "did": "gone"})
                    continue
                if path and self.pg.evaluate(FILL):
                    self.pg.wait_for_timeout(120)
                if it["off"] and any(key(x) == it["key"] and x["off"] for x in self.items(scope)):
                    log.append({"page": url, "path": [p["text"] for p in here], "did": "off, fields filled"})
                    continue
                overs = self.pg.evaluate(COLLECT, "over")
                did = self.press(it, scope, here)
                log.append({"page": url, "path": [p["text"] or p["look"] for p in here], "did": did or "NOTHING"})
                self.clean = url if not path and did in ("", "already on", "gone", "one choice", "unreachable") else ""
                if not did:
                    self.report(here, "nothing happens", look=it["look"])
                inner = len(log)
                if did in ("changed", "read") and it["tag"] != "select":
                    now = self.pg.evaluate(COLLECT, "over")
                    was = {key(x) for x in overs["items"]}
                    if now["over"] > overs["over"] or (now["items"] and any(key(x) not in was for x in now["items"]) and not path):
                        self.crawl(url, here, [*scopes, scope], log)
                        self.url = url
                    elif self.pg.evaluate(SPIN):
                        self.pg.wait_for_timeout(3000)
                        if self.pg.evaluate(SPIN):
                            self.report(here, "still turning")
                    if len(log) == inner and not path and did == "changed":      # closed with Esc or a second press: same page again
                        self.pg.keyboard.press("Escape")
                        self.pg.wait_for_timeout(120)
                        if self.pg.evaluate(STATE).split(":")[:2] == fresh.split(":")[:2]:
                            self.clean = url
            except Exception as exc:
                self.report(here, "crawler: " + str(exc).splitlines()[0][:200])

    def reach(self, url: str) -> None:
        """Every thing on the page can be touched (nothing on top, not outside the screen)."""
        self.url = url
        self.open(url)
        for it in self.pick(self.items("main")):
            if it["off"]:
                continue
            el = self.handle(it, "main")
            try:
                if el:
                    el.click(trial=True, timeout=1500)
            except Exception as exc:
                m = re.search(r"(<[^>]+>)[^\n]*(?:intercepts pointer events)", str(exc))
                self.report([it], "phone: can't be touched: " + (m[1][:140] if m else str(exc).splitlines()[0][:140]))


def pages(http, web: str) -> list[str]:
    cat = http("GET", f"{web}/api/webui/plugins/catalog")[1]
    rows = cat["contributions"]["webui"]["page"]
    return ["/today", "/home", "/settings?level=technical", "/system", "/discover", "/agenda", "/notifications", "/chat",
            "/spaces", "/connections", "/machines", "/updates", "/download", "/setup?step=voice", "/setup?step=away"] + [
        f"/p/{p['module']}/{p['local_id']}" for p in rows if not p.get("detail") and ":" not in p["local_id"]]


def flow_buttons(ctx: dict) -> None:
    from flows import SHOTS, WEBUI, browser, http, need, step
    todo = os.environ.get("BUTTONS_PAGES", "").split() or pages(http, WEBUI)
    mode = os.environ.get("BUTTONS_MODE", "press reach").split()
    work: queue.Queue = queue.Queue()
    for m in mode:
        for u in todo:
            work.put((m, u))
    found: list = []
    log: list = []
    lock = threading.Lock()
    known = {u.split("?")[0] for u in todo}

    def details(went: set) -> None:
        """One detail page of each kind, met while pressing."""
        for u in sorted(went):
            kind = "/".join(u.split("?")[0].split("/")[:4])
            if len(u.split("?")[0].split("/")) > 4 and f"{kind}/*" not in known:
                known.add(f"{kind}/*")
                for m in mode:
                    work.put((m, u))
    SHOTS.mkdir(parents=True, exist_ok=True)

    def worker():
        pw, br = browser()
        while True:
            try:
                m, u = work.get_nowait()
            except queue.Empty:
                break
            phone = m == "reach"
            c = br.new_context(viewport={"width": 390, "height": 844} if phone else {"width": 1440, "height": 900}, locale="it-IT",
                               timezone_id="Europe/Rome", has_touch=phone, is_mobile=phone, reduced_motion="reduce")
            pg = c.new_page()
            pg.add_init_script("sessionStorage.setItem('hestia_setup_seen','1')")
            crawl, mine = Crawl(WEBUI, pg), []
            try:
                crawl.reach(u) if phone else crawl.crawl(u, log=mine)
            except Exception as exc:
                crawl.report([], "crawler: " + str(exc).splitlines()[0][:200])
            c.close()
            with lock:
                details(crawl.went)
                found.extend(crawl.found)
                log.extend(mine)
                (SHOTS / "buttons.json").write_text(json.dumps({"found": found, "log": log}, ensure_ascii=False, indent=1))
                print(f"  {m} {u}: {len(mine)} pressed, {len(crawl.found)} to look at", flush=True)
        br.close()
        pw.stop()

    def run():
        ts = [threading.Thread(target=worker) for _ in range(3)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        need(not found, f"{len(found)} to look at (buttons.json): " + "; ".join(f"{f['page']} {' › '.join(f['path'])}: {f['what']}" for f in found[:8]))
        return f"{len(log)} things pressed on {len(todo)} pages"
    step("Buttons", "Every button")(run)


def flow_widgets(ctx: dict) -> None:
    """Every widget: added from the catalog by hand, in each size, saved, drawn with something inside, pressed, removed."""
    from flows import RUN, SHOTS, WEBUI, browser, http, need, step
    widgets = http("GET", f"{WEBUI}/api/webui/plugins/catalog")[1]["contributions"]["webui"]["widget"]
    made: dict = {}

    def build():
        pw, br = browser()
        pg = br.new_page(viewport={"width": 1440, "height": 900}, locale="it-IT")
        c = Crawl(WEBUI, pg)
        c.url = "/home"
        c.open("/home")
        pg.locator("hx-page-header hx-menu button").first.click()
        pg.locator("hx-page-header .menu button").nth(1).click()
        pg.locator("hx-modal input").fill(f"Banco {RUN}")
        pg.locator("hx-modal footer button").last.click()
        pg.wait_for_url("**/d/*")
        made["url"] = pg.url.replace(WEBUI, "")
        for n in range(len(widgets)):
            if n:
                pg.locator("hx-page-header button").first.click()
            pg.locator("hx-modal .ci").nth(n).click()
        pg.wait_for_timeout(500)
        need(pg.locator("article.cell").count() == len(widgets), f"cells {pg.locator('.cell').count()} of {len(widgets)}")
        pg.locator("hx-page-header button").last.click()
        c.quiet(800)
        bad = []
        for size in range(4):                                       # each widget in each of its sizes
            pg.reload()
            c.quiet(1500)
            for n in range(pg.locator("article.cell").count()):
                cell = pg.locator("article.cell").nth(n)
                cell.scroll_into_view_if_needed()
                name, text = cell.locator(".wt").inner_text(), " ".join(cell.locator(".wb").inner_text().split())
                box = cell.locator(".wb").evaluate("e => [e.scrollWidth - e.clientWidth, e.querySelectorAll('hx-plugin-outlet').length]")
                if len(text) < 2 and not cell.locator(".wb svg, .wb canvas, .wb img, .wb [class]").count():
                    bad.append(f"{name}: empty (size {size})")
                if box[0] > 3:
                    bad.append(f"{name}: {box[0]} px too wide (size {size})")
                if re.search(r"undefined|NaN|\[object|Non raggiungibile|Invalid Date", text):
                    bad.append(f"{name}: «{text[:90]}» (size {size})")
            pg.screenshot(path=str(SHOTS / f"widgets-{size}.png"), full_page=True)
            pg.locator("hx-page-header button").first.click()
            more = False
            for sel in pg.locator("article.cell select.sz").all():
                vals = sel.evaluate("e => [...e.options].map(o => o.value)")
                if size + 1 < len(vals):
                    more = True
                    sel.select_option(value=vals[size + 1] if sel.input_value() != vals[size + 1] else vals[0])
            pg.locator("hx-page-header button").last.click()
            c.quiet(700)
            if not more:
                break
        bad += [str(x) for x in dict.fromkeys(c.breaks)]
        br.close()
        pw.stop()
        need(not bad, "; ".join(bad))
        return f"{len(widgets)} widgets, all sizes"
    step("Widgets", "Every widget, every size")(build)
    if made.get("url"):
        os.environ["BUTTONS_PAGES"], old = made["url"], os.environ.get("BUTTONS_PAGES", "")
        flow_buttons(ctx)
        os.environ["BUTTONS_PAGES"] = old


RELOADS = {"Lingua", "Language", "Accesso senza token sulla rete di casa", "Access without a token on the home network"}


def flow_knobs(ctx: dict) -> None:
    """Every setting changed by hand on the page (toggle, menu, number, time, text, list, slider), read back, put back."""
    from flows import SHOTS, WEBUI, browser, http, hub, need, step
    api = f"{WEBUI}/api/webui/central-settings"
    # Addresses and presets of the bench itself, and what other pages edit.
    skip = re.compile(r"^(oracle\.(providers|chains|models)$|.*\.(address|url|host|port))")

    def every():
        items = {i["key"]: i for i in http("GET", f"{api}/items")[1]["items"]}
        pw, br = browser()
        bad, done, seen, other = [], 0, set(), []
        if os.environ.get("KNOBS_UNSEEN"):                 # only what the last run did not reach
            seen = set(items) - set(json.loads((SHOTS / "knobs.json").read_text())["unseen"])
        chapters = "you notices voice look spaces health models links copies dev".split()
        where_all = ["/settings", *(f"/settings?chapter={c}" for c in chapters), "/settings?level=technical"]
        for where in os.environ.get("KNOBS_PAGES", " ".join(where_all)).split():
            pg = br.new_page(viewport={"width": 1440, "height": 900}, locale="it-IT")
            c = Crawl(WEBUI, pg)
            c.url = where
            c.open(where)
            try:
                pg.locator("hx-setting").first.wait_for(timeout=8000)
            except Exception:                                        # a chapter of links only
                pg.close()
                continue
            pg.wait_for_timeout(1500)
            more = pg.get_by_role("button", name=re.compile("^(Avanzate|Advanced)"))      # the chapter's advanced ones too
            if more.count() and more.first.get_attribute("aria-pressed") != "true":
                more.first.click()
                pg.wait_for_timeout(700)
            rows = pg.locator("hx-setting")
            names = rows.evaluate_all("l => l.map(e => e.querySelector('.lbl span').textContent.trim())")
            by: dict = {}
            for i in items.values():
                by.setdefault(i["label"], []).append(i)
            order = sorted(range(len(names)), key=lambda n: names[n] in RELOADS)      # they load the page again: last
            for n in order:
                name, row = names[n], rows.nth(n)
                if by.get(name) and all(i["key"] in seen for i in by[name]):
                    continue                                                    # tried on a page before
                if n % 40 == 0:
                    print(f"  {where}: {n} of {len(names)}", flush=True)
                try:
                    row.wait_for(state="attached", timeout=8000)
                except Exception:
                    bad.append(f"{name}: no longer on the page")
                    continue
                text = row.inner_text()
                if INTERNAL.search(text) or re.search(r"undefined|\[object", text):
                    bad.append(f"{name}: technical words «{' '.join(text.split())[:120]}»")
                hit = by.get(name, [])
                ctl = row.locator("hx-setting-control")
                kind = ctl.evaluate("""e => { const q = s => e.querySelector(s); const off = q('[disabled],.off');
                    if (q('a.editor')) return 'link'; if (off) return 'off'; if (q('hx-toggle')) return 'toggle'; if (q('hx-segmented')) return 'segments';
                    if (q('.checks')) return 'checks'; if (q('input[type=range]')) return 'range'; if (q('hx-places-editor')) return 'places';
                    if (q('select.unitsel')) return 'time'; if (q('select')) return 'select'; if (q('hx-time')) return 'clock'; if (q('input[type=number]')) return 'number';
                    if (q('input[type=date]')) return 'date'; if (q('textarea')) return 'area'; return q('input') ? 'text' : 'none'; }""")
                if kind in ("link", "off", "places", "none"):
                    other.append(f"{name} ({kind})")
                    if kind == "none":
                        bad.append(f"{name}: no control")
                    continue
                if any(skip.search(i["key"]) for i in hit):
                    other.append(f"{name} (bench)")
                    continue
                c.calls.clear()
                try:
                    if kind == "toggle":
                        ctl.locator("button,input,[role=switch]").first.click(timeout=3000)
                    elif kind == "segments":
                        ctl.locator("button:not(.on):not([aria-checked=true]):not([aria-pressed=true]):not([aria-selected=true])").first.click(timeout=3000)
                    elif kind == "checks":
                        ctl.locator("input").first.click(timeout=3000)
                    elif kind == "range":
                        ctl.locator("input").first.press("ArrowLeft" if hit and hit[0]["value"] == hit[0].get("max") else "ArrowRight")
                    elif kind == "select":
                        sel = ctl.locator("select").first
                        vals = sel.evaluate("e => [...e.options].filter(o => !o.selected).map(o => o.value)")
                        if not vals:
                            other.append(f"{name} (one choice)")
                            continue
                        sel.select_option(value=vals[0])
                    elif kind in ("number", "time"):
                        box = ctl.locator("input").first
                        v = float(box.input_value() or 0)
                        top = hit[0].get("max") if hit else None
                        new = v - 1 if kind == "number" and top is not None and v + 1 > top else v + 1
                        if hit and hit[0]["type"] == "float" and kind == "number":
                            new = round(v - 0.1 if top is not None and v + 0.1 > top else v + 0.1, 3)
                        box.fill(f"{new:g}")
                        box.press("Enter")
                    elif kind == "clock":
                        ctl.locator("input").first.fill("07:35")
                        ctl.locator("input").first.press("Enter")
                    elif kind == "date":
                        ctl.locator("input").first.fill("1990-05-17")
                        ctl.locator("input").first.press("Tab")
                    else:
                        box = ctl.locator("textarea,input").first
                        old = box.input_value()
                        box.fill(old + ("\nprova" if kind == "area" and hit and hit[0]["type"] == "list" else " prova"))
                        box.press("Tab")
                    if kind == "area" and hit and hit[0]["type"] == "object":           # broken on purpose: it must say so
                        pg.wait_for_timeout(300)
                        if not any(t.startswith("danger") for t in pg.evaluate(TOASTS)):
                            bad.append(f"{name}: broken JSON taken without a word")
                        done += 1
                        continue
                    for _ in range(40):
                        pg.wait_for_timeout(100)
                        puts = [x for x in c.calls if x[0] == "PUT" and "/key/" in x[1]]
                        if puts:
                            break
                    if not puts:
                        bad.append(f"{name} ({kind}): the change is not saved")
                        continue
                    key_ = puts[-1][1].split("/key/")[-1].split("?")[0]
                    seen.add(key_)
                    if puts[-1][2] >= 400:
                        note = " ".join(pg.evaluate(TOASTS))
                        bad.append(f"{key_} ({kind}): refused {puts[-1][2]} {note[:160]}")
                    else:
                        now = {i["key"]: i for i in hub("themis", "GET", "api/settings", query={"module": items[key_]["module"]})[1]["items"]}[key_]
                        if json.dumps(now["value"]) == json.dumps(items[key_]["value"]):
                            bad.append(f"{key_} ({kind}): still {now['value']!r}")
                        done += 1
                    if items[key_]["source"] == "default":
                        hub("themis", "DELETE", f"api/settings/key/{key_}")
                    else:
                        hub("themis", "PUT", f"api/settings/key/{key_}", {"value": items[key_]["value"]})
                except Exception as exc:
                    bad.append(f"{name} ({kind}): {str(exc).splitlines()[0][:140]}")
            bad += [str(x) for x in dict.fromkeys(c.breaks)]
            print(f"  {where}: {len(names)} settings shown", flush=True)
        br.close()
        pw.stop()
        unseen = sorted(set(items) - seen)
        SHOTS.mkdir(parents=True, exist_ok=True)
        (SHOTS / "knobs.json").write_text(json.dumps({"bad": bad, "other": other, "unseen": unseen}, ensure_ascii=False, indent=1))
        need(not bad, f"{len(bad)} (knobs.json): " + "; ".join(bad[:6]))
        return f"{done} settings changed and put back, {len(other)} set elsewhere or off"
    step("Settings", "Every setting")(every)

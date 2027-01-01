/**
 * <calliope-docs> — the documents as files in folders, like the computer's own explorer: the side bar holds the tree, the bar
 * on top goes back, forward and up, the list sorts by column, a file chosen shows itself on the right, the right button (or a
 * long touch) opens the menu. Files are dragged in from the computer and from one folder to another.
 */
import { HestiaElement, bytes, css, html, nothing, plural, talkStyles, tr } from '@hestia/webui-sdk';
import type { ApiResult, HttpMethod, SideItem } from '@hestia/webui-sdk';
import { Doc, Folder, amount, day, fileIcon, folderIcon, kindOf, when } from './files';

const API = '/api/office';
const MAX_MB = 15;
type Sort = 'name' | 'type' | 'date' | 'size';
interface Entry { id: string; name: string; type: string; date: string; size: number; doc?: Doc; folder?: Folder; }
interface Menu { x: number; y: number; at: 'entry' | 'empty' | 'move'; }

export class CalliopeDocs extends HestiaElement {
  static properties = { ...HestiaElement.properties, docs: { state: true }, folders: { state: true }, trash: { state: true }, sel: { state: true }, icons: { state: true },
    sort: { state: true }, down: { state: true }, menu: { state: true }, editing: { state: true }, q: { state: true }, open: { state: true }, pages: { state: true }, over: { state: true }, busy: { state: true } };
  declare docs: Doc[] | null | undefined; declare folders: Folder[]; declare trash: { items: Doc[]; folders: Folder[] };
  declare sel: string[]; declare icons: boolean; declare sort: Sort; declare down: boolean; declare menu: Menu | null;
  /** The entry whose name is being written, 'new' = a folder being made. */
  declare editing: string; declare q: string; declare open: Doc | null; declare pages: number | undefined; declare over: string; declare busy: string;
  private anchor = ''; private hold = 0; private held = false; private place = ''; private asked = '';

  static styles = [...HestiaElement.styles, talkStyles, css`
    .tools { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; min-height: 40px; }
    .nav { width: 38px; height: 38px; flex: none; display: grid; place-items: center; border: 1px solid var(--border); border-radius: 13px; background: var(--surface); color: var(--text); cursor: pointer; }
    .nav:hover:not(:disabled) { border-color: var(--border-strong); } .nav:disabled { opacity: .4; cursor: default; }
    .path { flex: 1; min-width: 0; display: flex; align-items: center; height: 38px; padding: 0 6px; border: 1px solid var(--border); border-radius: 13px; background: var(--surface); overflow: hidden; white-space: nowrap; }
    .path button { border: 0; background: none; font: inherit; font-size: 14px; color: var(--text-2); padding: 5px 8px; border-radius: 9px; cursor: pointer; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
    .path button:hover, .path .over { background: var(--surface-2); } .path button:last-child { color: var(--text); font-weight: 600; flex: 0 1 auto; } .path i { color: var(--text-3); font-style: normal; }
    .find { width: 210px; height: 38px; border-radius: 13px; font-size: 14px; }
    .seg { display: flex; flex: none; padding: 3px; border-radius: 13px; background: var(--surface-2); } .seg button { border: 0; background: none; font: inherit; font-size: 13.5px; color: var(--text-2); height: 32px; padding: 0 12px; border-radius: 10px; cursor: pointer; }
    .seg [aria-pressed=true] { background: var(--surface); color: var(--text); font-weight: 600; box-shadow: var(--shadow-1); }
    .body { display: grid; grid-template-columns: minmax(0, 1fr) 292px; gap: 14px; align-items: start; } .body.wide { grid-template-columns: minmax(0, 1fr); }
    .list { padding: 6px 8px 10px; outline: none; user-select: none; -webkit-user-select: none; } .list.over, .ic.over, .rw.over { box-shadow: inset 0 0 0 2px var(--accent); }
    .rw { display: grid; grid-template-columns: minmax(0, 1fr) 92px 130px 72px; gap: 10px; align-items: center; height: 40px; padding: 0 11px; border-radius: 12px; font-size: 14px; cursor: default; }
    .rw > span, .hd button { color: var(--text-3); font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .rw .n { display: flex; align-items: center; gap: 11px; min-width: 0; color: var(--text); font-size: 14px; } .rw .n svg { flex: none; } .n b { font-weight: 400; overflow: hidden; text-overflow: ellipsis; }
    .rw:not(.hd):hover { background: var(--surface-2); } .rw[aria-selected=true], .ic[aria-selected=true] { background: var(--accent-soft) !important; }
    .hd { height: 34px; } .hd button { border: 0; background: none; padding: 0; font: inherit; font-size: 12.5px; font-weight: 600; color: var(--text-2); text-align: left; cursor: pointer; display: flex; align-items: center; gap: 4px; }
    .rw input, .ic input { height: 30px; font-size: 14px; width: 100%; padding: 0 8px; border-radius: 8px; }
    .dot { display: none; border: 0; background: none; color: var(--text-3); width: 40px; height: 40px; place-items: center; cursor: pointer; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); gap: 8px; padding: 12px; }
    .ic { position: relative; padding: 10px 6px; border-radius: 17px; text-align: center; font-size: 13px; line-height: 1.3; min-width: 0; cursor: default; } .ic:hover { background: var(--surface-2); }
    .ic .t { height: 100px; display: grid; place-items: center; margin-bottom: 8px; pointer-events: none; } .ic b { font-weight: 400; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; } small { color: var(--text-3); font-size: 12px; }
    .pic { display: block; max-width: 100%; max-height: 100px; border-radius: 6px; box-shadow: 0 3px 14px rgba(20, 40, 60, .16); background: #fff; }
    .count { margin: 9px 4px 0; font-size: 13px; color: var(--text-3); }
    .side { padding: 12px 12px 15px; position: sticky; top: 0; } .side .bg { display: grid; place-items: start center; height: 250px; overflow: hidden; border-radius: 14px; background: var(--surface-2); padding: 15px 30px 0; margin-bottom: 12px; border: 0; width: 100%; cursor: pointer; }
    .side .bg.none { place-items: center; padding: 0; } .side .bg img { width: 100%; border-radius: 6px 6px 0 0; box-shadow: 0 3px 14px rgba(20, 40, 60, .16); }
    .side h2 { font-size: 15.5px; margin: 0 4px 2px; overflow-wrap: anywhere; } .side p { margin: 0 4px 2px; font-size: 13px; color: var(--text-3); } .side dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; margin: 8px 4px; font-size: 13px; } .side dt { color: var(--text-3); } .side dd { margin: 0; overflow-wrap: anywhere; } .side .row { flex-wrap: wrap; margin: 12px 4px 0; }
    .menu { position: fixed; margin: 0; inset: auto; min-width: 212px; max-width: 280px; max-height: 70vh; overflow-y: auto; padding: 7px; border: 1px solid var(--border); border-radius: 16px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); color: var(--text); box-shadow: var(--shadow-3); }
    .menu button { display: flex; align-items: center; gap: 9px; width: 100%; border: 0; background: none; color: inherit; font: inherit; font-size: 14px; text-align: left; padding: 9px 11px; border-radius: 10px; cursor: pointer; } .menu button:hover, .menu button:focus-visible { background: var(--surface-2); outline: none; } .menu button:disabled { opacity: .45; cursor: default; }
    .menu hr { border: 0; border-top: 1px solid var(--border); margin: 5px 8px; } .menu .bad { color: var(--danger); }
    dialog { width: min(980px, 100vw); max-width: none; height: 100dvh; max-height: none; margin: 0 auto; padding: 0; border: 0; background: linear-gradient(var(--bg-subtle), var(--bg-subtle)), var(--bg); color: var(--text); } dialog::backdrop { background: rgba(10, 18, 26, .55); }
    .v { display: flex; flex-direction: column; height: 100%; } .v header { display: flex; align-items: center; gap: 8px; padding: calc(10px + env(safe-area-inset-top, 0px)) 14px 10px; border-bottom: 1px solid var(--border); } .v h2 { flex: 1; min-width: 0; font-size: 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .v main { flex: 1; overflow: auto; padding: 18px; display: flex; flex-direction: column; align-items: center; gap: 16px; } .v main img { flex: none; width: min(820px, 100%); min-height: 200px; background: #fff; border-radius: 6px; box-shadow: 0 3px 18px rgba(20, 40, 60, .18); }
    @media (max-width: 1180px) { .body { grid-template-columns: minmax(0, 1fr); } .side { display: none; } }
    @media (max-width: 860px) {
      .tools { gap: 6px; flex-wrap: wrap; } .fwd, .up, .txt { display: none; } .path { flex: 1 1 34%; } .tools::after { content: ''; order: 7; flex-basis: 100%; } .seg { order: 9; } .find { order: 8; flex: 1; width: auto; } .rw { grid-template-columns: minmax(0, 1fr) auto 34px; height: 50px; padding-right: 2px; } .rw .ty, .rw .sz { display: none; } .dot { display: grid; }
      .hd .dot { visibility: hidden; } .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); padding: 8px; gap: 4px; } .ic .dot { position: absolute; right: 0; top: 0; }
      .v header { flex-wrap: wrap; } .v h2 { flex-basis: 70%; } .v .close { order: -1; } .v h2 { order: -2; } .v main { padding: 10px; }
    }
  `];

  constructor() {
    super();
    this.docs = undefined; this.folders = []; this.trash = { items: [], folders: [] }; this.sel = []; this.icons = false; this.sort = 'name'; this.down = false;
    this.menu = null; this.editing = ''; this.q = ''; this.open = null; this.pages = undefined; this.over = ''; this.busy = '';
  }
  connectedCallback() {
    super.connectedCallback();
    this.icons = this.host.config.get('icons', false); this.sort = this.host.config.get<Sort>('sort', 'name'); this.down = this.host.config.get('down', false);
    this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load());
  }

  // ── data ────────────────────────────────────────────────────────────
  private async call<T = any>(method: HttpMethod, path: string, body?: unknown): Promise<ApiResult<T>> {
    const r = await this.host.api<T>(method, `${API}${path}`, body === undefined ? undefined : { body });
    if (!r.ok && method !== 'GET') this.host.toast(r.error || tr('Error'), 'warning');
    return r;
  }
  async load() {
    const r = await this.host.api('GET', API, { query: { limit: 5000, trash: true } });
    if (!r.ok) { this.docs ??= null; return; }
    this.docs = r.data.items; this.folders = r.data.folders; this.trash = r.data.trash;
  }
  private get view(): 'trash' | 'recent' | 'folder' { const v = this.ctx?.query?.view; return v === 'trash' || v === 'recent' ? v : 'folder'; }
  private get here(): string { return this.view === 'folder' ? this.ctx?.query?.folder ?? '' : ''; }

  private entries(): Entry[] {
    const doc = (d: Doc): Entry => ({ id: d.id, name: d.title, type: kindOf(d.format), date: d.updated_at, size: d.size, doc: d });
    const dir = (f: Folder): Entry => ({ id: f.id, name: f.name, type: tr('Folder'), date: f.updated_at ?? '', size: f.files, folder: f });
    if (this.view === 'trash') return [...this.trash.folders.map(dir), ...this.trash.items.map(doc)];
    const q = this.q.trim().toLowerCase(), docs = this.docs ?? [];
    if (this.view === 'recent') return docs.filter(d => !q || d.title.toLowerCase().includes(q)).slice(0, 50).map(doc);
    const inside = new Set([this.here]);                       // a search looks in the folders inside this one too
    if (q) for (let n = -1; n !== inside.size;) { n = inside.size; for (const f of this.folders) if (inside.has(f.parent)) inside.add(f.id); }
    const val = (e: Entry) => this.sort === 'type' ? e.type : this.sort === 'date' ? e.date : this.sort === 'size' ? e.size : e.name;
    const by = (a: Entry, b: Entry) => { const x = val(a), y = val(b); return (typeof x === 'number' ? x - (y as number) : x.localeCompare(y as string, undefined, { numeric: true, sensitivity: 'base' })) * (this.down ? -1 : 1); };
    return [...this.folders.filter(f => (q ? inside.has(f.parent) && f.name.toLowerCase().includes(q) : f.parent === this.here)).map(dir).sort(by),
      ...docs.filter(d => (q ? inside.has(d.folder) && d.title.toLowerCase().includes(q) : d.folder === this.here)).map(doc).sort(by)];
  }

  updated(ch: Map<string, unknown>) {
    const q = this.ctx?.query ?? {}, place = `${q.view ?? ''}:${q.folder ?? ''}`;
    if (place !== this.place) { this.place = place; this.sel = []; this.q = ''; this.editing = ''; }
    if (q.file && q.file !== this.asked && this.docs) {        // opened from the search or from a message
      this.asked = q.file;
      const d = this.docs.find(x => x.id === q.file);
      if (d) this.look(d);
    }
    if (['docs', 'folders', 'trash', 'ctx'].some(k => ch.has(k)) && this.docs) this.sideBar();
    if (ch.has('menu') && this.menu) this.placeMenu();
    if (ch.has('editing') && this.editing) { const i = this.renderRoot.querySelector<HTMLInputElement>('.edit'); i?.focus(); i?.select(); }
    if (ch.has('open')) { const d = this.renderRoot.querySelector('dialog'); if (this.open && !d?.open) d?.showModal(); else if (!this.open) d?.close(); }
  }
  private sideBar() {
    const tree = (parent: string, depth: number): SideItem[] => this.folders.filter(f => f.parent === parent)
      .flatMap(f => [{ label: f.name, icon: 'folder', count: f.files, page: 'documents', query: { folder: f.id }, depth, active: this.here === f.id }, ...tree(f.id, depth + 1)]);
    const item = (label: string, icon: string, view: string, count?: number): SideItem => ({ label, icon, count, page: 'documents', query: view ? { view } : {}, active: this.view === (view || 'folder') && !this.here });
    this.host.side?.([{ items: [item(tr('pl::All'), 'file', '', this.docs!.length), item(tr('Recent'), 'clock', 'recent'), item(tr('Trash'), 'trash', 'trash', this.trash.items.length + this.trash.folders.length)] },
      ...(this.folders.length ? [{ label: tr('Folders'), items: tree('', 0) }] : [])]);
  }

  // ── moving around ───────────────────────────────────────────────────
  private go(folder: string) { this.host.navigate('documents', folder ? { folder } : {}); }
  private enter(e: Entry) { if (this.view === 'trash') return; if (e.folder) this.go(e.id); else this.look(e.doc!); }
  private async look(d: Doc) {
    this.menu = null; this.open = d; this.pages = undefined;
    const r = d.readable ? await this.call('GET', `/${d.id}/pages`) : null;
    if (this.open === d) this.pages = r?.ok ? r.data.pages : 0;
  }
  private pic(d: Doc, width: number, page = 0) { return this.host.image(`${API}/${d.id}/picture?width=${width}&page=${page}&v=${d.blob_id}`); }
  private setSort(s: Sort) { this.down = this.sort === s ? !this.down : s === 'date' || s === 'size'; this.sort = s; void this.host.config.set('sort', s).then(() => this.host.config.set('down', this.down)); }
  private setIcons(v: boolean) { this.icons = v; void this.host.config.set('icons', v); }

  private pick(ev: MouseEvent, e: Entry) {
    if (this.held) { this.held = false; return; }
    const list = this.entries().map(x => x.id);
    if (ev.shiftKey && this.anchor) { const [a, b] = [list.indexOf(this.anchor), list.indexOf(e.id)].sort((x, y) => x - y); this.sel = list.slice(Math.max(0, a), b + 1); return; }
    if (ev.ctrlKey || ev.metaKey) this.sel = this.sel.includes(e.id) ? this.sel.filter(x => x !== e.id) : [...this.sel, e.id];
    else if (this.ctx?.phone || matchMedia('(pointer: coarse)').matches) { if (this.sel.length > 1) this.sel = this.sel.includes(e.id) ? this.sel.filter(x => x !== e.id) : [...this.sel, e.id]; else this.enter(e); return; }
    else this.sel = [e.id];
    this.anchor = e.id;
  }
  /** A finger kept on a row is the right button (Safari has no context menu event). */
  private touch(ev: PointerEvent, e: Entry) {
    if (ev.pointerType !== 'touch') return;
    this.held = false; clearTimeout(this.hold);
    this.hold = window.setTimeout(() => { this.held = true; this.openMenu(ev, e); }, 520);
  }
  private release = () => clearTimeout(this.hold);
  private openMenu(ev: { clientX: number; clientY: number; preventDefault(): void; stopPropagation(): void }, e?: Entry) {
    ev.preventDefault(); ev.stopPropagation();
    if (e && !this.sel.includes(e.id)) { this.sel = [e.id]; this.anchor = e.id; }
    if (!e && this.view !== 'folder') return;
    if (!e) this.sel = [];
    this.menu = { x: ev.clientX, y: ev.clientY, at: e ? 'entry' : 'empty' };
  }
  private placeMenu() {
    const m = this.renderRoot.querySelector<HTMLElement>('.menu');
    if (!m) return;
    if (!m.matches(':popover-open')) m.showPopover();
    const r = m.getBoundingClientRect();
    m.style.left = `${Math.max(8, Math.min(this.menu!.x, innerWidth - r.width - 8))}px`; m.style.top = `${Math.max(8, Math.min(this.menu!.y, innerHeight - r.height - 8))}px`;
    m.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus();
  }
  private keys(ev: KeyboardEvent) {
    if ((ev.target as HTMLElement).tagName === 'INPUT') return;
    const list = this.entries(), at = list.findIndex(e => e.id === this.sel[this.sel.length - 1]), one = this.sel.length === 1 ? list[at] : undefined;
    const step = (n: number) => { const e = list[Math.max(0, Math.min(list.length - 1, at < 0 ? 0 : at + n))]; if (e) { this.sel = [e.id]; this.anchor = e.id; this.updateComplete.then(() => this.renderRoot.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' })); } };
    const cols = this.icons ? getComputedStyle(this.renderRoot.querySelector('.grid') ?? this).gridTemplateColumns.split(' ').length : 1;
    const act: Record<string, () => void> = { ArrowDown: () => step(cols), ArrowUp: () => step(-cols), Enter: () => one && this.enter(one), Delete: () => this.sel.length && this.discard(), F2: () => one && this.view !== 'trash' && (this.editing = one.id),
      Backspace: () => this.here && this.go(this.folders.find(f => f.id === this.here)?.parent ?? ''), Escape: () => (this.sel = []), ...(this.icons ? { ArrowRight: () => step(1), ArrowLeft: () => step(-1) } : {}) };
    if ((ev.ctrlKey || ev.metaKey) && ev.key === 'a') { ev.preventDefault(); this.sel = list.map(e => e.id); } else if (act[ev.key]) { ev.preventDefault(); act[ev.key](); }
  }

  // ── doing ───────────────────────────────────────────────────────────
  private async download(d: Doc) {
    const r = await this.call('GET', `/${d.id}/b64`);
    if (!r.ok) { this.host.toast(tr('I can\'t download it now'), 'warning'); return; }
    const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(r.data.data_b64), c => c.charCodeAt(0))], { type: r.data.mime }));
    const a = document.createElement('a');
    a.href = url; a.download = r.data.name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  private async send(d: Doc) { if ((await this.call('POST', `/${d.id}/send`)).ok) this.host.toast(tr('Sent to Telegram'), 'success'); }
  private async copy(d: Doc) { if ((await this.call('POST', `/${d.id}/copy`)).ok) this.load(); }
  private change(d: Doc) { this.open = null; this.host.assistant({ label: d.title, hints: { document: d.id }, prompt: tr('Change «{0}»: ', d.title), suggestions: [tr('Make it shorter'), tr('Put it in Word'), tr('Add a table')] }); }
  private async named(name: string) {
    const id = this.editing, old = this.entries().find(e => e.id === id)?.name;
    if (!id) return;
    this.editing = '';
    if (!name.trim() || name.trim() === old) return;
    const r = id === 'new' ? await this.call('POST', '/folders', { name, parent: this.here }) : await this.call('PATCH', `/entries/${id}`, { name });
    if (r.ok) { await this.load(); if (id === 'new') this.sel = [r.data.id]; }
  }
  private async move(ids: string[], folder: string) {
    this.menu = null; this.over = '';
    if (!ids.length || ids.includes(folder)) return;
    if ((await this.call('POST', '/entries/move', { ids, folder })).ok) { this.sel = []; await this.load(); this.host.toast(tr('Moved to «{0}»', this.folders.find(f => f.id === folder)?.path ?? tr('Documents')), 'success'); }
  }
  /** To the trash with the way back; from the trash for good, after asking. */
  private async discard() {
    const ids = this.sel, names = this.entries().filter(e => ids.includes(e.id)).map(e => e.name);
    this.menu = null; this.open = null;
    if (this.view === 'trash') {
      if (!await this.host.confirm(tr('Delete for good?'), names.join(', '), { label: tr('Delete'), danger: true })) return;
      for (const id of ids) await this.call('DELETE', `/${id}`);
    } else {
      if (!(await this.call('POST', '/entries/trash', { ids })).ok) return;
      this.host.toast(ids.length === 1 ? tr('«{0}» is in the trash', names[0]) : tr('{0} things in the trash', ids.length), 'info', { label: tr('alt::Undo'), run: () => this.back(ids) });
    }
    this.sel = []; this.load();
  }
  private async back(ids: string[]) { this.menu = null; if ((await this.call('POST', '/entries/restore', { ids })).ok) { this.sel = []; this.load(); } }
  private async emptyTrash() { if (await this.host.confirm(tr('Empty the trash?'), tr('What is in it is deleted for good.'), { label: tr('Empty it'), danger: true })) { await this.call('DELETE', '/trash'); this.load(); } }

  private choose() { this.renderRoot.querySelector<HTMLInputElement>('input[type=file]')?.click(); }
  private async bring(files: File[], folder = this.here) {
    let done = 0;
    for (const [n, f] of files.entries()) {
      this.busy = files.length > 1 ? tr('Uploading {0} of {1}', n + 1, files.length) : tr('Uploading «{0}»', f.name);
      if (f.size > MAX_MB * 1048576) { this.host.toast(tr('«{0}» is too big, at most {1} MB', f.name, MAX_MB), 'warning'); continue; }
      const data_b64 = await new Promise<string>((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => no(r.error); r.readAsDataURL(f); }).catch(() => '');
      if ((await this.call('POST', '/upload', { name: f.name, data_b64, folder })).ok) done++;
    }
    this.busy = '';
    if (done) { this.host.toast(plural(done, 'file added', 'files added'), 'success'); this.load(); }
  }
  private drag(ev: DragEvent, e: Entry) { if (!this.sel.includes(e.id)) this.sel = [e.id]; ev.dataTransfer!.setData('application/x-hestia-files', this.sel.join(',')); ev.dataTransfer!.effectAllowed = 'move'; }
  /** What a place accepts: files of the computer, entries of the list. */
  private target(folder: string, key = folder || 'top') {
    const ok = (ev: DragEvent) => this.view === 'folder' && [...(ev.dataTransfer?.types ?? [])].some(t => t === 'Files' || t === 'application/x-hestia-files');
    return { over: (ev: DragEvent) => { if (ok(ev)) { ev.preventDefault(); ev.stopPropagation(); this.over = key; } }, leave: () => (this.over = ''),
      drop: (ev: DragEvent) => { if (!ok(ev)) return; ev.preventDefault(); ev.stopPropagation(); this.over = ''; const ids = ev.dataTransfer!.getData('application/x-hestia-files'); if (ids) { if (key !== 'list') this.move(ids.split(','), folder); } else this.bring([...ev.dataTransfer!.files], folder); } };
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private name(e: Entry) {
    return this.editing === e.id ? html`<input class="in edit" .value=${e.name} aria-label=${tr('Name')} @click=${(x: Event) => x.stopPropagation()} @blur=${(x: any) => this.named(x.target.value)}
      @keydown=${(x: any) => { if (x.key === 'Enter') x.target.blur(); if (x.key === 'Escape') { this.editing = ''; } }}>` : html`<b title=${e.name}>${e.name}</b>`;
  }
  private entry(e: Entry) {
    const t = this.target(e.id), dot = html`<button class="dot" aria-label=${tr('Other')} @click=${(x: MouseEvent) => this.openMenu(x, e)}><hxk-icon name="more" size="17"></hxk-icon></button>`;
    const size = e.folder ? plural(e.folder.files + e.folder.folders, 'thing', 'things') : bytes(e.size);
    return html`<div class="${this.icons ? 'ic' : 'rw'} ${this.over === e.id ? 'over' : ''}" role="option" aria-selected=${this.sel.includes(e.id)} draggable=${this.view === 'folder' && !this.editing}
      @click=${(x: MouseEvent) => this.pick(x, e)} @dblclick=${() => this.enter(e)} @contextmenu=${(x: MouseEvent) => this.openMenu(x, e)} @pointerdown=${(x: PointerEvent) => this.touch(x, e)} @pointerup=${this.release} @pointermove=${this.release} @pointercancel=${this.release}
      @dragstart=${(x: DragEvent) => this.drag(x, e)} @dragover=${e.folder ? t.over : nothing} @dragleave=${e.folder ? t.leave : nothing} @drop=${e.folder ? t.drop : nothing}>
      ${this.icons ? html`<div class="t">${e.folder ? folderIcon(84) : e.doc!.readable ? html`<img class="pic" loading="lazy" alt="" src=${this.pic(e.doc!, 240)} @error=${(x: any) => (x.target.style.display = 'none')}>` : fileIcon(e.doc!.format, 64)}</div>${this.name(e)}<small>${e.folder ? size : e.type}</small>${dot}`
        : html`<div class="n">${e.folder ? folderIcon() : fileIcon(e.doc!.format)}${this.name(e)}</div><span class="ty">${e.type}</span><span>${when(e.date)}</span><span class="sz">${e.folder && !(e.folder.files + e.folder.folders) ? tr('empty') : size}</span>${dot}`}</div>`;
  }
  private menuView() {
    const ids = this.sel, list = this.entries().filter(e => ids.includes(e.id)), one = list.length === 1 ? list[0] : undefined, d = one?.doc;
    const b = (icon: string, text: string, run: () => void, cls = '') => html`<button role="menuitem" class=${cls} @click=${() => { this.menu = null; run(); }}><hxk-icon name=${icon} size="16"></hxk-icon>${text}</button>`;
    if (this.menu!.at === 'empty') return html`${b('folder', tr('New folder'), () => (this.editing = 'new'))}${b('upload', tr('f::Upload'), () => this.choose())}<hr>${b('grid', tr('Icons'), () => this.setIcons(true))}${b('list', tr('List'), () => this.setIcons(false))}`;
    if (this.menu!.at === 'move') return html`<button role="menuitem" ?disabled=${!this.here} @click=${() => this.move(ids, '')}><hxk-icon name="file" size="16"></hxk-icon>${tr('Documents')}</button>
      ${this.folders.map(f => html`<button role="menuitem" style="padding-left:${11 + 14 * (f.path.split(' / ').length - 1)}px" ?disabled=${f.id === this.here || ids.includes(f.id)} @click=${() => this.move(ids, f.id)}>${folderIcon(17)}${f.name}</button>`)}`;
    if (this.view === 'trash') return html`${b('undo', tr('Put it back'), () => this.back(ids))}<hr>${b('trash', tr('Delete for good'), () => this.discard(), 'bad')}`;
    return html`${one ? b('eye', tr('Open'), () => this.enter(one)) : nothing}${d ? html`${b('download', tr('Download'), () => this.download(d))}${b('send', tr('Send it to me on Telegram'), () => this.send(d))}` : nothing}${one ? html`<hr>` : nothing}
      ${one ? b('edit', tr('Rename'), () => (this.editing = one.id)) : nothing}
      <button role="menuitem" @click=${(x: Event) => { x.stopPropagation(); this.menu = { ...this.menu!, at: 'move' }; }}><hxk-icon name="folder" size="16"></hxk-icon>${tr('Move to…')}</button>
      ${d ? b('copy', tr('Copy'), () => this.copy(d)) : nothing}<hr>${d ? b('sparkle', tr('Ask to change it'), () => this.change(d)) : nothing}${b('trash', tr('Delete'), () => this.discard(), 'bad')}`;
  }
  private preview(d: Doc) {
    return html`<aside class="card side"><button class="bg ${d.readable ? '' : 'none'}" aria-label=${tr('Open')} @click=${() => this.look(d)}>${d.readable ? html`<img alt="" src=${this.pic(d, 480)}>` : fileIcon(d.format, 84)}</button>
      <h2>${d.title}</h2><p>${kindOf(d.format)}, ${bytes(d.size)}, ${when(d.updated_at)}</p><p>${d.by === 'owner' ? tr('You put it here.') : tr('I wrote it.')}</p>
      ${d.facts ? html`<dl>${d.facts.from ? html`<dt>${tr('From')}</dt><dd>${d.facts.from}</dd>` : nothing}${d.facts.amount ? html`<dt>${tr('Amount')}</dt><dd>${amount(d.facts.amount, d.facts.currency)}</dd>` : nothing}${d.facts.due ? html`<dt>${tr('Due')}</dt><dd>${day(d.facts.due)}</dd>` : nothing}</dl>${d.facts.summary ? html`<p>${d.facts.summary}</p>` : nothing}` : nothing}
      <div class="row"><hxk-button size="sm" variant="primary" @click=${() => this.look(d)}>${tr('Open')}</hxk-button><hxk-button size="sm" @click=${() => this.download(d)}>${tr('Download')}</hxk-button><hxk-button size="sm" @click=${() => this.change(d)}>${tr('Change it')}</hxk-button></div></aside>`;
  }
  private viewer(d: Doc) {
    return html`<div class="v"><header><h2>${d.title}</h2><hxk-button size="sm" icon="download" @click=${() => this.download(d)}>${tr('Download')}</hxk-button><hxk-button size="sm" icon="send" @click=${() => this.send(d)}>Telegram</hxk-button><hxk-button size="sm" icon="sparkle" @click=${() => this.change(d)}>${tr('Change it')}</hxk-button>
        <hxk-button class="close" size="sm" variant="ghost" icon="x" label=${tr('Close')} @click=${() => (this.open = null)}></hxk-button></header>
      <main>${this.pages === undefined ? html`<hxk-state kind="loading"></hxk-state>` : this.pages ? Array.from({ length: this.pages }, (_, n) => html`<img loading="lazy" alt=${tr('Page {0}', n + 1)} src=${this.pic(d, 1200, n)}>`)
        : html`<hxk-empty icon="file" heading=${tr('I can\'t show this file here')}>${tr('Download it to open it with your programs.')}</hxk-empty>`}</main></div>`;
  }

  render() {
    if (this.docs === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (this.docs === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const here = this.folders.find(f => f.id === this.here), list = this.entries(), chosen = this.sel.length === 1 ? list.find(e => e.id === this.sel[0])?.doc : undefined, folder = this.view === 'folder';
    const trail: Folder[] = []; for (let f = here; f; f = this.folders.find(x => x.id === f!.parent)) trail.unshift(f);
    const head = (s: Sort, text: string, cls = '') => html`<button class=${cls} @click=${() => this.setSort(s)} aria-label=${tr('Sort by {0}', text)}>${text}${this.sort === s && folder ? html`<hxk-icon name=${this.down ? 'chevron-down' : 'chevron-up'} size="13"></hxk-icon>` : nothing}</button>`;
    const top = this.target(''), all = this.target(this.here, 'list'), nf = list.filter(e => e.folder).length, nd = list.length - nf;
    const label = this.view === 'recent' ? tr('Recent') : this.view === 'trash' ? tr('Trash') : here?.name ?? tr('Documents');
    return html`<div class="page">
      <div class="tools">
        <button class="nav" aria-label=${tr('Back')} title=${tr('Back')} @click=${() => history.back()}><hxk-icon name="chevron-left" size="18"></hxk-icon></button>
        <button class="nav fwd" aria-label=${tr('Forward')} title=${tr('Forward')} @click=${() => history.forward()}><hxk-icon name="chevron-right" size="18"></hxk-icon></button>
        <button class="nav up" aria-label=${tr('Up one folder')} title=${tr('Up one folder')} ?disabled=${!here} @click=${() => this.go(here?.parent ?? '')}><hxk-icon name="chevron-up" size="18"></hxk-icon></button>
        <nav class="path" aria-label=${tr('Where you are')}>${folder ? html`<button class=${this.over === 'top' ? 'over' : ''} @click=${() => this.go('')} @dragover=${top.over} @dragleave=${top.leave} @drop=${top.drop}>${tr('Documents')}</button>${trail.map(f => { const t = this.target(f.id, 'p' + f.id); return html`<i>›</i><button class=${this.over === 'p' + f.id ? 'over' : ''} @click=${() => this.go(f.id)} @dragover=${t.over} @dragleave=${t.leave} @drop=${t.drop}>${f.name}</button>`; })}` : html`<button>${label}</button>`}</nav>
        ${this.view === 'trash' ? nothing : html`<input class="in find" type="search" placeholder=${tr('Search in {0}', label)} aria-label=${tr('Search in {0}', label)} .value=${this.q} @input=${(e: any) => { this.q = e.target.value; this.sel = []; }}>`}
        <div class="seg"><button aria-pressed=${!this.icons} @click=${() => this.setIcons(false)}>${tr('List')}</button><button aria-pressed=${this.icons} @click=${() => this.setIcons(true)}>${tr('Icons')}</button></div>
        ${folder ? html`<hxk-button icon="folder" title=${tr('New folder')} label=${tr('New folder')} @click=${() => (this.editing = 'new')}><span class="txt">${tr('New folder')}</span></hxk-button><hxk-button variant="primary" icon="upload" title=${tr('f::Upload')} label=${tr('f::Upload')} @click=${() => this.choose()}><span class="txt">${tr('f::Upload')}</span></hxk-button>`
          : this.view === 'trash' && list.length ? html`<hxk-button variant="danger" @click=${() => this.emptyTrash()}>${tr('Empty it')}</hxk-button>` : nothing}
        <input type="file" multiple hidden @change=${(e: any) => { const f = [...e.target.files]; e.target.value = ''; if (f.length) this.bring(f); }}>
      </div>
      <div class="body ${chosen && !this.icons ? '' : 'wide'}"><div>
        <div class="card list ${this.over === 'list' ? 'over' : ''}" tabindex="0" role="listbox" aria-multiselectable="true" aria-label=${label} @keydown=${this.keys} @click=${(e: Event) => { if (e.target === e.currentTarget || (e.target as Element).classList.contains('grid')) this.sel = []; }}
          @contextmenu=${(e: MouseEvent) => this.openMenu(e)} @dragover=${all.over} @dragleave=${all.leave} @drop=${all.drop}>
          ${this.icons || !list.length && this.editing !== 'new' ? nothing : html`<div class="rw hd">${head('name', tr('Name'), 'n')}${head('type', tr('Type'), 'ty')}${head('date', tr('Modified'))}${head('size', tr('f::Size'), 'sz')}<i class="dot"></i></div>`}
          <div class=${this.icons ? 'grid' : ''}>
            ${this.editing === 'new' ? html`<div class=${this.icons ? 'ic' : 'rw'}>${this.icons ? html`<div class="t">${folderIcon(84)}</div>${this.name({ id: 'new', name: tr('New folder') } as Entry)}` : html`<div class="n">${folderIcon()}${this.name({ id: 'new', name: tr('New folder') } as Entry)}</div>`}</div>` : nothing}
            ${list.map(e => this.entry(e))}</div>
          ${list.length || this.editing === 'new' ? nothing : this.q ? html`<hxk-state kind="empty" text=${tr('Nothing with this name.')}></hxk-state>`
            : this.view === 'trash' ? html`<hxk-empty icon="trash" heading=${tr('The trash is empty')}></hxk-empty>`
            : here ? html`<hxk-empty icon="folder" heading=${tr('This folder is empty')}>${tr('Drag your files here, or ask me for a document.')}</hxk-empty>`
            : html`<hxk-empty icon="file" heading=${tr('No document yet')} example=${tr("Make me a PDF with this week's shopping list")}>${tr('Drag your files here, or ask me for a document.')}</hxk-empty>`}
        </div>
        <p class="count" aria-live="polite">${this.busy || (this.sel.length ? tr('{0} of {1} chosen.', this.sel.length, list.length) + (this.sel.length === 1 && !this.ctx?.phone ? ' ' + tr('With Ctrl you choose more than one.') : '')
          : list.length ? [nf ? plural(nf, 'folder', 'folders') : '', nd ? plural(nd, 'file', 'files') : ''].filter(Boolean).join(', ') + (folder && !this.ctx?.phone ? '. ' + tr('Drag a file here to add it.') : '') : '')}</p></div>
        ${chosen && !this.icons ? this.preview(chosen) : nothing}</div>
      ${this.menu ? html`<div class="menu" popover="auto" role="menu" @toggle=${(e: any) => { if (e.newState === 'closed') this.menu = null; }} @contextmenu=${(e: Event) => e.preventDefault()}>${this.menuView()}</div>` : nothing}
      <dialog @close=${() => (this.open = null)} @click=${(e: Event) => { if (e.target === e.currentTarget) this.open = null; }}>${this.open ? this.viewer(this.open) : nothing}</dialog>
      <hxk-say about=${chosen?.title || (folder ? here?.name : '') || ''} placeholder=${folder && here ? tr('Put the three quotes together in one sheet…') : tr('Write me a letter to cancel the gym…')} .hints=${{ ...(here ? { folder: here.path } : {}), ...(chosen ? { document: chosen.id, title: chosen.title } : {}) }}></hxk-say>
    </div>`;
  }
}

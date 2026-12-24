/**
 * <oracle-documents> — "Documents": the files the assistant keeps for the chat (RAG). List with domain filter, semantic
 * search (same as the chat), add a file (archived like a chat attachment), keep for good, delete.
 * Reads/acts on /api/ui/documents… (Oracle → Archive through Hub). Ported from the built-in WebUI page (§A4).
 */
import { HestiaElement, html, css, nothing, locale, tr } from '@hestia/webui-sdk';
import { API } from './util';

const ACCEPT = 'image/*,audio/*,video/*,text/*,application/pdf,application/json,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.odp,.md,.csv,.yaml,.yml';

function day(iso?: string | null): string {
  if (!iso) return '';
  return new Date(iso).toLocaleString(locale(), { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function size(n?: number | null): string {
  const v = Number(n || 0);
  if (!v) return '';
  if (v < 1024) return `${v} B`;
  if (v < 1024 * 1024) return `${Math.round(v / 1024)} KB`;
  return `${(v / 1024 / 1024).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB`;
}

export class OracleDocuments extends HestiaElement {
  static properties = { ...HestiaElement.properties, docs: { state: true }, error: { state: true }, domain: { state: true },
                        q: { state: true }, hits: { state: true }, searching: { state: true }, adding: { state: true },
                        pending: { state: true } };
  declare docs: any[] | null; declare error: string; declare domain: string; declare q: string; declare hits: any[] | null;
  declare searching: boolean; declare adding: boolean; declare pending: string[];
  private timer: number | undefined;
  private asked = '';

  static styles = [...HestiaElement.styles, css`
    .head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .sub { color: var(--text-3); font-size: 13px; }
    .bar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .bar input[type=search] { flex: 1; min-width: 180px; }
    .chips { display: flex; gap: 6px; flex-wrap: wrap; }
    .chip { font: inherit; font-size: 12.5px; padding: 3px 10px; border-radius: var(--radius-full); cursor: pointer;
      background: var(--surface-2); color: var(--text-2); border: 1px solid transparent; }
    .chip.on { background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }
    .docs { --min: 280px; }
    .doc { display: flex; gap: 12px; align-items: flex-start; }
    .doc > hxk-icon { color: var(--accent); margin-top: 2px; }
    .name { font-weight: 500; }
    .meta { font-size: 12px; color: var(--text-3); margin: 2px 0 6px; }
    .sum { font-size: 13px; color: var(--text-2); display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
    .tags { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 6px; }
    .acts { display: flex; flex-direction: column; gap: 2px; }
    .hit { padding: 10px 0; border-top: 1px solid var(--border); }
    .hit:first-child { border-top: 0; padding-top: 0; }
    .passage { font-size: 13px; color: var(--text-2); white-space: pre-wrap; margin: 4px 0 0; }
  `];

  constructor() {
    super(); this.docs = null; this.error = ''; this.domain = ''; this.q = ''; this.hits = null;
    this.searching = false; this.adding = false; this.pending = [];
  }

  connectedCallback() { super.connectedCallback(); this.load(); this.onHost('refresh', () => this.load()); }
  disconnectedCallback() { super.disconnectedCallback(); window.clearTimeout(this.timer); }

  private async load() {
    const r = await this.host.api('GET', `${API}/documents`, { query: { limit: 200 } });
    if (!r.ok) { this.error = r.status === 0 || r.status >= 500 ? tr('Not available right now') : r.error || tr('Not available right now'); return; }
    this.error = '';
    this.docs = r.data.documents || [];
    const ids = new Set(this.docs!.map(d => d.document_id));
    const lost = (r.data.failed || []).filter((f: any) => this.pending.includes(f.document_id));
    for (const f of lost) this.host.toast(tr("I couldn't read {0}: it was not added", f.name), 'danger');
    this.pending = this.pending.filter(id => !ids.has(id) && !lost.some((f: any) => f.document_id === id));
    window.clearTimeout(this.timer);
    if (this.pending.length) this.timer = window.setTimeout(() => this.load(), 5000);   // archiving runs in background
  }

  private async search() {
    const q = this.q.trim();
    if (!q) { this.hits = null; return; }
    this.searching = true;
    const r = await this.host.api('GET', `${API}/documents/search`, { query: { query: q, limit: 10 } });
    this.searching = false;
    if (!r.ok) { this.host.toast(r.status === 0 ? tr('Not available right now') : r.error || tr('Search failed'), 'danger'); return; }
    this.asked = q;
    this.hits = r.data.chunks || [];
  }

  private async add() {
    const files = await this.host.upload({ accept: ACCEPT, multiple: true, maxSide: 2400 });
    if (!files.length) return;
    this.adding = true;
    let ok = 0;
    for (const f of files) {
      const r = await this.host.api('POST', `${API}/documents`, { body: { name: f.name, mime: f.mime, data_b64: f.data_b64 } });
      if (r.ok) { ok++; this.pending = [...this.pending, r.data.document_id]; }
      else this.host.toast(`${f.name}: ${r.error || tr('not added')}`, 'danger');
    }
    this.adding = false;
    if (ok) this.host.toast(ok === 1 ? tr('Reading the file: it will appear shortly') : tr("Reading {0} files: they will appear shortly", ok), 'success');
    this.load();
  }

  private async keep(d: any) {
    const r = await this.host.api('PATCH', `${API}/documents/${encodeURIComponent(d.document_id)}/permanent`,
      { body: { is_permanent: !d.is_permanent } });
    if (!r.ok) { this.host.toast(r.error || tr('alt::Failed'), 'danger'); return; }
    this.docs = (this.docs || []).map(x => x.document_id === d.document_id ? { ...x, is_permanent: !d.is_permanent } : x);
    this.host.toast(d.is_permanent ? tr('Now it\'s temporary: it can be cleaned up if you don\'t use it') : tr('Kept forever'), 'success');
  }

  private async drop(d: any) {
    if (!(await this.host.confirm(tr('Delete the document?'), d.title || d.filename || d.document_id, { label: tr('Delete'), danger: true }))) return;
    const r = await this.host.api('DELETE', `${API}/documents/${encodeURIComponent(d.document_id)}`);
    if (!r.ok) { this.host.toast(r.error || tr('Delete failed'), 'danger'); return; }
    this.docs = (this.docs || []).filter(x => x.document_id !== d.document_id);
    this.hits = this.hits ? this.hits.filter(h => h.document_id !== d.document_id) : null;
    this.host.toast(tr('Document deleted'), 'success');
  }

  private ask(d: any) {
    this.host.assistant({ label: tr("Document · {0}", d.title || d.filename || 'file'), hints: { document: d.document_id },
      suggestions: [tr('Summarise it'), tr('What does it say about…?'), tr('Which deadlines does it contain?')] });
  }

  private renderHits() {
    if (this.hits === null) return nothing;
    return html`<hxk-card heading=${tr("Results for «{0}»", this.asked)} subtitle=${tr("Passages closest to the question, as the chat sees them")}>
      ${this.hits.length ? this.hits.map(h => html`<div class="hit">
          <div class="row"><b class="grow truncate">${h.title || tr('Document')}</b>
            <span class="small muted">${tr("distance")} ${Number(h.distance ?? 0).toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span></div>
          <p class="passage">${h.chunk_text}</p></div>`)
        : html`<hxk-state kind="empty" text=${tr("No passage close enough")}></hxk-state>`}
      <hxk-button slot="actions" size="sm" variant="ghost" icon="x" @click=${() => { this.hits = null; this.q = ''; }}>${tr("Close")}</hxk-button>
    </hxk-card>`;
  }

  private renderDoc(d: any) {
    const meta = [day(d.created_at), d.mime_type, size(d.file_size_bytes), d.chunk_count ? tr('{0} passages', d.chunk_count) : '']
      .filter(Boolean).join(' · ');
    return html`<div class="card doc">
      <hxk-icon name="file" size="22"></hxk-icon>
      <div class="grow">
        <div class="name truncate" title=${d.filename || ''}>${d.title || d.filename || d.document_id}</div>
        <div class="meta">${meta}${d.access_count ? tr(' · used {0}×', d.access_count) : ''}</div>
        ${d.summary ? html`<div class="sum">${d.summary}</div>` : nothing}
        <div class="tags">${d.is_permanent ? html`<hxk-badge tone="accent">${tr("forever")}</hxk-badge>` : nothing}
          <hxk-badge>${d.domain}</hxk-badge>${(d.tags || []).slice(0, 4).map((t: string) => html`<hxk-badge tone="info">${t}</hxk-badge>`)}</div>
      </div>
      <div class="acts">
        <hxk-button size="sm" variant="ghost" icon="sparkle" title=${tr("Ask {assistant}")} @click=${() => this.ask(d)}></hxk-button>
        <hxk-button size="sm" variant="ghost" icon="pin" title=${d.is_permanent ? tr('Make temporary') : tr('Keep forever')}
          @click=${() => this.keep(d)}></hxk-button>
        <hxk-button size="sm" variant="ghost" icon="trash" title=${tr("Delete")} @click=${() => this.drop(d)}></hxk-button>
      </div>
    </div>`;
  }

  render() {
    if (this.error) return html`<div class="page"><hxk-state kind="offline" text=${this.error} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.docs) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const domains = [...new Set(this.docs.map(d => d.domain))].sort();
    const shown = this.domain ? this.docs.filter(d => d.domain === this.domain) : this.docs;
    return html`<div class="page">
      <hxk-page-head heading=${tr("Shared files")} sub=${tr("Files you shared with {assistant}: the chat uses them when you talk about them")} ask=${tr("Shared files")}>
        <hxk-button variant="ghost" icon="refresh" title=${tr("Refresh")} @click=${() => this.load()}></hxk-button>
        <hxk-button variant="primary" icon="plus" ?loading=${this.adding} @click=${() => this.add()}>${tr("Add file")}</hxk-button></hxk-page-head>
      <div class="bar">
        <input type="search" placeholder=${tr("Search in the documents (e.g. «contract expiry»)")} .value=${this.q}
          @input=${(e: any) => (this.q = e.target.value)} @keydown=${(e: KeyboardEvent) => e.key === 'Enter' && this.search()}>
        <hxk-button icon="search" ?loading=${this.searching} @click=${() => this.search()}>${tr("Search")}</hxk-button>
      </div>
      ${this.renderHits()}
      ${this.pending.length ? html`<div class="small muted">${tr("Reading")} ${this.pending.length} ${tr("file…")}</div>` : nothing}
      ${domains.length > 1 ? html`<div class="chips">
        <button class="chip ${this.domain ? '' : 'on'}" @click=${() => (this.domain = '')}>${tr("All (")}${this.docs.length})</button>
        ${domains.map(dm => html`<button class="chip ${this.domain === dm ? 'on' : ''}" @click=${() => (this.domain = dm)}>${dm}</button>`)}
      </div>` : nothing}
      ${shown.length ? html`<div class="grid docs">${shown.map(d => this.renderDoc(d))}</div>`
        : html`<hxk-empty icon="file" heading=${tr("No file yet")} example=${tr("Read this PDF and tell me the deadlines")}>${tr("Add one here or attach a file in chat.")}</hxk-empty>`}
    </div>`;
  }
}

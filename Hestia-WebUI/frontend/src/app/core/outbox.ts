/**
 * What the owner marked without network (docs/work/2026-12-24-app-on-phone-and-tablet §3.3): kept on the device, sent in
 * the order of the taps when Hestia answers, each with its own name (the server does it once) and its own time.
 */
export interface Waiting { op: string; module: string; method: string; url: string; body?: unknown; at: string }
/** A mark still to send, as the page of its module reads it: its own address, without the site's. */
export interface Marked { method: string; path: string; query: Record<string, string>; body: any; at: string }
export type Sent = 'done' | 'refused' | 'later';

/** `rule` = «POST /api/x/*\/done»; `*` = one piece of the address. */
export function mayWait(rules: string[] | undefined, method: string, path: string): boolean {
  const parts = path.split('?')[0].replace(/^\/|\/$/g, '').split('/');
  return (rules ?? []).some(rule => {
    const [verb, address] = rule.split(' ');
    const want = (address ?? '').replace(/^\/|\/$/g, '').split('/');
    return verb === method && want.length === parts.length && want.every((w, i) => w === '*' ? parts[i] !== '' : w === parts[i]);
  });
}

export class Outbox {
  private rows: Waiting[] = [];
  private sending: Promise<number> | null = null;
  readonly ready: Promise<void>;

  constructor(private keep: { load(): Promise<Waiting[] | undefined>; save(rows: Waiting[]): Promise<void> }, private changed: (n: number) => void) {
    this.ready = keep.load().then(r => { this.rows = [...(Array.isArray(r) ? r : []), ...this.rows]; changed(this.rows.length); }, () => undefined);
  }

  get count(): number { return this.rows.length; }

  /** What one module still has to receive, in the order of the taps: its page draws it as already done. */
  of(module: string): Marked[] {
    return this.rows.filter(r => r.module === module).map(r => {
      const [path, query] = r.url.slice(r.url.indexOf('/call/') + 5).split('?');
      return { method: r.method, path, query: Object.fromEntries(new URLSearchParams(query)), body: r.body, at: r.at };
    });
  }

  /** False when the device could not write it: it must not be told as saved. */
  async add(row: Waiting): Promise<boolean> {
    await this.ready;
    // The same thing tapped again because the page still shows it as before: once is enough. Only the last mark on that
    // address counts: ticked, taken back and ticked again are three marks.
    const about = (r: Waiting) => r.url.split('?')[0];
    const last = this.rows.filter(r => about(r) === about(row)).at(-1);
    if (last && last.method === row.method && last.url === row.url && JSON.stringify(last.body) === JSON.stringify(row.body)
        && Date.parse(row.at) - Date.parse(last.at) < 120_000) return true;
    this.rows.push(row);
    try { await this.keep.save(this.rows); } catch { this.rows = this.rows.filter(r => r !== row); return false; }
    this.changed(this.rows.length);
    return true;
  }

  /** Sends everything; how many were done. Stops at the first that finds nobody: the order is part of the meaning. */
  flush(send: (row: Waiting) => Promise<Sent>): Promise<number> {
    return this.sending ??= (async () => {
      await this.ready;
      let n = 0;
      while (this.rows.length) {
        const row = this.rows[0], out = await send(row);
        if (out === 'later') break;
        if (out === 'done') n++;
        this.rows = this.rows.filter(r => r !== row);
        await this.keep.save(this.rows).catch(() => undefined);
        this.changed(this.rows.length);
      }
      return n;
    })().finally(() => { this.sending = null; });
  }
}

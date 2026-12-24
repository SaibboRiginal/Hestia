/**
 * What the owner marked without network (docs/work/2026-12-24-app-on-phone-and-tablet §3.3): kept on the device, sent in
 * the order of the taps when Hestia answers, each with its own name (the server does it once) and its own time.
 */
export interface Waiting { op: string; module: string; method: string; url: string; body?: unknown; at: string }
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

  /** False when the device could not write it: it must not be told as saved. */
  async add(row: Waiting): Promise<boolean> {
    await this.ready;
    // The same thing tapped again because the page still shows it as before: once is enough.
    const same = (r: Waiting) => r.method === row.method && r.url === row.url && JSON.stringify(r.body) === JSON.stringify(row.body);
    if (this.rows.some(r => same(r) && Date.parse(row.at) - Date.parse(r.at) < 120_000)) return true;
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

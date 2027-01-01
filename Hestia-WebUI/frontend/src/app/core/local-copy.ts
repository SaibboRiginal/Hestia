/**
 * What this device keeps to open the pages at once and without network (dossier
 * docs/work/2026-12-24-app-on-phone-and-tablet §3.3): the last answer of every module that allows it.
 *
 * The rules are applied BEFORE writing, so what must not stay here is never on the disk: a module that does not declare
 * `offline` keeps nothing (expenses, bank data), the fields it hides (prices, amounts) are written empty, and a row that
 * comes from a module without `offline` is left out of the answers of the others (an expense in «Today»). A sum of money
 * written in a text, or next to a currency, goes too, unless the module says its prices are nobody's expenses (houses).
 */
export interface OfflineRule { hide: string[]; paths: string[]; prices?: boolean }
/** What a module asks to have always here (`ready` of its declaration), as real addresses. `{day}` = the day, `{day-30}` =
 *  30 days before it, `{month_first}` and `{month_last}` = the whole weeks around its month, as a calendar draws them.
 *  Written for today and for tomorrow, so the morning after opens without network too. */
export function readyNow(ready: string[] | undefined, now = new Date()): string[] {
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const on = (a: string, n: number) => {
    const y = now.getFullYear(), d = now.getDate() + n, base = new Date(y, now.getMonth(), d, 12), m = base.getMonth();
    const first = new Date(base.getFullYear(), m, 1, 12), last = new Date(base.getFullYear(), m + 1, 0, 12);
    first.setDate(first.getDate() - (first.getDay() + 6) % 7); last.setDate(last.getDate() + (7 - last.getDay()) % 7);
    return a.replaceAll('{month_first}', iso(first)).replaceAll('{month_last}', iso(last))
      .replace(/\{day([+-]\d{1,3})?\}/g, (_, by) => iso(new Date(base.getFullYear(), m, base.getDate() + Number(by ?? 0), 12)));
  };
  return [...new Set((ready ?? []).flatMap(a => [on(a, 0), on(a, 1)]))];
}
/** The rows of an answer, under `path` («items», «days.items» = the items of every day, '' = the answer itself). */
export function rowsOf(data: unknown, path: string): Record<string, unknown>[] {
  let at: unknown[] = [data];
  for (const k of path.split('.').filter(Boolean)) at = at.flatMap(x => { const v = x && typeof x === 'object' ? (x as Record<string, unknown>)[k] : null; return Array.isArray(v) ? v : v ? [v] : []; });
  return at.flat().filter((x): x is Record<string, unknown> => !!x && typeof x === 'object');
}
/** «/api/x/pieces/{id}» for one row; a list of values gives one address each, a missing one none. */
export function filled(address: string, row: Record<string, unknown>): string[] {
  const m = /\{(\w+)\}/.exec(address);
  if (!m) return [address];
  const v = row[m[1]];
  return (Array.isArray(v) ? v : [v]).filter(x => x !== null && x !== undefined && x !== '' && typeof x !== 'object')
    .flatMap(x => filled(address.replaceAll(m[0], encodeURIComponent(String(x))), row));
}
export interface Kept { data: unknown; at: number }
interface Meta { url: string; module: string; at: number; used: number; size: number }

export function mayKeep(rule: OfflineRule | undefined, path: string): boolean {
  if (!rule) return false;
  const p = path.split('?')[0];
  return !rule.paths?.length || rule.paths.some(x => p === x || p.startsWith(x.endsWith('/') ? x : x + '/'));
}

/** The answer as it may be written on the device. `secret(module)` = that module keeps nothing here. */
export function cleaned(value: unknown, rule: OfflineRule, secret: (module: string) => boolean): unknown {
  if (Array.isArray(value)) return value.filter(x => !fromSecret(x, secret)).map(x => cleaned(x, rule, secret));
  if (typeof value === 'string') return rule.prices ? value : value.replace(MONEY, '…');
  if (!value || typeof value !== 'object') return value;
  const out: Record<string, unknown> = {};
  const row = value as Record<string, unknown>;
  const sum = !rule.prices && (isCurrency(row['unit']) || isCurrency(row['currency']));
  for (const [k, v] of Object.entries(row)) out[k] = rule.hide.includes(k) || (sum && typeof v === 'number' && SUMS.test(k)) ? empty(v) : fromSecret(v, secret) ? null : cleaned(v, rule, secret);
  return out;
}

const CURRENCY = '(?:€|\\$|£|EUR|USD|GBP|CHF|[Ee]uro)';
const FIGURE = '\\d(?:[\\d.,\\u00a0 ]*\\d)?';
const MONEY = new RegExp(`${CURRENCY}\\s?${FIGURE}|${FIGURE}\\s?${CURRENCY}(?![a-z])`, 'g');
const SUMS = /^(value|total|amount|sum|spent|saved|price|cost)/;
const isCurrency = (v: unknown) => typeof v === 'string' && new RegExp(`^${CURRENCY}$`).test(v);

/** Of the same shape, so the page draws it as «nothing» instead of failing. */
const empty = (v: unknown) => (Array.isArray(v) ? [] : v && typeof v === 'object' ? {} : null);

const OWNER_KEYS = ['module', 'service', 'source', '_source'];
function fromSecret(row: unknown, secret: (module: string) => boolean): boolean {
  if (!row || typeof row !== 'object' || Array.isArray(row)) return false;
  return OWNER_KEYS.some(k => { const v = (row as Record<string, unknown>)[k]; return typeof v === 'string' && secret(v.toLowerCase()); });
}

/** The oldest read first, until what is left fits. */
export function toDrop(rows: { url: string; used: number; size: number }[], limit: number): string[] {
  let total = rows.reduce((n, r) => n + r.size, 0);
  const out: string[] = [];
  for (const r of [...rows].sort((a, b) => a.used - b.used)) {
    if (total <= limit) break;
    total -= r.size;
    out.push(r.url);
  }
  return out;
}

export class LocalCopy {
  private meta = new Map<string, Meta>();
  private db: Promise<IDBDatabase | null>;
  limit = 500 * 1024 * 1024;

  constructor(name = 'hestia.copy') {
    this.db = typeof indexedDB === 'undefined' ? Promise.resolve(null) : new Promise(res => {
      const req = indexedDB.open(name, 1);
      req.onupgradeneeded = () => { req.result.createObjectStore('body'); req.result.createObjectStore('meta', { keyPath: 'url' }); };
      req.onsuccess = () => {
        const all = req.result.transaction('meta').objectStore('meta').getAll() as IDBRequest<Meta[]>;
        all.onsuccess = () => { for (const m of all.result) this.meta.set(m.url, m); res(req.result); };
        all.onerror = () => res(req.result);
      };
      req.onerror = () => res(null);           // private window: nothing is kept
    });
  }

  async get(url: string): Promise<Kept | null> {
    const db = await this.db, m = this.meta.get(url);
    if (!db || !m) return null;
    const text = await done<string>(db.transaction('body').objectStore('body').get(url)).catch(() => undefined);
    if (typeof text !== 'string') return null;
    m.used = Date.now();
    try { return { data: JSON.parse(text), at: m.at }; } catch { return null; }
  }

  /** When the answer kept here was taken; 0 = there is none. */
  async at(url: string): Promise<number> { await this.db; return this.meta.get(url)?.at ?? 0; }

  /** Keeps the answer; true when it is not the one of before. */
  async put(url: string, module: string, data: unknown): Promise<boolean> {
    const db = await this.db;
    if (!db) return false;
    const text = JSON.stringify(data);
    const old = await done<string>(db.transaction('body').objectStore('body').get(url)).catch(() => undefined);
    const now = Date.now(), m: Meta = { url, module, at: now, used: now, size: (url.length + text.length) * 2 };
    try {
      const tx = db.transaction(['body', 'meta'], 'readwrite');
      if (old !== text) tx.objectStore('body').put(text, url);
      tx.objectStore('meta').put(m);
      await finished(tx);
      this.meta.set(url, m);
    } catch { return false; }                 // no room: the page works, only without its copy
    const drop = toDrop([...this.meta.values()], this.limit);
    if (drop.length) await this.drop(drop);
    return old !== text;
  }

  get size(): number { let n = 0; for (const m of this.meta.values()) n += m.size; return n; }

  /** Forgets what is no longer allowed (a module that stopped declaring it, an address no longer read). */
  async keepOnly(allowed: (module: string) => boolean, maxAgeDays = 60): Promise<void> {
    await this.db;
    const old = Date.now() - maxAgeDays * 86_400_000;
    await this.drop([...this.meta.values()].filter(m => !allowed(m.module) || m.used < old).map(m => m.url));
  }

  async clear(): Promise<void> { await this.db; await this.drop([...this.meta.keys()]); }

  private async drop(urls: string[]): Promise<void> {
    const db = await this.db;
    if (!db || !urls.length) return;
    const tx = db.transaction(['body', 'meta'], 'readwrite');
    for (const u of urls) { tx.objectStore('body').delete(u); tx.objectStore('meta').delete(u); this.meta.delete(u); }
    await finished(tx).catch(() => undefined);
  }
}

function done<T>(r: IDBRequest): Promise<T> { return new Promise((res, rej) => { r.onsuccess = () => res(r.result as T); r.onerror = () => rej(r.error); }); }
function finished(tx: IDBTransaction): Promise<void> { return new Promise((res, rej) => { tx.oncomplete = () => res(); tx.onerror = tx.onabort = () => rej(tx.error); }); }

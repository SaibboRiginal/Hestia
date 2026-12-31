import { signal } from '@angular/core';

export type Miss = '' | 'offline' | 'down';
/** Labels and options shared by the pages of a module: alone they are not a page. */
const SHARED = /\/(meta|options|categories|bootstrap|counts)$/;

/**
 * What one page of a module could read, so that missing data is never told as empty (Marko 2026-12-25): the frame says
 * it instead of the page when nothing arrived, the kit's «nothing here» changes its words when a part is missing, and a
 * copy says of when it is.
 */
export class PageFacts {
  private read = new Map<string, { miss: Miss; at: number; old: boolean; shared: boolean }>();
  private waiting = 0;
  /** Without network, and nothing of the page is kept here (a module that does not answer explains itself on its page). */
  readonly nothing = signal(false);
  /** A part could not be read. */
  readonly part = signal<Miss>('');
  /** The page shows a copy because nobody answers now. */
  readonly old = signal(false);
  /** The oldest of what is shown. */
  readonly at = signal(0);

  ask(): void { this.waiting++; }

  note(url: string, r: { status: number; ok: boolean; at?: number; old?: boolean }, optional = false): void {
    this.waiting = Math.max(0, this.waiting - 1);
    const miss: Miss = r.ok ? '' : r.status === 0 ? 'offline' : r.status >= 502 && r.status <= 504 ? 'down' : '';
    const path = url.split('?')[0];
    // The same thing asked in another way (a filter, a search) takes the place of the one before.
    for (const k of this.read.keys()) if (k.split('?')[0] === path && (miss === '' || k === url)) this.read.delete(k);
    if (!(miss && optional)) this.read.set(url, { miss, at: r.ok ? r.at ?? Date.now() : 0, old: !!r.old, shared: SHARED.test(path) });
    this.tell();
  }

  /** Another thing is open on the same page: what was read for the one before does not count. */
  clear(): void { this.read.clear(); this.tell(); }

  private tell(): void {
    const all = [...this.read.values()], lost = all.filter(x => x.miss), got = all.filter(x => !x.miss);
    const miss: Miss = lost.some(x => x.miss === 'offline') ? 'offline' : lost.length ? 'down' : '';
    this.part.set(miss);
    this.nothing.set(miss === 'offline' && !this.waiting && !got.some(x => !x.shared));
    this.old.set(got.some(x => x.old));
    this.at.set(got.length ? Math.min(...got.filter(x => x.at).map(x => x.at)) : 0);
  }
}

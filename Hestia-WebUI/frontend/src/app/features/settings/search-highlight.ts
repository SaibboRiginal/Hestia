import { norm } from './central-settings.store';

/**
 * Marks the words of the Settings search inside a container, like VS Code: every visible text that contains a word
 * of the query gets the `settings-hit` highlight (CSS Custom Highlight API, style in styles.scss). Same rule as
 * `matches()`: case and accents are ignored. Inputs, selects and anything under `[data-no-hit]` are skipped.
 * Browsers without the API simply show no marks.
 */
export const HIT_HIGHLIGHT = 'settings-hit';

export function markHits(root: HTMLElement | null | undefined, query: string): void {
  const reg = (globalThis as any).CSS?.highlights as Map<string, unknown> | undefined;
  const HighlightCtor = (globalThis as any).Highlight;
  if (!reg || !HighlightCtor) return;
  const words = norm(query).split(/\s+/).filter(Boolean);
  if (!root || !words.length) { reg.delete(HIT_HIGHLIGHT); return; }
  const ranges: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: n => {
      const p = n.parentElement;
      if (!p || !n.nodeValue?.trim()) return NodeFilter.FILTER_REJECT;
      if (p.closest('input, textarea, select, option, script, style, [data-no-hit]')) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const text = n.nodeValue!;
    // Normalised text with a map back to the original offsets (accents removed change the length).
    let flat = ''; const at: number[] = [];
    for (let i = 0; i < text.length; i++) { const c = norm(text[i]); for (const ch of c) { flat += ch; at.push(i); } }
    at.push(text.length);
    for (const w of words) {
      for (let k = flat.indexOf(w); k >= 0; k = flat.indexOf(w, k + w.length)) {
        const r = document.createRange();
        r.setStart(n, at[k]); r.setEnd(n, at[k + w.length - 1] + 1);
        ranges.push(r);
      }
    }
  }
  reg.set(HIT_HIGHLIGHT, new HighlightCtor(...ranges));
}

/**
 * Where the blocks of a board go: cells only, no page (tested in `tests/board.test.mjs`). The width decides the columns
 * (4 on a phone, 8 on a tablet, 12 on a computer) and each has an arrangement of its own.
 */
export type Cols = 4 | 8 | 12;
/** A block in the owner's order. `own` = its height was chosen too: what does not fit scrolls inside it. */
export interface Cell { id: string; w: number; h: number; own: boolean; }
export interface Spot extends Cell { x: number; y: number; }
/** What a block asks for when nobody has touched it: «w h» on a computer, «w h» on a phone. */
export type Wish = { id: string; w: number; h: number; pw: number; ph: number; fixed: '' | 'wide' | 'all' };
/** As it is saved: [id, w, h, 1 when the height is the owner's]; a height nobody chose follows the content. */
export type Kept = [string, number, number, number?][];

export const ROW = 48, MAX_H = 24;
export const colsOf = (width: number): Cols => width < 600 ? 4 : width < 960 ? 8 : 12;
/** Never narrower than something readable. */
export const minW = (cols: Cols, width: number) => width / cols * 2 < 130 ? 3 : 2;
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, Math.round(v) || a));

export function wish(id: string, cells = '', fixed = ''): Wish {
  const [w = 4, h = 1, pw = 4, ph = h] = cells.split(/\s+/).filter(Boolean).map(Number);
  return { id, w, h, pw, ph, fixed: fixed === 'wide' || fixed === 'all' ? fixed : '' };
}
function first(b: Wish, cols: Cols): Cell {
  const w = cols === 12 ? b.w : cols === 8 ? (b.w > 6 ? 8 : b.w < 4 ? 2 : 4) : b.pw;
  return { id: b.id, w: clamp(w, 1, cols), h: clamp(cols === 4 ? b.ph : b.h, 1, MAX_H), own: b.fixed === 'all' || b.fixed === 'wide' && cols > 4 };
}

/** The blocks that are there, in the owner's order and size; one never seen before goes where the page puts it. */
export function arranged(blocks: Wish[], kept: unknown, cols: Cols): Cell[] {
  const here = new Map(blocks.map(b => [b.id, b])), out: Cell[] = [];
  if (Array.isArray(kept)) for (const k of kept) {
    if (!Array.isArray(k) || !here.has(k[0]) || out.some(c => c.id === k[0])) continue;
    out.push({ id: k[0], w: clamp(Number(k[1]), 1, cols), h: clamp(Number(k[2]), 1, MAX_H), own: !!k[3] });
  }
  blocks.forEach((b, i) => {
    if (out.some(c => c.id === b.id)) return;
    const before = blocks.slice(0, i).reverse().find(q => out.some(c => c.id === q.id));
    out.splice(before ? out.findIndex(c => c.id === before.id) + 1 : 0, 0, first(b, cols));
  });
  return out;
}
export const keep = (cells: Cell[]): Kept => cells.map(c => c.own ? [c.id, c.w, c.h, 1] : [c.id, c.w, 1]);

/** Each block in the first free place, in order: they never lie on each other and a small one fills a hole left above. */
export function place(cells: Cell[], cols: Cols): Spot[] {
  const taken: boolean[][] = [];
  return cells.map(c => {
    const w = Math.min(c.w, cols);
    for (let y = 0; ; y++) for (let x = 0; x + w <= cols; x++) {
      let free = true;
      for (let b = 0; free && b < c.h; b++) for (let a = 0; free && a < w; a++) free = !taken[y + b]?.[x + a];
      if (!free) continue;
      for (let b = 0; b < c.h; b++) { const row = taken[y + b] ??= []; for (let a = 0; a < w; a++) row[x + a] = true; }
      return { ...c, w, x, y };
    }
  });
}
/** The same list with one block moved where another is. */
export function moved(cells: Cell[], id: string, to: number): Cell[] {
  const from = cells.findIndex(c => c.id === id), out = cells.filter(c => c.id !== id);
  if (from >= 0) out.splice(clamp(to, 0, out.length), 0, cells[from]);
  return out;
}
/** The name of a size for a widget that draws itself differently when it is small or big. */
export const sizeName = (w: number, h: number, cols: Cols): 's' | 'm' | 'l' | 'xl' => w / cols <= .34 ? 's' : h <= 4 ? 'm' : w / cols <= .67 ? 'l' : 'xl';

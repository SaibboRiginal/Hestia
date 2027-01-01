/** Where a floating box of `w` x `h` goes for the button `a`: under it when there is room, otherwise above it, on the
 *  side with more space; its edge lined up with the button's and always whole inside the window. */
export function beside(a: { x: number; y: number; width?: number; height?: number }, w: number, h: number,
                       align: 'left' | 'right' = 'left', up = false, vw = window.innerWidth, vh = window.innerHeight) {
  const m = 8, gap = 6, top = a.y, bottom = a.y + (a.height ?? 0);
  const below = vh - m - bottom - gap, above = top - gap - m;
  const over = up ? above >= h || above >= below : below < h && above > below;
  const maxHeight = Math.max(120, over ? above : below), tall = Math.min(h, maxHeight);
  const x = align === 'right' ? a.x + (a.width ?? 0) - w : a.x;
  return { x: Math.max(m, Math.min(x, vw - w - m)), y: Math.max(m, Math.min(over ? top - gap - tall : bottom + gap, vh - tall - m)), maxHeight };
}

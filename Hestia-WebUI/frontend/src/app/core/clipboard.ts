/** Words of an HTML text and the clipboard, for every «Copy» of the site. */

/** What a person reads of an HTML text: one line per paragraph, list item or table row. Nothing in it is run or loaded
 *  (DOMParser, unlike `innerHTML`). `drop` = CSS selector of what stays out. */
export function htmlText(html: string, drop = ''): string {
  const body = new DOMParser().parseFromString(html || '', 'text/html').body;
  if (drop) body.querySelectorAll(drop).forEach(n => n.remove());
  body.querySelectorAll('br').forEach(n => n.replaceWith('\n'));
  body.querySelectorAll('td, th').forEach(n => n.append('\t'));
  body.querySelectorAll('p, div, li, h1, h2, h3, h4, h5, h6, tr, pre, blockquote').forEach(n => n.append('\n'));
  const lines = (body.textContent || '').split('\n').map(l => l.trimEnd());
  return lines.filter((l, i) => l || (i > 0 && lines[i - 1])).join('\n').trim();
}

/** Puts a text on the clipboard; false when the browser refuses. `navigator.clipboard` exists only on https and on
 *  localhost: from another device of the home the text is selected and copied the old way. */
export async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* the old way */ }
  const box = Object.assign(document.createElement('textarea'), { value: text, readOnly: true });
  box.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
  // Inside an open window the focus cannot leave it.
  const back = document.activeElement as HTMLElement | null, home = back?.closest('[role=dialog], dialog') ?? document.body;
  home.append(box);
  box.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { /* refused */ }
  box.remove();
  back?.focus?.();
  return ok;
}

/** A character as `GET /api/appearance/now` gives it: a sheet with one row per animation (Aphrodite `characters.py`). */
export interface Character {
  id: string; name: string; role: 'assistant' | 'pet'; builtin?: boolean; sheet: string; frame: { w: number; h: number };
  scale: number; feet: number; animations: Record<string, { row: number; frames: number; fps: number; loop: boolean }>;
}

/** Every character of a role is as tall on the page and takes the pointer on the same area, whoever drew it (px, normal size). */
export const PAGE = { assistant: { tall: 116, hit: { w: 58, h: 103 } }, pet: { tall: 60, hit: { w: 52, h: 50 } } };

/** The nearest animation a sheet has: a character with few poses still works. */
const INSTEAD: Record<string, string> = {
  run: 'walk', walk: 'idle', jump: 'run', fall: 'jump', land: 'sit', sit: 'idle', look: 'idle', play: 'happy', groom: 'sit', held: 'fall', happy: 'idle', sleep: 'sit', surprised: 'held', dizzy: 'held', sulk: 'sit',
  fly: 'look', think: 'look', talk: 'happy', listen: 'look', wave: 'happy', point: 'wave', judge: 'think', eyeroll: 'judge', sigh: 'judge', facepalm: 'sigh', comfort: 'happy',
};

export function pick(c: Character, name: string): string {
  for (let n = name, i = 0; n && i < 9; n = INSTEAD[n], i++) if (c.animations[n]) return n;
  return 'idle';
}

/** The box of the first still frame that is not transparent. */
function measure(img: HTMLImageElement, c: Character): { tall: number; reach: number } | null {
  const { w, h } = c.frame, row = c.animations['idle']?.row ?? 0;
  try {
    const canvas = Object.assign(document.createElement('canvas'), { width: w, height: h }), g = canvas.getContext('2d', { willReadFrequently: true })!;
    g.drawImage(img, 0, row * h, w, h, 0, 0, w, h);
    return bodyBox(g.getImageData(0, 0, w, h).data, w, h);
  } catch { return null; }
}

/** Height and reach from the middle of what is drawn in a frame of RGBA pixels; null when nothing is. */
export function bodyBox(px: ArrayLike<number>, w: number, h: number): { tall: number; reach: number } | null {
  let top = h, low = -1, left = w, right = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (px[(y * w + x) * 4 + 3] < 60) continue;
    if (y < top) top = y;
    low = y;
    if (x < left) left = x;
    if (x > right) right = x;
  }
  return low < 0 ? null : { tall: low - top + 1, reach: Math.max(w / 2 - left, right + 1 - w / 2) };
}

/** Draws one character on its canvas, only when the frame changes. */
export class Sprite {
  private img: HTMLImageElement | null = null;
  private name = '';
  private since = 0;
  private drawn = '';
  char: Character | null = null;
  /** The still body in the sheet: how tall, and how far from the middle of the frame it gets (px of the sheet). */
  private body: { tall: number; reach: number } | null = null;

  load(c: Character, url: string): void {
    if (this.char?.id === c.id && this.char.sheet === c.sheet) { this.char = c; return; }
    this.char = c;
    this.img = null;
    this.drawn = '';
    const img = new Image();
    img.onload = () => { if (this.char?.sheet === c.sheet) { this.body = measure(img, c); this.img = img; this.drawn = ''; } };
    img.src = url;
  }

  get ready(): boolean { return !!this.img; }

  /** Page px for a px of the sheet at normal size: the body gets the height of its role. Pixel art only in whole steps. */
  get fit(): number {
    const c = this.char;
    if (!c || !this.body) return c?.scale ?? 2;
    const k = PAGE[c.role].tall / this.body.tall;
    return c.scale < 1 ? k : Math.max(1, Math.round(k));
  }
  /** Half the width of the body on the page at normal size. */
  get half(): number { return this.body ? this.body.reach * this.fit : 0; }

  draw(canvas: HTMLCanvasElement, want: string, flip: boolean, now: number, still = false): void {
    const c = this.char;
    if (!c || !this.img) return;
    const name = pick(c, want), a = c.animations[name];
    if (name !== this.name) { this.name = name; this.since = now; }
    const n = Math.floor((now - this.since) * a.fps);
    const i = still ? 0 : a.loop ? n % a.frames : Math.min(n, a.frames - 1);
    const key = `${name}:${i}:${flip}`;
    if (key === this.drawn) return;
    this.drawn = key;
    const { w, h } = c.frame;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    canvas.style.imageRendering = c.scale < 1 ? 'auto' : 'pixelated';       // a drawing is made smaller, pixel art larger
    const g = canvas.getContext('2d')!;
    g.setTransform(flip ? -1 : 1, 0, 0, 1, flip ? w : 0, 0);
    g.clearRect(0, 0, w, h);
    g.drawImage(this.img, i * w, a.row * h, w, h, 0, 0, w, h);
  }
}

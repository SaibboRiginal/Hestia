/** A character as `GET /api/appearance/now` gives it: a sheet with one row per animation (Aphrodite `characters.py`). */
export interface Character {
  id: string; name: string; role: 'assistant' | 'pet'; builtin?: boolean; sheet: string; frame: { w: number; h: number };
  scale: number; feet: number; animations: Record<string, { row: number; frames: number; fps: number; loop: boolean }>;
}

/** The nearest animation a sheet has: a character with few poses still works. */
const INSTEAD: Record<string, string> = {
  run: 'walk', walk: 'idle', jump: 'run', fall: 'jump', land: 'sit', sit: 'idle', look: 'idle', play: 'happy', groom: 'sit', held: 'fall', happy: 'idle', sleep: 'sit',
  fly: 'look', think: 'look', talk: 'happy', listen: 'look', wave: 'happy', point: 'wave', judge: 'think', eyeroll: 'judge', sigh: 'judge', facepalm: 'sigh', comfort: 'happy',
};

export function pick(c: Character, name: string): string {
  for (let n = name, i = 0; n && i < 9; n = INSTEAD[n], i++) if (c.animations[n]) return n;
  return 'idle';
}

/** Draws one character on its canvas, only when the frame changes. */
export class Sprite {
  private img: HTMLImageElement | null = null;
  private name = '';
  private since = 0;
  private drawn = '';
  char: Character | null = null;

  load(c: Character, url: string): void {
    if (this.char?.id === c.id && this.char.sheet === c.sheet) { this.char = c; return; }
    this.char = c;
    this.img = null;
    this.drawn = '';
    const img = new Image();
    img.onload = () => { if (this.char?.sheet === c.sheet) { this.img = img; this.drawn = ''; } };
    img.src = url;
  }

  get ready(): boolean { return !!this.img; }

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

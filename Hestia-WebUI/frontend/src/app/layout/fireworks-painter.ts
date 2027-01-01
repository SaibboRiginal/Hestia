import { Rgb, Shell, climb, drop, lasts, light, spread } from './fireworks';

/** Steps of a tail: each is fainter and thinner than the one before, which is what makes it melt away. */
const TAIL = 6;

/** Finer steps of colour where the browser has them (the others ignore it): a wide faint glow shows no rings. */
const FINE = { colorType: 'float16' } as CanvasRenderingContext2DSettings;

/**
 * Paints the shells of `fireworks.ts` at a given second: the climb, a soft flash, sparks with tails that melt away. Light is
 * added to light on a dark page; on a light page, where added light cannot be seen, the colours are deeper.
 */
export function painter(canvas: HTMLCanvasElement): (shells: Shell[], t: number) => void {
  const ctx = canvas.getContext('2d', FINE)!;
  const dark = getComputedStyle(canvas).color === 'rgb(255, 255, 255)';
  const mix = (a: Rgb, b: Rgb, k: number): Rgb => [0, 1, 2].map(i => Math.round(a[i] + (b[i] - a[i]) * k)) as Rgb;
  const ink = (c: Rgb): Rgb => dark ? c : c.map(v => Math.round(v * v / 255)) as Rgb;
  const css = (c: Rgb, a: number) => `rgb(${c.join(' ')} / ${a.toFixed(3)})`;
  /** A soft ball of light for each colour, painted once and then only copied. */
  const balls = new Map<string, HTMLCanvasElement>();
  const ball = (c: Rgb): HTMLCanvasElement => {
    let b = balls.get(c.join());
    if (!b) {
      b = Object.assign(document.createElement('canvas'), { width: 128, height: 128 });
      const g = b.getContext('2d', FINE)!, r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
      // Many stops on a falling curve: two would show a rim.
      for (let i = 0; i <= 10; i++) r.addColorStop(i / 10, css(c, Math.pow(1 - i / 10, 2.2)));
      g.fillStyle = r;
      g.fillRect(0, 0, 128, 128);
      balls.set(c.join(), b);
    }
    return b;
  };
  const glow = (c: Rgb, x: number, y: number, r: number, alpha: number) => {
    if (alpha <= 0.004) return;
    ctx.globalAlpha = Math.min(1, alpha);
    ctx.drawImage(ball(c), x - r, y - r, r * 2, r * 2);
  };

  return (shells, t) => {
    const w = canvas.clientWidth, h = canvas.clientHeight, sharp = Math.min(devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * sharp) || canvas.height !== Math.round(h * sharp)) {
      canvas.width = Math.round(w * sharp);
      canvas.height = Math.round(h * sharp);
    }
    ctx.setTransform(sharp, 0, 0, sharp, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over';
    ctx.lineCap = 'round';
    // On a tall phone the bursts may go past the sides a little, or they would be tiny.
    const unit = Math.min(w, h) * (w < h ? 1.25 : 1), px = Math.max(1, unit / 640);

    for (const s of shells) {
      const age = t - s.at;
      if (age < 0 || age > lasts(s)) continue;
      const x = s.x * w, y = s.y * h, colour = ink(s.colour);

      if (age < s.rise) {
        // The climb: a thread of gold that thins out behind the shell.
        const at = (k: number): [number, number] => {
          const c = climb(Math.max(0, k));
          return [x + s.lean * unit * (1 - c), h + 10 + (y - h - 10) * c];
        };
        const k = age / s.rise, gold = ink([255, 214, 150]), fade = 1 - k * k * 0.7;
        for (let i = 0; i < 14; i++) {
          const a = at(k - i * 0.016), b = at(k - (i + 1) * 0.016);
          ctx.globalAlpha = 1;
          ctx.strokeStyle = css(gold, fade * 0.8 * Math.pow(1 - i / 14, 1.8));
          ctx.lineWidth = px * 2.4 * (1 - i / 16);
          ctx.beginPath(); ctx.moveTo(...a); ctx.lineTo(...b); ctx.stroke();
        }
        glow(gold, ...at(k), px * 11, fade * 0.8);
        continue;
      }

      const e = age - s.rise;
      // The flash, and the coloured light it leaves in the air.
      glow(ink([255, 244, 222]), x, y, unit * 0.2 * (0.5 + spread(s, e)), Math.exp(-e * 7) * (dark ? 0.95 : 0.6));
      glow(colour, x, y + drop(s, e) * unit, unit * 0.46, Math.exp(-e * 1.5) * (dark ? 0.42 : 0.3));

      ctx.globalAlpha = 1;
      for (const g of s.groups) {
        const shine = light(g, e);
        if (!shine) continue;
        const c = ink(g.colour), hot = dark ? mix(c, [255, 255, 255], 0.65 * Math.exp(-e * 1.6)) : c;
        const step = s.tail / TAIL;
        for (let i = TAIL - 1; i >= 0; i--) {
          const a = e - i * step, b = a - step;
          if (a <= 0) continue;
          const ra = spread(s, a) * unit, rb = spread(s, b) * unit, da = y + drop(s, a) * unit, db = y + drop(s, b) * unit;
          ctx.strokeStyle = css(i ? c : hot, shine * (dark ? 0.85 : 0.95) * Math.pow(1 - i / TAIL, 1.7));
          ctx.lineWidth = px * g.width * (1 - i / (TAIL + 2));
          ctx.beginPath();
          for (const [vx, vy] of g.sparks) { ctx.moveTo(x + vx * rb, db + vy * rb); ctx.lineTo(x + vx * ra, da + vy * ra); }
          ctx.stroke();
        }
        const r = spread(s, e) * unit, d = y + drop(s, e) * unit;
        g.sparks.forEach(([vx, vy], i) => {
          // Towards the end the sparks of some shells glitter, each at its own moment.
          const blink = g.twinkle ? 1 - g.twinkle * Math.min(1, e / g.life * 1.6) * (0.5 + 0.5 * Math.sin(e * 22 + i * 2.1)) : 1;
          glow(c, x + vx * r, d + vy * r, px * g.width * 7, shine * blink * (dark ? 0.55 : 0.35));
          glow(hot, x + vx * r, d + vy * r, px * g.width * 2.6, shine * blink);
        });
        ctx.globalAlpha = 1;
      }
    }
  };
}

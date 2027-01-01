/**
 * The fireworks of New Year's Eve and New Year's Day: which shells go up, when, and where each spark is at a given second.
 * Pure functions (no Angular, no canvas), tested in `tests/fireworks.test.mjs`; `<hx-fireworks>` paints them.
 * Lengths are in units of the screen's shorter side, so a phone and a wide screen get the same round bursts.
 */
export type Rgb = [number, number, number];
/** Sparks that share colour and life are painted together: one stroke for all of them, whatever their number. */
export interface Group { colour: Rgb; life: number; width: number; twinkle: number; sparks: [number, number][]; }
export interface Shell {
  /** Second of the launch, seconds of the climb. */
  at: number; rise: number;
  /** Where it bursts: 0-1 of the width and of the height; `lean` = how far to the side it started from. */
  x: number; y: number; lean: number;
  /** How fast the air stops the sparks, how hard they fall, seconds of tail behind each one. */
  drag: number; fall: number; tail: number;
  colour: Rgb; groups: Group[];
}
type Shape = 'flower' | 'willow' | 'ring' | 'palm';

/** Seconds of the whole show: `.fx` in `appearance-layer.component.ts` has faded out by then. */
export const SHOW = 11;

const GOLD: Rgb = [255, 190, 92], AMBER: Rgb = [255, 138, 61], ROSE: Rgb = [255, 92, 138], RED: Rgb = [255, 77, 77], VIOLET: Rgb = [166, 118, 255],
  BLUE: Rgb = [84, 148, 255], AQUA: Rgb = [64, 214, 210], GREEN: Rgb = [92, 219, 138], PEARL: Rgb = [255, 236, 205];

/** The programme: at, x, y, radius, shape, outer colour, inner colour. It opens alone, thickens, and closes with gold all over. */
const PROGRAMME: [number, number, number, number, Shape, Rgb, Rgb][] = [
  [0.0, 0.30, 0.30, 0.34, 'flower', ROSE, GOLD],
  [0.9, 0.74, 0.24, 0.30, 'ring', AQUA, PEARL],
  [1.7, 0.52, 0.34, 0.38, 'willow', GOLD, PEARL],
  [2.7, 0.14, 0.22, 0.26, 'flower', VIOLET, BLUE],
  [3.1, 0.86, 0.36, 0.34, 'palm', AMBER, GOLD],
  [3.9, 0.42, 0.20, 0.34, 'flower', BLUE, AQUA],
  [4.6, 0.68, 0.30, 0.26, 'ring', ROSE, VIOLET],
  [5.0, 0.22, 0.36, 0.32, 'flower', GREEN, GOLD],
  [5.9, 0.82, 0.22, 0.34, 'flower', RED, AMBER],
  [6.3, 0.16, 0.26, 0.40, 'willow', GOLD, PEARL],
  [6.5, 0.50, 0.22, 0.48, 'willow', GOLD, PEARL],
  [6.7, 0.84, 0.28, 0.40, 'willow', GOLD, PEARL],
];

/** Always the same show (small fixed pseudo-random sequence): nothing jumps when the page is drawn again. */
export function programme(): Shell[] {
  let seed = 20270101;
  const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  const near = (v: number, play: number) => v * (1 + (rnd() * 2 - 1) * play);
  /** Points all over a ball seen from afar, each a little off: full in the middle, sharp at the edge. */
  const ball = (count: number, radius: number, play: number): [number, number][] => Array.from({ length: count }, (_, i) => {
    const z = 1 - (2 * i + 1) / count, a = i * 2.39996 + rnd() * 0.25, r = near(radius, play) * Math.sqrt(1 - z * z);
    return [r * Math.cos(a), r * Math.sin(a)];
  });
  /** The same sparks in some groups that go out one after the other, so that a burst never vanishes at once. */
  const groups = (sparks: [number, number][], colour: Rgb, life: number, width: number, twinkle = 0): Group[] =>
    [0.78, 0.9, 1, 1.12].map((k, g) => ({ colour, life: life * k, width, twinkle, sparks: sparks.filter((_, i) => i % 4 === g) }));

  return PROGRAMME.map(([at, x, y, radius, shape, outer, inner]) => {
    const base = { at, x, y, rise: near(1.05, 0.08), lean: (rnd() - 0.5) * 0.16, colour: outer };
    switch (shape) {
      case 'willow': return { ...base, drag: 1.5, fall: 0.2, tail: 0.75,
        groups: [...groups(ball(84, radius, 0.14), outer, 3, 1.5, 0.5), ...groups(ball(20, radius * 0.5, 0.2), inner, 1.9, 1.3, 0.8)] };
      case 'palm': return { ...base, drag: 1.6, fall: 0.22, tail: 0.6,
        groups: [...groups(ball(26, radius, 0.1), outer, 2.3, 2.8), ...groups(ball(24, radius * 0.35, 0.2), inner, 1.4, 1.4, 0.6)] };
      case 'ring': {
        // A hoop leaning to one side, around a small heart.
        const tilt = 0.35 + rnd() * 0.3, turn = rnd() * Math.PI;
        const hoop = Array.from({ length: 48 }, (_, i): [number, number] => {
          const a = i / 48 * 2 * Math.PI, px = Math.cos(a) * radius, py = Math.sin(a) * radius * tilt;
          return [px * Math.cos(turn) - py * Math.sin(turn), px * Math.sin(turn) + py * Math.cos(turn)];
        });
        return { ...base, drag: 2.4, fall: 0.1, tail: 0.3,
          groups: [...groups(hoop, outer, 1.9, 2), ...groups(ball(44, radius * 0.48, 0.08), inner, 1.7, 1.5)] };
      }
      default: return { ...base, drag: 2.3, fall: 0.12, tail: 0.38,
        groups: [...groups(ball(100, radius, 0.06), outer, 2.1, 1.8), ...groups(ball(44, radius * 0.52, 0.08), inner, 1.7, 1.6, 0.4)] };
    }
  });
}

/** Share of its way a spark has done after `t` seconds: a burst, then the air holds it. */
export const spread = (s: Shell, t: number): number => 1 - Math.exp(-s.drag * Math.max(0, t));
/** How much lower it is by then. */
export const drop = (s: Shell, t: number): number => s.fall * (Math.max(0, t) - spread(s, t) / s.drag);
/** Light of a group, 0-1: full at once, then it goes out softly. */
export function light(g: Group, t: number): number {
  const k = t / g.life;
  return k < 0 || k >= 1 ? 0 : (1 - k * k) * (1 - k * k);
}
/** Seconds from launch to the last spark out. */
export const lasts = (s: Shell): number => s.rise + Math.max(...s.groups.map(g => g.life));
/** Share of the climb done at `k` (0-1) of its time: fast at first, still at the top. */
export const climb = (k: number): number => 1 - (1 - k) * (1 - k);

/**
 * Leaves and petals, painted once each on a small sheet: outline, colours that run into each other, veins, light.
 * Seven leaves and seven petals, none a mirror of itself: a drawing that is the same on both sides looks like a stamp.
 */
type G = CanvasRenderingContext2D;
type P = [number, number];
const TAU = Math.PI * 2;
/** The same numbers at every visit, so a leaf never changes while you look at it. */
const dice = (seed: number) => () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** A closed line through the points, soft at each of them; `hard` points stay a tip. */
function outline(pts: P[], hard: (i: number) => boolean = () => false): Path2D {
  const d = new Path2D(), n = pts.length, mid = (i: number): P => [(pts[i % n][0] + pts[(i + 1) % n][0]) / 2, (pts[i % n][1] + pts[(i + 1) % n][1]) / 2];
  d.moveTo(...mid(n - 1));
  for (let i = 0; i < n; i++) { if (hard(i)) { d.lineTo(...pts[i]); d.lineTo(...mid(i)); } else d.quadraticCurveTo(...pts[i], ...mid(i)); }
  d.closePath();
  return d;
}

// ── leaves ────────────────────────────────────────────────────────────
type Leaf = { edge: Path2D; veins: P[][]; rib: P[] };
/** The middle line leans to one side: nothing that grew is straight. */
const lean = (y: number, k: number) => k * ((y / 46) ** 2 - .35) * 9;

/** Birch, beech: an oval with small teeth. */
function oval(wide: number, teeth: number, k: number): Leaf {
  const side = (s: number): P[] => Array.from({ length: teeth * 2 + 1 }, (_, i) => {
    const t = i / (teeth * 2), y = mix(-47, 27, t), w = wide * Math.sin(Math.PI * t ** 1.45) ** .9 * (i % 2 ? 1.05 : .95);
    return [lean(y, k) + s * w, y - (i % 2 ? 2 : 0)] as P;
  });
  const right = side(1), left = side(-.92).reverse();
  const veins = [-27, -17, -7, 3, 13].flatMap(y => [1, -.92].map(s => { const t = (y - 9 + 47) / 74, w = wide * Math.sin(Math.PI * t ** 1.45) * .86;
    return [[lean(y, k), y], [lean(y, k) + s * w * .55, y - 7], [lean(y - 12, k) + s * w, y - 14]] as P[]; }));
  return { edge: outline([...right, ...left.slice(1, -1)], i => i === 0), veins, rib: [-43, -20, 5, 28, 46].map(y => [lean(y, k), y] as P) };
}
/** Oak: round lobes, deeper towards the stem. */
function oak(k: number): Leaf {
  const half = (s: number): P[] => [[0, -47], [9, -46], [13, -38], [8, -32], [19, -32], [24, -23], [18, -16], [11, -14], [24, -13], [29, -3], [22, 4], [10, 3], [19, 7], [20, 16], [12, 20], [5, 20], [2, 29]]
    .map(([x, y]) => [lean(y, k) + s * x * (s < 0 ? .94 : 1), y + (s < 0 ? 2 : 0)] as P);
  return { edge: outline([...half(1), ...half(-1).reverse().slice(0, -1)]), rib: [-42, -18, 4, 28, 47].map(y => [lean(y, k), y] as P),
    veins: [[-20, 17, -27], [-4, 23, -8], [11, 15, 13]].flatMap(([y, x, to]) => [1, -1].map(s => [[lean(y, k), y], [lean(y, k) + s * x * .5, mix(y, to, .6)], [lean(to, k) + s * x, to]] as P[])) };
}
/** Maple: five pointed lobes, each with its shoulders. */
function maple(k: number): Leaf {
  const at = (a: number, r: number): P => { const x = Math.sin(a) * r, y = 9 - Math.cos(a) * r; return [x + lean(y, k) * .6, y]; };
  const lobes: [number, number, number][] = [[-1.98, 30, .2], [-.98, 45, .17], [0, 56, .15], [.94, 47, .17], [1.93, 31, .2]], pts: P[] = [], tip = new Set<number>();
  const add = (p: P, hard: boolean) => { if (hard) tip.add(pts.length); pts.push(p); };
  lobes.forEach(([a, r, w], i) => {
    if (i) add(at((a + lobes[i - 1][0]) / 2, 17), false);
    add(at(a - w * 1.25, r * .56), false); add(at(a - w * 1.75, r * .72), true); add(at(a - w * .62, r * .74), false);
    add(at(a, r), true);
    add(at(a + w * .62, r * .74), false); add(at(a + w * 1.75, r * .72), true); add(at(a + w * 1.25, r * .56), false);
  });
  add(at(2.75, 9), false); add(at(3.14, 5), false); add(at(-2.75, 9), false);
  return { edge: outline(pts, i => tip.has(i)), rib: [at(0, 50), at(0, 24), at(0, 0), at(3.05, 20), at(2.98, 38)],
    veins: lobes.filter(l => l[0]).map(([a, r]) => [at(0, 0), at(a * .96, r * .5), at(a, r * .9)]).concat(lobes.slice(1, 4).flatMap(([a, r, w]) => [-1, 1].map(s => [at(a, r * .42), at(a + s * w, r * .56), at(a + s * w * 1.5, r * .67)]))) };
}
/** Ginkgo: a fan with a cut in the middle. */
function fan(): Leaf {
  const rim = Array.from({ length: 19 }, (_, i) => { const a = mix(-1.22, 1.22, i / 18), r = 56 + Math.sin(i * 2.1) * 1.8 - (i === 9 ? 17 : i === 8 || i === 10 ? 3 : 0) - Math.abs(a) * 5; return [Math.sin(a) * r * .9, 20 - Math.cos(a) * r] as P; });
  return { edge: outline([...rim, [15, 9], [3, 21], [-3, 21], [-15, 10]], i => i === 9), rib: [[0, 18], [1, 27], [3, 36], [8, 47]],
    veins: Array.from({ length: 13 }, (_, i) => { const a = mix(-1.08, 1.08, i / 12); return [[0, 19], [Math.sin(a) * 24, 20 - Math.cos(a) * 29], [Math.sin(a) * 45, 20 - Math.cos(a) * (Math.abs(a) < .12 ? 32 : 47)]] as P[]; }) };
}

const line = (g: G, pts: P[]) => { g.beginPath(); g.moveTo(...pts[0]); for (let i = 1; i < pts.length - 1; i++) { const end = i === pts.length - 2 ? pts[i + 1] : [(pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2] as P; g.quadraticCurveTo(...pts[i], ...end); } g.stroke(); };
function spot(g: G, x: number, y: number, r: number, colour: string, strength: number): void {
  const s = g.createRadialGradient(x, y, 0, x, y, r);
  s.addColorStop(0, colour); s.addColorStop(1, colour + '00');
  g.globalAlpha = strength; g.fillStyle = s; g.fillRect(x - r, y - r, r * 2, r * 2); g.globalAlpha = 1;
}

/** heart · body · edge · last green · vein */
type Tint = [string, string, string, string, string];
function leaf(g: G, l: Leaf, [heart, body, rim, green, vein]: Tint, seed: number): void {
  const r = dice(seed);
  g.strokeStyle = rim; g.lineWidth = 2.6; line(g, l.rib);                                          // the stem, behind
  g.save(); g.clip(l.edge);
  g.fillStyle = body; g.fillRect(-56, -56, 112, 112);
  spot(g, 2, 2, 34, heart, .95);
  for (let i = 0; i < 5; i++) { const a = r() * TAU; spot(g, Math.cos(a) * 34, Math.sin(a) * 34 - 8, 14 + r() * 14, rim, .75); }
  spot(g, -6 + r() * 12, 8 + r() * 10, 20, green, .6);
  for (let i = 0; i < 9; i++) spot(g, (r() - .5) * 70, (r() - .6) * 78, 1.5 + r() * 2.2, rim, .5);
  // one half looks at the light, the other away from it
  const half = new Path2D(); half.moveTo(...l.rib[0]); for (const p of l.rib.slice(1)) half.lineTo(...p); half.lineTo(60, 60); half.lineTo(60, -60); half.closePath();
  g.fillStyle = 'rgba(60,15,5,.17)'; g.fill(half);
  // between two veins the leaf swells a little
  g.lineWidth = 3.4; g.strokeStyle = 'rgba(70,20,5,.13)'; g.save(); g.translate(.9, 1.5); for (const v of l.veins) line(g, v); line(g, l.rib); g.restore();
  g.strokeStyle = vein; g.globalAlpha = .5; g.lineWidth = .85; for (const v of l.veins) line(g, v);
  g.globalAlpha = .75; g.lineWidth = 1.5; line(g, l.rib); g.globalAlpha = 1;
  const light = g.createLinearGradient(-36, -44, 30, 40);
  light.addColorStop(0, 'rgba(255,250,225,.38)'); light.addColorStop(.42, 'rgba(255,250,225,0)'); light.addColorStop(1, 'rgba(60,15,10,.2)');
  g.fillStyle = light; g.fillRect(-56, -56, 112, 112);
  g.strokeStyle = rim; g.globalAlpha = .55; g.lineWidth = 2.2; g.stroke(l.edge);
  g.restore(); g.globalAlpha = 1;
}
const LEAVES: [() => Leaf, Tint][] = [
  [() => maple(.5), ['#f59e0b', '#dc4a1a', '#96200f', '#c98a1a', '#ffd9a0']],
  [() => oval(25, 8, -.8), ['#fde047', '#eab020', '#b45309', '#9aa52a', '#fff3c0']],
  [() => oak(.6), ['#d98a3a', '#b45a1c', '#6f2f0e', '#8f7a2a', '#f3cf9a']],
  [() => fan(), ['#fff08a', '#f4c521', '#d08a0c', '#b9c23a', '#fffbe0']],
  [() => maple(-.7), ['#fb7a3c', '#c4231c', '#7a0f16', '#e08a2a', '#ffc9a8']],
  [() => oval(20, 9, .9), ['#fb9a3c', '#d9591c', '#8f2a10', '#c9a02a', '#ffe0b0']],
  [() => oak(-.7), ['#f0b54a', '#cf7d1e', '#8a420e', '#8c9330', '#ffebbd']],
];

// ── petals ────────────────────────────────────────────────────────────
/** One petal of cherry, its foot at 0,0 and its tip up with the small cut; `turn` rolls one side over. */
function petal(g: G, [pale, mid, deep]: [string, string, string], wide: number, cut: number, turn: number, seed: number): void {
  const d = new Path2D(), r = dice(seed), L = wide * .94, R = wide * 1.04;
  d.moveTo(0, 0); d.bezierCurveTo(-L * .5, -10, -L * 1.15, -34, -L * .86, -58); d.bezierCurveTo(-L * .7, -76, -L * .3, -84, -5, -82); d.quadraticCurveTo(-2, -80, 1, -82 + cut);
  d.quadraticCurveTo(4, -83, 9, -85); d.bezierCurveTo(R * .5, -84, R * .95, -72, R * .98, -52); d.bezierCurveTo(R * 1.05, -30, R * .42, -9, 0, 0); d.closePath();
  g.save(); g.clip(d);
  const body = g.createLinearGradient(0, 0, 0, -84);
  body.addColorStop(0, deep); body.addColorStop(.2, mid); body.addColorStop(.58, pale); body.addColorStop(1, mid);
  g.fillStyle = body; g.fillRect(-60, -90, 120, 95);
  g.lineCap = 'round';
  for (let i = 0; i < 9; i++) { const a = (i - 4) / 4; g.strokeStyle = deep; g.globalAlpha = .16; g.lineWidth = 1.1; line(g, [[0, -4], [a * wide * .62, -32], [a * wide * .8, -58 - r() * 12]]); }
  g.globalAlpha = 1;
  // hollow in the middle, light on the border
  spot(g, wide * .2, -38, wide * .8, deep, .16); spot(g, -wide * .5, -62, wide * .75, '#ffffff', .7);
  g.strokeStyle = deep; g.globalAlpha = .5; g.lineWidth = 1.8; g.stroke(d); g.globalAlpha = 1;
  if (turn) {                                                                                                     // the rolled side: its back, and the shadow it throws
    const fold = new Path2D(), x = wide * turn; fold.moveTo(0, 0); fold.bezierCurveTo(x * .3, -18, x * .25, -52, wide * .32, -90); fold.lineTo(70, -90); fold.lineTo(70, 0); fold.closePath();
    g.save(); g.shadowColor = 'rgba(150,30,80,.3)'; g.shadowBlur = 9; g.shadowOffsetX = -3;
    const back = g.createLinearGradient(wide * .1, 0, wide, 0); back.addColorStop(0, '#ffffff'); back.addColorStop(.3, pale); back.addColorStop(1, mid);
    g.fillStyle = back; g.fill(fold); g.restore();
  }
  g.restore();
}
type Pink = [string, string, string];
const PINKS: Pink[] = [['#ffe3ec', '#f9aec8', '#e8699a'], ['#ffeef4', '#fcc4d6', '#ee86ab'], ['#ffd3e1', '#f58fb3', '#d64a80'], ['#fff3f7', '#fbcfdd', '#f094b4']];
/** wide · cut · rolled side · squeezed · which pink */
const PETALS: [number, number, number, number, number][] = [[35, 11, 0, 1, 0], [32, 8, 1, 1, 1], [37, 13, 0, .9, 2], [30, 6, .8, .82, 0], [36, 10, 0, 1, 3], [33, 9, 1.1, .92, 2]];
function blossom(g: G): void {
  for (let i = 0; i < 5; i++) { g.save(); g.rotate(i * TAU / 5 + .2); g.scale(.56, .55); g.translate(0, -3); petal(g, PINKS[i % 2], 37, 11, 0, 31 + i); g.restore(); }
  spot(g, 0, 0, 13, '#d9487d', .7);
  for (let i = 0; i < 11; i++) { const a = i * TAU / 11, r = i % 2 ? 15 : 11, x = Math.cos(a) * r, y = Math.sin(a) * r; g.strokeStyle = '#fff'; g.lineWidth = 1; g.beginPath(); g.moveTo(0, 0); g.lineTo(x, y); g.stroke(); g.fillStyle = '#eda91c'; g.beginPath(); g.arc(x, y, 1.9, 0, TAU); g.fill(); }
}

/** The painters, one for each drawing; the sheet is 112 wide with 0,0 in its middle. */
export const FLORA: Record<'leaves' | 'petals', ((g: G) => void)[]> = {
  leaves: LEAVES.map(([shape, tint], i) => g => leaf(g, shape(), tint, 101 + i * 37)),
  petals: [...PETALS.map(([w, cut, turn, flat, pink], i) => (g: G) => { g.save(); g.rotate((i - 2) * .08); g.scale(flat, 1); g.translate(0, 42); petal(g, PINKS[pink], w, cut, turn, 7 + i * 13); g.restore(); }), blossom],
};

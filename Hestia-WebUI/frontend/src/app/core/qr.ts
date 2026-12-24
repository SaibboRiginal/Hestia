/**
 * A QR code of a short text (up to 106 bytes), drawn here: no library, nothing sent to a site that makes them.
 * Fixed shape, enough for an address or an authenticator link: version 5 (37×37), error correction L, one block, mask 0.
 */
const SIZE = 37, DATA = 108, CHECK = 26;

const EXP: number[] = [], LOG: number[] = [];
for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x > 255) x ^= 0x11d; }
const mul = (a: number, b: number) => (a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0);

function checkBytes(data: number[]): number[] {
  let gen = [1];
  for (let i = 0; i < CHECK; i++) {
    const next = [...gen, 0];
    gen.forEach((g, j) => { next[j + 1] ^= mul(g, EXP[i]); });
    gen = next;
  }
  const rest = [...data, ...new Array(CHECK).fill(0)];
  for (let i = 0; i < data.length; i++) {
    const f = rest[i];
    if (f) gen.forEach((g, j) => { rest[i + j] ^= mul(g, f); });
  }
  return rest.slice(data.length);
}

/** Rows of cells, true = dark; null when the text is too long. */
export function qrCells(text: string): boolean[][] | null {
  const bytes = [...new TextEncoder().encode(text)];
  if (bytes.length > 106) return null;
  let bits = '0100' + bytes.length.toString(2).padStart(8, '0') + bytes.map(b => b.toString(2).padStart(8, '0')).join('') + '0000';
  bits = bits.padEnd(Math.ceil(bits.length / 8) * 8, '0');
  const data = bits.match(/.{8}/g)!.map(b => parseInt(b, 2)).slice(0, DATA);
  for (let pad = 0xec; data.length < DATA; pad ^= 0xec ^ 0x11) data.push(pad);
  const stream = [...data, ...checkBytes(data)].map(b => b.toString(2).padStart(8, '0')).join('');

  const cells: (boolean | null)[][] = Array.from({ length: SIZE }, () => new Array(SIZE).fill(null));
  const put = (r: number, c: number, on: boolean) => { if (r >= 0 && c >= 0 && r < SIZE && c < SIZE) cells[r][c] = on; };
  const square = (r0: number, c0: number, half: number, light: number) => {
    for (let r = -half; r <= half; r++) for (let c = -half; c <= half; c++) put(r0 + r, c0 + c, Math.max(Math.abs(r), Math.abs(c)) !== light && Math.max(Math.abs(r), Math.abs(c)) !== 4);
  };
  for (let i = 0; i < SIZE; i++) { put(6, i, i % 2 === 0); put(i, 6, i % 2 === 0); }
  square(3, 3, 4, 2); square(3, SIZE - 4, 4, 2); square(SIZE - 4, 3, 4, 2);
  square(30, 30, 2, 1);
  // Format: level L, mask 0 (15 bits, already with their check and mask).
  const format = 0b111011111000100;
  for (let i = 0; i < 15; i++) {
    const on = ((format >> i) & 1) === 1;
    put(i < 6 ? i : i < 8 ? i + 1 : SIZE - 15 + i, 8, on);
    put(8, i < 8 ? SIZE - 1 - i : i < 9 ? 7 : 14 - i, on);
  }
  put(SIZE - 8, 8, true);

  let n = 0;
  for (let right = SIZE - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right--;
    for (let i = 0; i < SIZE; i++) for (const c of [right, right - 1]) {
      const r = up ? SIZE - 1 - i : i;
      if (cells[r][c] === null) cells[r][c] = (stream[n++] === '1') !== ((r + c) % 2 === 0);
    }
  }
  return cells as boolean[][];
}

/** The path of the dark cells, for an `<svg viewBox="-2 -2 41 41">`. */
export function qrPath(text: string): string {
  return (qrCells(text) || []).map((row, r) => row.map((on, c) => (on ? `M${c} ${r}h1v1h-1z` : '')).join('')).join('');
}

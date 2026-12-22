import { tr } from '../i18n';
/**
 * Hestia themes — the WHOLE UI reads these tokens (CSS custom properties).
 *
 * Add a theme: copy an entry, change values, give it a new `id`. Nothing else to touch:
 * ThemeService writes the tokens on <html> and every component updates.
 * Token meanings: see DESIGN-SYSTEM.md (§ Tokens).
 */
export type ThemeMode = 'light' | 'dark';

export interface ThemeDef {
  id: string;
  label: string;
  mode: ThemeMode;
  /** Same colours in the other mode (light ↔ dark): the quick flip keeps the family. */
  pair?: string;
  tokens: Record<string, string>;
}

/** Shared, non-color tokens (same for every theme unless a theme overrides them). */
export const BASE_TOKENS: Record<string, string> = {
  '--font-sans': "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
  // One typeface everywhere (2026-11-28, Marko: «still Claude elements»): no serif titles or serif chat.
  '--font-serif': "var(--font-sans)",
  '--font-mono': "'JetBrains Mono', 'Fira Code', ui-monospace, monospace",
  '--font-chat': "var(--font-sans)",
  '--radius-xs': '4px',
  '--radius-sm': '6px',
  '--radius-md': '10px',
  '--radius-lg': '14px',
  '--radius-xl': '20px',
  '--radius-full': '9999px',
  '--nav-width': '248px',
  '--nav-width-collapsed': '60px',
  '--chat-width': '760px',
  '--ease': 'cubic-bezier(0.2, 0, 0, 1)',
  '--dur-fast': '120ms',
  '--dur': '200ms',
};

// ── Theme from seeds ─────────────────────────────────────────────────────────
const rgbOf = (h: string) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const hexOf = (c: number[]) => '#' + c.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('');
/** a → b by t (0..1), as #rrggbb. */
export function mix(a: string, b: string, t: number): string {
  const A = rgbOf(a), B = rgbOf(b);
  return hexOf(A.map((v, i) => v + (B[i] - v) * t));
}
const rgba = (h: string, a: number) => `rgba(${rgbOf(h).join(', ')}, ${a})`;

/** WCAG contrast of two #rrggbb colours (1..21). */
export function contrast(a: string, b: string): number {
  const lum = (h: string) => rgbOf(h).map(v => v / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
    .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
  const [x, y] = [lum(a), lum(b)];
  return (Math.max(x, y) + .05) / (Math.min(x, y) + .05);
}

/** Accent tokens of a seasonal profile over a theme: the colour moves towards the text until links and chips read well
 *  on that theme, and the text on it is the lighter or darker one, whichever reads better (2026-12-22: the Christmas
 *  red was dark text on red buttons and dark red links in the night themes). */
export function accentTokens(accent: string, theme: ThemeDef): Record<string, string> {
  const t = theme.tokens, dark = theme.mode === 'dark';
  let a = accent;
  for (let i = 0; i < 20 && contrast(a, t['--surface']) < 5; i++) a = mix(a, dark ? '#ffffff' : '#000000', .06);
  const ink = mix(t['--bg'], '#000000', dark ? .18 : .85);
  return {
    '--accent': a,
    '--accent-hover': mix(a, dark ? '#ffffff' : '#000000', dark ? .12 : .14),
    '--accent-contrast': contrast('#ffffff', a) >= contrast(ink, a) ? '#ffffff' : ink,
    '--accent-soft': rgba(a, .14),
    '--focus-ring': rgba(a, dark ? .5 : .45),
  };
}

interface Seed { bg: string; surface: string; text: string; accent: string; chatSans?: boolean; }

/** Full token set from 4 colours, with the same steps as the Claude themes (semantic colours stay readable). */
function makeTheme(id: string, label: string, mode: ThemeMode, pair: string | undefined, s: Seed): ThemeDef {
  const base = THEMES_SEMANTIC[mode];
  const light = mode === 'light';
  const tokens: Record<string, string> = {
    ...base,
    '--bg': s.bg,
    '--bg-subtle': light ? mix(s.bg, s.text, .03) : mix(s.bg, '#000000', .18),
    '--surface': s.surface,
    '--surface-2': light ? mix(s.bg, s.text, .055) : mix(s.surface, s.text, .06),
    '--surface-3': light ? mix(s.bg, s.text, .09) : mix(s.surface, s.text, .12),
    '--border': mix(s.bg, s.text, light ? .10 : .12),
    '--border-strong': mix(s.bg, s.text, light ? .18 : .22),
    '--text': s.text,
    '--text-2': mix(s.text, s.bg, light ? .22 : .18),
    '--text-3': mix(s.text, s.bg, light ? .48 : .42),
    '--accent': s.accent,
    '--accent-hover': mix(s.accent, light ? '#000000' : '#ffffff', light ? .1 : .12),
    '--accent-contrast': light ? '#ffffff' : mix(s.bg, '#000000', .18),
    '--accent-soft': rgba(s.accent, light ? .12 : .16),
    '--focus-ring': rgba(s.accent, light ? .45 : .5),
    '--overlay': light ? rgba(s.text, .35) : 'rgba(0, 0, 0, 0.5)',
    '--user-bubble': light ? mix(s.bg, s.text, .055) : mix(s.surface, s.text, .06),
    '--user-bubble-text': s.text,
    '--cal-1': s.accent,
  };
  if (light) {
    tokens['--shadow-1'] = `0 1px 2px ${rgba(s.text, .06)}`;
    tokens['--shadow-2'] = `0 4px 14px ${rgba(s.text, .08)}`;
    tokens['--shadow-3'] = `0 12px 32px ${rgba(s.text, .14)}`;
  }
  if (s.chatSans) tokens['--font-chat'] = 'var(--font-sans)';
  return { id, label, mode, pair, tokens };
}

/** Aurora: second accent (logo fire, gradients) and sans titles. */
function aurora(t: ThemeDef, accent2: string): ThemeDef {
  t.tokens['--accent-2'] = accent2;
  t.tokens['--font-serif'] = 'var(--font-sans)';
  return t;
}

/** Semantic colours, shadows and calendar colours shared by the seed themes . */
const THEMES_SEMANTIC: Record<ThemeMode, Record<string, string>> = {
  light: {
    '--danger': '#b53b3b', '--danger-soft': 'rgba(181, 59, 59, 0.10)', '--success': '#3d7a4f', '--success-soft': 'rgba(61, 122, 79, 0.12)',
    '--warning': '#a86b12', '--warning-soft': 'rgba(168, 107, 18, 0.12)', '--info': '#3b6ea5', '--info-soft': 'rgba(59, 110, 165, 0.12)',
    '--cal-2': '#3b6ea5', '--cal-3': '#3d7a4f', '--cal-4': '#8a5aa8', '--cal-5': '#a86b12', '--cal-6': '#2f8a8a', '--cal-7': '#b5466e', '--cal-8': '#6b6a64',
  },
  dark: {
    '--danger': '#e06c6c', '--danger-soft': 'rgba(224, 108, 108, 0.14)', '--success': '#6fbf85', '--success-soft': 'rgba(111, 191, 133, 0.14)',
    '--warning': '#e0a84f', '--warning-soft': 'rgba(224, 168, 79, 0.14)', '--info': '#78a6dc', '--info-soft': 'rgba(120, 166, 220, 0.14)',
    '--shadow-1': '0 1px 2px rgba(0, 0, 0, 0.3)', '--shadow-2': '0 4px 14px rgba(0, 0, 0, 0.35)', '--shadow-3': '0 12px 32px rgba(0, 0, 0, 0.5)',
    '--cal-2': '#78a6dc', '--cal-3': '#6fbf85', '--cal-4': '#b58ad1', '--cal-5': '#e0a84f', '--cal-6': '#5fb8b8', '--cal-7': '#e07aa0', '--cal-8': '#a8a69f',
  },
};

export const THEMES: ThemeDef[] = [
  // Aurora (2026-11-27, default): teal with a blue second accent, sans titles; reads best with the Glass style.
  aurora(makeTheme('aurora-light', tr('Aurora'), 'light', 'aurora-dark', { bg: '#eef5f7', surface: '#ffffff', text: '#0e1f26', accent: '#0f8f84', chatSans: true }), '#3b6fe0'),
  aurora(makeTheme('aurora-dark', tr('Aurora night'), 'dark', 'aurora-light', { bg: '#0b161c', surface: '#122028', text: '#e2eef2', accent: '#2fc4b2', chatSans: true }), '#6c95f2'),
  {
    id: 'slate-dark',
    label: tr('Slate'),
    mode: 'dark',
    tokens: {
      '--bg': '#14171c',
      '--bg-subtle': '#101317',
      '--surface': '#1b1f26',
      '--surface-2': '#232831',
      '--surface-3': '#2c323c',
      '--border': '#2a3039',
      '--border-strong': '#3a414d',
      '--text': '#e7eaf0',
      '--text-2': '#bac1cc',
      '--text-3': '#808896',
      '--accent': '#5b9cf2',
      '--accent-hover': '#76aef5',
      '--accent-contrast': '#0e1116',
      '--accent-soft': 'rgba(91, 156, 242, 0.16)',
      '--danger': '#f07171', '--danger-soft': 'rgba(240, 113, 113, 0.14)',
      '--success': '#5fcf8c', '--success-soft': 'rgba(95, 207, 140, 0.14)',
      '--warning': '#e8b04f', '--warning-soft': 'rgba(232, 176, 79, 0.14)',
      '--info': '#5b9cf2', '--info-soft': 'rgba(91, 156, 242, 0.14)',
      '--focus-ring': 'rgba(91, 156, 242, 0.5)',
      '--overlay': 'rgba(0, 0, 0, 0.55)',
      '--shadow-1': '0 1px 2px rgba(0, 0, 0, 0.35)',
      '--shadow-2': '0 4px 14px rgba(0, 0, 0, 0.4)',
      '--shadow-3': '0 12px 32px rgba(0, 0, 0, 0.55)',
      '--user-bubble': '#232831',
      '--user-bubble-text': '#e7eaf0',
      '--font-chat': "var(--font-sans)",
      '--cal-1': '#5b9cf2', '--cal-2': '#e8b04f', '--cal-3': '#5fcf8c', '--cal-4': '#b58ad1',
      '--cal-5': '#f07171', '--cal-6': '#5fb8b8', '--cal-7': '#e07aa0', '--cal-8': '#9aa3b0',
    },
  },
  // Coloured families (2026-10-29): derived from 4 seeds each, see makeTheme() below.
  ...[
    makeTheme('ocean-light', tr('Ocean'), 'light', 'ocean-dark', { bg: '#f4f8fb', surface: '#ffffff', text: '#0f1c27', accent: '#1f7a9e' }),
    makeTheme('ocean-dark', tr('Ocean night'), 'dark', 'ocean-light', { bg: '#0f1a22', surface: '#16242e', text: '#e4eef4', accent: '#4fb3d9' }),
    makeTheme('forest-light', tr('alt::Forest'), 'light', 'forest-dark', { bg: '#f5f8f3', surface: '#ffffff', text: '#14201a', accent: '#2f7d4f' }),
    makeTheme('forest-dark', tr('Forest'), 'dark', 'forest-light', { bg: '#121a15', surface: '#19241d', text: '#e3ede6', accent: '#5fbf86' }),
    makeTheme('lavender-light', tr('Lavender'), 'light', 'lavender-dark', { bg: '#f8f6fc', surface: '#ffffff', text: '#1c1726', accent: '#7a55c7' }),
    makeTheme('lavender-dark', tr('Amethyst'), 'dark', 'lavender-light', { bg: '#17131f', surface: '#201a2b', text: '#ece6f6', accent: '#a98bf0' }),
    makeTheme('rose-light', tr('Powder'), 'light', 'rose-dark', { bg: '#fcf6f6', surface: '#ffffff', text: '#261517', accent: '#c0466b' }),
    makeTheme('rose-dark', tr('Wine'), 'dark', 'rose-light', { bg: '#1d1316', surface: '#281a1f', text: '#f5e8eb', accent: '#e57c9c' }),
    makeTheme('sand-light', tr('Sand'), 'light', 'ember-dark', { bg: '#fbf7ef', surface: '#fffdf8', text: '#231c10', accent: '#b7791f' }),
    makeTheme('ember-dark', tr('Ember'), 'dark', 'sand-light', { bg: '#1c1612', surface: '#261e18', text: '#f3ebe2', accent: '#f08a4b' }),
    makeTheme('midnight', tr('Midnight'), 'dark', undefined, { bg: '#0c0f1a', surface: '#141a2a', text: '#e6e9f2', accent: '#e3b04b', chatSans: true }),
  ],
];

export const DEFAULT_LIGHT = 'aurora-light';
export const DEFAULT_DARK = 'aurora-dark';


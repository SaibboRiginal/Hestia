import { tr } from './i18n';

/**
 * Why a call did not work, in words (Marko 2026-12-25: «try again in a minute» told of any fault hides the real one).
 * The modules say it themselves (`hestia_common/failures.py`: {detail, problem, retry}); here only what no module could
 * say: nobody answered, the part is off, it broke.
 */
export type Problem = 'off' | 'slow' | 'network' | 'broken' | 'limit' | 'key' | 'missing' | 'refused' | '';

interface Told { detail?: unknown; problem?: Problem }

/** The kind and the sentence the server already wrote, at whatever depth (the Hub wraps them in its own answer). */
function told(data: unknown): { problem: Problem; text: string } {
  let d = data as Told | null, problem: Problem = '';
  for (let i = 0; i < 4 && d && typeof d === 'object'; i++) {
    if (d.problem) problem = d.problem;
    if (typeof d.detail === 'string') return { problem, text: d.detail };
    d = d.detail as Told | null;
  }
  return { problem, text: '' };
}

/** Waiting helps: the page asks again by itself. */
export function comesBack(status: number, data?: unknown): boolean {
  return (status >= 502 && status <= 504) || (status >= 500 && (data as { retry?: boolean } | null)?.retry === true);
}

export function why(status: number, data?: unknown, fallback = ''): string {
  if (status === 0) return tr('{assistant} does not answer: check that this device is connected and that the computer is on.');
  const { problem, text } = told(data);
  // A sentence written for people: always for a «no» (4xx), for a fault only when the module says which one it is.
  if (text && !/^\d+$/.test(text) && (status < 500 || (problem && !/^(Service not registered|No available instance)/.test(text)))) return text;
  if (problem === 'slow' || status === 504) return tr('This part of {assistant} takes too long to answer: the computer is busy.');
  if (problem === 'off' || status === 502 || status === 503) return tr('This part of {assistant} is starting, or it stopped.');
  if (status === 401 || status === 403) return tr('Not allowed');
  if (status >= 500) return tr('Something broke while doing it: the reason is in the log of System health.');
  return fallback || tr('Not accepted, check what you wrote.');
}

/** The same for what a `catch` holds. */
export function whyNot(e: unknown, fallback = ''): string {
  const x = e as { status?: number; error?: unknown; message?: string } | null;
  if (typeof x?.status === 'number') return why(x.status, x.error, fallback);
  return fallback || tr('Something broke while doing it: the reason is in the log of System health.');
}

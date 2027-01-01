import { phoneApp } from './phone-app';

/** The safe address of home (https, docs/work/2027-01-01-everything-from-the-page §3.1): browsers give the microphone and
 *  keep pages offline only there. Hestia has it ready; a computer that already trusts it is taken there by itself. */
const TRIED = 'hestia_safe_tried';
const PAGE = '/secure';

/** This page on the safe address, or '' where there is none (outside home, an older Hestia). */
let asked: Promise<string> | undefined;
function safeBase(): Promise<string> {
  return asked ??= fetch('/api/webui/secure').then(r => r.json()).then((w: { ready?: boolean; port?: number }) =>
    w?.ready && w.port ? `https://${location.hostname}${w.port === 443 ? '' : ':' + w.port}` : '')
    .catch(() => { asked = undefined; return ''; });
}

/** True only when this browser trusts the safe address: otherwise it refuses the answer. */
async function trusted(base: string): Promise<boolean> {
  try { await fetch(base + '/health', { mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(2500) }); return true; }
  catch { return false; }
}

/** Takes this same page to the safe address when the browser trusts it; false = it stays here. */
export async function goSafe(): Promise<boolean> {
  if (window.isSecureContext || phoneApp) return false;
  const base = await safeBase();
  if (!base || !(await trusted(base))) return false;
  location.replace(base + location.pathname + location.search + location.hash);
  return true;
}

/** At the opening of the site, once per tab: who trusts the address never thinks about it again. */
export function goSafeOnce(): void {
  try {
    if (sessionStorage.getItem(TRIED)) return;
    sessionStorage.setItem(TRIED, '1');
  } catch { return; }          // no storage: it would be tried at every page
  void goSafe();
}

export const hasSafeAddress = async (): Promise<boolean> => !!(await safeBase());

/** The microphone. Where the browser refuses it only because the address is not safe, the page that solves it opens. */
export async function microphone(audio: MediaTrackConstraints | boolean = { echoCancellation: true, noiseSuppression: true, autoGainControl: true }): Promise<MediaStream> {
  if (!window.isSecureContext && !phoneApp && await hasSafeAddress()) {
    location.assign(`${PAGE}?back=${encodeURIComponent(location.pathname + location.search)}`);
    return new Promise<never>(() => undefined);      // this page is being left
  }
  return navigator.mediaDevices.getUserMedia({ audio });
}

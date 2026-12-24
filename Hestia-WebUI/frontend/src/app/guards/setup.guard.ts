import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { SetupApi } from '../features/setup/setup.api';

/** First visit after the install: the guided setup «Welcome» opens once per browser session until it is completed.
 *  Only when opening the WebUI itself (home): a link to a page (Downloads, Devices, opened from the setup in another
 *  tab) opens that page. Hestia not answering → straight in (the setup must never lock the app). */
export const setupGuard: CanActivateFn = async (_route, state) => {
  const router = inject(Router);
  const api = inject(SetupApi);
  const path = (state?.url || '/').split(/[?#]/)[0];
  if (path !== '/' && path !== '/today' && path !== '/home') return true;
  try {
    if (sessionStorage.getItem('hestia_setup_seen') || localStorage.getItem('hestia_setup_done')) return true;
    sessionStorage.setItem('hestia_setup_seen', '1');
  } catch {
    return true;
  }
  try {
    if (!(await api.state()).completed) return router.createUrlTree(['/setup']);
    try { localStorage.setItem('hestia_setup_done', '1'); } catch { /* asked again next time */ }   // the first page never waits for it again
    return true;
  } catch {
    return true;
  }
};

import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';
import { AuthService } from './auth.service';

/** The site itself refused (TokenAuthMiddleware): a module may answer 401 for reasons of its own, and that never sends
 *  the device out. */
const refused = (e: HttpErrorResponse) => e.status === 401 && (e.error?.access === 'refused' || typeof e.error === 'string' && e.error.includes('"access":"refused"'));

/** Adds X-Access-Token. Refused: another tab may have been recognised meanwhile, its secret is tried once; then /login. */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  const token = auth.getToken();
  if (token && !req.url.includes('/auth/login') && !req.url.includes('/auth/telegram')) {
    req = req.clone({ setHeaders: { 'X-Access-Token': token } });
  }
  return next(req).pipe(catchError((err: HttpErrorResponse) => {
    if (refused(err) && !req.url.includes('/auth/login') && !req.url.includes('/auth/telegram')) {
      const now = auth.fromOtherTab(token);
      if (now) return next(req.clone({ setHeaders: { 'X-Access-Token': now } }));
      auth.logout(false);
      router.navigate(['/login']);
    }
    return throwError(() => err);
  }));
};

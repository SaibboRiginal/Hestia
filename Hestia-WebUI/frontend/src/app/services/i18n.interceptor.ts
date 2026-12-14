import { HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { map } from 'rxjs';
import { localize } from '../core/i18n';

/** Every API answer reaches the page with its people texts in the owner's language: module manifests, pages,
 * widgets, cards and plugin data carry English source texts (docs/LANGUAGES.md), translated here once. */
export const i18nInterceptor: HttpInterceptorFn = (req, next) =>
  ALREADY_TRANSLATED.test(req.url) ? next(req) :
  next(req).pipe(map(event => (event instanceof HttpResponse && event.body && typeof event.body === 'object'
    ? event.clone({ body: localize(event.body) }) : event)));

/** Settings come already in the owner's language (Themis translates labels, help, groups and choices): translating
 * them again turned an Italian word that is also an English source into something else (the group «Account» became the word for a bank account). */
const ALREADY_TRANSLATED = /\/api\/webui\/central-settings\/items/;

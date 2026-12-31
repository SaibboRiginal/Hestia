import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { UI } from '../../ui';
import { phoneApp } from '../../core/phone-app';
import { Asked, DevicesService, deviceError } from '../../services/devices.service';
import { assistantName, tr, TrPipe } from '../../core/i18n';

@Component({
  selector: 'app-login-page',
  imports: [TrPipe, FormsModule, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="wrap">
      <form class="card hx-card" (ngSubmit)="submit()">
        <div class="logo">◈</div>
        <h1>{{ name }}</h1>
        @if (auth.deviceNeeded()) {
          @if (second()) {
            <p>{{ "Approved. One last step: the code of your authenticator app. On this device it is asked only now." | tr }}</p>
            <hx-field [error]="error()" [hint]="'Without the app, one of the recovery codes you saved' | tr">
              <input class="hx-input mono" name="code" [(ngModel)]="token" inputmode="numeric" autocomplete="one-time-code" autofocus [attr.aria-label]="'Code of your authenticator app' | tr" /></hx-field>
            <button hx-btn variant="primary" size="lg" block type="submit" [loading]="loading()" [disabled]="!token">{{ "Enter" | tr }}</button>
          } @else if (asked()) {
            <p>{{ "Is it you? Tap this number on Telegram, or answer on a device where you are already in:" | tr }}</p>
            <div class="number">{{ asked()!.number }}</div>
            <p class="sub wait"><hx-spinner [size]="16" /> {{ "I wait for your approval" | tr }}</p>
            @if (asked()!.codes !== false) { <details><summary>{{ "Try another way" | tr }}</summary>
              <hx-field [error]="error()" [hint]="'One of the recovery codes you saved' | tr">
                <input class="hx-input mono" name="code" [(ngModel)]="token" autocomplete="one-time-code" /></hx-field>
              <button hx-btn variant="primary" block type="submit" [loading]="loading()" [disabled]="!token">{{ "Enter" | tr }}</button></details> }
          } @else {
            <p>{{ "This device is not recognised yet." | tr }}</p>
            <hx-field [error]="error()" [label]="'Name of the device' | tr"><input class="hx-input" name="name" [(ngModel)]="deviceName" maxlength="60" /></hx-field>
            <button hx-btn variant="primary" size="lg" block type="submit" [loading]="loading()">{{ "Ask to enter" | tr }}</button>
          }
        } @else {
        <p class="sub">{{ "Enter the access token" | tr }}</p>
        <hx-secret name="token" [value]="token" (valueChange)="token = $event; error.set('')" [ariaLabel]="'Access token' | tr" [result]="error() ? 'bad' : ''" [note]="error()"
                   [hint]="'You get it with /webui_token on Telegram' | tr" />
        <button hx-btn variant="primary" size="lg" block type="submit" [loading]="loading()" [disabled]="!token">{{ "Enter" | tr }}</button>
        }
      </form>
    </div>`,
  styles: [`
    .wrap { height: 100vh; display: grid; place-items: center; padding: 16px; background: var(--backdrop, var(--bg)); }
    .card { width: 100%; max-width: 380px; padding: 32px 28px; display: flex; flex-direction: column; gap: 14px; text-align: center; }
    .logo { font-size: 34px; color: var(--accent); }
    h1 { font-family: var(--font-serif); font-weight: 500; font-size: 28px; }
    .sub { color: var(--text-3); font-size: 14px; margin-top: -8px; }
    hx-field { text-align: left; }
    .number { font: 700 48px/1.1 var(--font-mono); letter-spacing: 8px; }
    .wait { display: flex; gap: 8px; justify-content: center; align-items: center; margin: 0; }
    summary { cursor: pointer; font-size: 13.5px; color: var(--text-2); min-height: var(--tap, 0px); }
    details[open] { display: grid; gap: 10px; }
  `],
})
export class LoginPageComponent {
  /** The name the owner gave the assistant (the site calls itself that, docs/work/2026-11-17-client-names). */
  readonly name = assistantName();
  readonly auth = inject(AuthService);
  private devices = inject(DevicesService);
  private router = inject(Router);
  /** Where the guard was going (e.g. the OAuth consent card): same-origin paths only. */
  private next = (() => {
    const url = inject(ActivatedRoute).snapshot.queryParamMap.get('returnUrl') || '/';
    return url.startsWith('/') && !url.startsWith('//') ? url : '/';
  })();
  token = '';
  deviceName = this.devices.here().name;
  /** Kept in the browser: closing or reloading the page while it waits asks nothing again. */
  asked = signal<Asked | null>(LoginPageComponent.waiting());
  private static waiting(): Asked | null {
    try {
      const a = JSON.parse(localStorage.getItem('hestia_asked') || 'null');
      return a?.until > Date.now() ? a : null;
    } catch { return null; }
  }
  /** Said yes: with an authenticator linked its code is the second step. */
  second = signal(false);
  private wait(a: Asked | null) {
    this.second.set(false);
    this.asked.set(a);
    if (a) localStorage.setItem('hestia_asked', JSON.stringify({ ...a, until: Date.now() + a.expires_in * 1000 })); else localStorage.removeItem('hestia_asked');
  }
  private asking = false;
  loading = signal(false);
  error = signal('');

  constructor() {
    // From the home network no token is needed: go straight to the app.
    void this.auth.checkAccess().then(() => { if (this.auth.isAuthenticated()) this.router.navigateByUrl(this.next); });
    const timer = setInterval(() => void this.look(), 2500);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  /** What became of the request; with a recovery code it approves itself. */
  private async look(code = '') {
    const a = this.asked();
    if (!a || (this.asking && !code)) return;
    this.asking = true;
    try {
      const r = await this.devices.post<{ status: string; token: string; device_id: string }>(`ask/${a.request_id}`, { claim: a.claim, code });
      if (r.status === 'approved') { this.wait(null); this.auth.recognised(r.token, r.device_id); await this.router.navigateByUrl(this.next); }
      else if (r.status === 'code' && !this.second()) { this.token = ''; this.second.set(true); }   // empties: another field, the authenticator's code
      else if (r.status === 'refused') { this.wait(null); this.error.set(tr('The request was refused.')); }
    } catch (e: any) {
      if (e?.status === 404) this.wait(null);
      if (e?.status === 404 || code) this.error.set(deviceError(e));      // no answer now: it looks again by itself
    } finally { this.asking = false; }
  }

  private async askToEnter() {
    try {
      this.wait(await this.devices.post<Asked>('ask', { ...this.devices.here(), name: this.deviceName, was: this.auth.was,
        ...(phoneApp ? { client: 'app', key: await phoneApp.key() } : { client: 'site' }) }));
    } catch (e) { this.error.set(deviceError(e)); }
  }

  async submit() {
    this.loading.set(true);
    this.error.set('');
    if (this.auth.deviceNeeded()) {
      if (this.asked()) await this.look(this.token.trim()); else await this.askToEnter();
      this.loading.set(false);
      return;
    }
    const ok = await this.auth.login(this.token.trim());
    this.loading.set(false);
    if (ok) this.router.navigateByUrl(this.next);
    else this.error.set(ok === null ? tr('{assistant} does not answer: check that this device is connected and that the computer is on.') : tr('Invalid or expired token'));
  }
}

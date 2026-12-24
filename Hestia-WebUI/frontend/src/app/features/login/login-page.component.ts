import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { ButtonComponent, FieldComponent } from '../../ui';
import { assistantName, tr, TrPipe } from '../../core/i18n';

@Component({
  selector: 'app-login-page',
  imports: [TrPipe, FormsModule, ButtonComponent, FieldComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="wrap">
      <form class="card hx-card" (ngSubmit)="submit()">
        <div class="logo">◈</div>
        <h1>{{ name }}</h1>
        <p class="sub">{{ "Enter the access token" | tr }}</p>
        <hx-field [error]="error()"  [hint]="'You get it with /webui_token on Telegram' | tr">
          <input class="hx-input mono" name="token" [(ngModel)]="token" type="password" autocomplete="off"
                  autofocus />
        </hx-field>
        <button hx-btn variant="primary" size="lg" block type="submit" [loading]="loading()" [disabled]="!token">{{ "Enter" | tr }}</button>
      </form>
    </div>`,
  styles: [`
    .wrap { height: 100vh; display: grid; place-items: center; padding: 16px; background: var(--backdrop, var(--bg)); }
    .card { width: 100%; max-width: 380px; padding: 32px 28px; display: flex; flex-direction: column; gap: 14px; text-align: center; }
    .logo { font-size: 34px; color: var(--accent); }
    h1 { font-family: var(--font-serif); font-weight: 500; font-size: 28px; }
    .sub { color: var(--text-3); font-size: 14px; margin-top: -8px; }
    hx-field { text-align: left; }
  `],
})
export class LoginPageComponent {
  /** The name the owner gave the assistant (the site calls itself that, docs/work/2026-11-17-client-names). */
  readonly name = assistantName();
  private auth = inject(AuthService);
  private router = inject(Router);
  /** Where the guard was going (e.g. the OAuth consent card): same-origin paths only. */
  private next = (() => {
    const url = inject(ActivatedRoute).snapshot.queryParamMap.get('returnUrl') || '/';
    return url.startsWith('/') && !url.startsWith('//') ? url : '/';
  })();
  token = '';
  loading = signal(false);
  error = signal('');

  constructor() {
    // From the home network no token is needed: go straight to the app.
    void this.auth.checkAccess().then(local => { if (local) this.router.navigateByUrl(this.next); });
  }

  async submit() {
    this.loading.set(true);
    this.error.set('');
    const ok = await this.auth.login(this.token.trim());
    this.loading.set(false);
    if (ok) this.router.navigateByUrl(this.next);
    else this.error.set(ok === null ? tr('Not reachable at the moment') : tr('Invalid or expired token'));
  }
}

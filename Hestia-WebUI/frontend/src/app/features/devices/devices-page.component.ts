import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { UI, DialogService, ToastService } from '../../ui';
import { fmt } from '../../ui/date-utils';
import { assistantName, tr, TrPipe } from '../../core/i18n';
import { qrPath } from '../../core/qr';
import { AuthService } from '../../services/auth.service';
import { Device, DevicesService, DevicesState, WaitingDevice, deviceError } from '../../services/devices.service';

type Ask = { title: string; text: string; label: string; run: (code: string) => Promise<unknown>; done: string };

/**
 * «Devices and access»: who may enter, with what, from where; approve a new one, block a lost one, link the
 * authenticator app. The server decides everything (DevicesController); here only what the owner sees.
 */
@Component({
  selector: 'app-devices-page',
  imports: [TrPipe, FormsModule, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <hx-page-header [title]="'Devices and access' | tr" [subtitle]="'Who can open {assistant}, and from where' | tr"></hx-page-header>
    <div class="body">
      @if (state(); as s) {
        @for (w of s.waiting; track w.id) {
          <section class="hx-card new" role="alert">
            <div class="top"><hx-icon [name]="icon(w.kind)" [size]="22" tone="warning" /><div class="main"><b>{{ w.name || ('New device' | tr) }}</b>
              <span class="sub">{{ w.home ? ('It asks to enter, at home' | tr) : ('It asks to enter, from outside home' | tr) }}</span></div></div>
            <p>{{ "Do you see the same number on that device?" | tr }}</p>
            <div class="number">{{ w.number }}</div>
            @if (w.can_be.length) {
              <label class="which"><span>{{ "Which device is it?" | tr }}</span>
                <select class="hx-input" [ngModel]="same(w)" (ngModelChange)="picked[w.id] = $event">
                  <option value="">{{ "A new one" | tr }}</option>
                  @for (d of w.can_be; track d.id) { <option [value]="d.id">{{ d.blocked ? ('{0} (blocked: it can enter again)' | tr: d.name) : d.name }}</option> }
                </select></label>
            }
            <div class="acts"><button hx-btn variant="danger" (click)="refuse(w)">{{ "No, refuse" | tr }}</button>
              <button hx-btn variant="primary" icon="check" (click)="approve(w)">{{ "Yes, it is mine" | tr }}</button></div>
          </section>
        }

        @if (!s.closed) {
          <section class="hx-card new">
            <div class="top"><hx-icon name="unlock" [size]="22" tone="warning" /><div class="main"><b>{{ "At home anyone can open {assistant}" | tr }}</b>
              <span class="sub">{{ "Recognise this device: from then on, at home too, a new one enters only if you approve it, once." | tr }}</span></div></div>
            <div class="acts"><button hx-btn variant="primary" icon="check" [loading]="busy()" (click)="first()">{{ "Recognise this device" | tr }}</button></div>
          </section>
        }

        @if (s.devices.length) {
          <ul class="list">
            @for (d of sorted(); track d.id) {
              <li class="hx-card">
                <button class="top open" (click)="open.set(open() === d.id ? '' : d.id)" [attr.aria-expanded]="open() === d.id">
                  <hx-icon [name]="icon(d.kind)" [size]="22" [tone]="d.blocked ? 'danger' : 'accent'" />
                  <span class="main"><b>{{ d.name }}</b><span class="sub">{{ line(d) }}</span></span>
                  @if (d.blocked) { <hx-badge tone="danger">{{ "Blocked" | tr }}</hx-badge> }
                  @else if (d.id === s.me) { <hx-badge tone="accent">{{ "This device" | tr }}</hx-badge> }
                  @else if (now(d)) { <hx-badge tone="success">{{ "Connected" | tr }}</hx-badge> }
                </button>
                @if (open() === d.id) {
                  <div class="more">
                    <form class="name" (ngSubmit)="rename(d, name.value)"><input #name class="hx-input" [value]="d.name" maxlength="60" [attr.aria-label]="'Name of the device' | tr" />
                      <button hx-btn size="sm" variant="ghost" icon="edit" type="submit">{{ "Rename" | tr }}</button></form>
                    <span class="sub">{{ "Last times" | tr }}</span>
                    @for (v of d.visits; track v.at) {
                      <div class="visit"><hx-icon [name]="v.home ? 'home' : 'cloud'" [size]="15" tone="muted" /> {{ when(v.until) }} · {{ v.home ? ('at home' | tr) : ('from outside home' | tr) }}</div>
                    }
                    <div class="acts">
                      @if (d.blocked) { <button hx-btn size="sm" icon="unlock" (click)="unblock(d)">{{ "Let it in again" | tr }}</button> }
                      @if (s.me && twins(d).length) { <button hx-btn size="sm" variant="ghost" icon="link" (click)="join(d)">{{ "It is one already in the list" | tr }}</button> }
                      @if (d.id !== s.me) {
                        @if (!d.blocked) { <button hx-btn size="sm" variant="danger" icon="lock" (click)="lost(d)">{{ "I lost it: block" | tr }}</button> }
                        <button hx-btn size="sm" variant="ghost" icon="trash" (click)="remove(d)">{{ "Remove" | tr }}</button>
                      }
                    </div>
                  </div>
                }
              </li>
            }
            <li class="hx-card"><div class="top"><hx-icon name="send" [size]="22" [tone]="s.telegram_stopped ? 'danger' : 'info'" />
              <span class="main"><b>Telegram</b><span class="sub">{{ s.telegram_stopped ? ('Stopped: it takes no commands and receives nothing' | tr) : ('Your account: it answers only to you' | tr) }}</span></span>
              @if (s.telegram_stopped) { <button hx-btn size="sm" icon="unlock" (click)="resume()">{{ "Let it in again" | tr }}</button> }</div></li>
          </ul>

          @if (s.me && s.devices.length > 1) {
            <button hx-btn variant="ghost" icon="lock" class="all" (click)="blockOthers()">{{ "Block every device but this one" | tr }}</button>
          }

          <section class="hx-card auth">
            <div class="top"><hx-icon name="lock" [size]="22" [tone]="s.authenticator ? 'success' : 'warning'" /><div class="main"><b>{{ "Authenticator app" | tr }}</b>
              <span class="sub">{{ s.authenticator ? codesLeft(s.recovery_left)
                : ('A six-digit code (Google Authenticator, Microsoft Authenticator or another) for whoever enters from outside home. Free.' | tr) }}</span></div>
              @if (!link()) { <button hx-btn size="sm" [variant]="s.authenticator ? 'ghost' : 'primary'" (click)="startLink()">{{ s.authenticator ? ('Change it' | tr) : ('Link it' | tr) }}</button> }</div>
            @if (link(); as l) {
              <div class="linking">
                <svg viewBox="-2 -2 41 41" role="img" [attr.aria-label]="'Code to scan' | tr"><rect x="-2" y="-2" width="41" height="41" fill="#fff" /><path [attr.d]="l.path" fill="#000" /></svg>
                <div class="steps"><p>{{ "Open the authenticator app and scan the code. On this same phone, touch the button instead." | tr }}</p>
                  <a hx-btn size="sm" [href]="l.uri">{{ "Open the authenticator" | tr }}</a>
                  <p class="sub">{{ "Or write this key by hand:" | tr }} <code>{{ l.secret }}</code></p>
                  <form (ngSubmit)="confirmLink()"><input class="hx-input mono" name="code" [(ngModel)]="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" [attr.aria-label]="'Six-digit code' | tr" [placeholder]="'Six-digit code' | tr" />
                    <button hx-btn variant="primary" type="submit" [disabled]="code.length !== 6" [loading]="busy()">{{ "Link it" | tr }}</button></form></div>
              </div>
            }
          </section>
        }
      } @else if (error()) {
        <hx-empty icon="offline" [title]="'I can\\'t read the devices' | tr">{{ error() }}</hx-empty>
      } @else { <div class="center"><hx-spinner /></div> }
    </div>

    <hx-modal [open]="!!ask()" [title]="ask()?.title || ''" size="sm" (closed)="ask.set(null)">
      <form id="ask-code" class="ask" (ngSubmit)="answer()"><p>{{ ask()?.text }}</p>
        <input class="hx-input mono" name="code" [(ngModel)]="code" autocomplete="one-time-code" [attr.aria-label]="'Code' | tr" [placeholder]="'Code' | tr" />
        @if (askError()) { <p class="bad" role="alert">{{ askError() }}</p> }</form>
      <button footer hx-btn variant="primary" type="submit" form="ask-code" [disabled]="!code" [loading]="busy()">{{ ask()?.label }}</button>
    </hx-modal>
    <hx-modal [open]="!!recovery().length" [title]="'Recovery codes' | tr" size="sm" (closed)="recovery.set([])">
      <p>{{ "Write them down or print them, away from the phone. Each one lets you in once if you lose the authenticator. They are not shown again." | tr }}</p>
      <div class="codes">@for (c of recovery(); track c) { <code>{{ c }}</code> }</div>
      <button footer hx-btn variant="primary" (click)="recovery.set([])">{{ "I saved them" | tr }}</button>
    </hx-modal>`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .body { flex: 1; overflow: auto; padding: 18px 24px 32px; display: flex; flex-direction: column; gap: 12px; }
    .body > * { max-width: 760px; width: 100%; flex-shrink: 0; } .center { display: grid; place-items: center; padding: 40px; }
    .list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
    .top { display: flex; align-items: center; gap: 12px; padding: 14px; } .main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
    .open { width: 100%; background: none; border: 0; color: inherit; font: inherit; text-align: left; cursor: pointer; min-height: var(--tap, 0px); }
    b { font-weight: 600; font-size: 14.5px; } .sub { font-size: 13px; color: var(--text-3); }
    .more { padding: 0 14px 14px 48px; display: flex; flex-direction: column; gap: 6px; } .name { display: flex; gap: 8px; max-width: 420px; } .visit { display: flex; gap: 7px; align-items: center; font-size: 13px; color: var(--text-2); }
    .acts { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 6px; } .new .acts { padding: 0 14px 14px; justify-content: flex-end; }
    .which { display: flex; gap: 10px; align-items: center; justify-content: center; flex-wrap: wrap; padding: 4px 14px 0; font-size: 13.5px; color: var(--text-2); } .which select { width: auto; max-width: 100%; }
    .new { border-color: var(--warning); } .new p { padding: 0 14px; text-align: center; color: var(--text-2); }
    .number { font: 700 44px/1.2 var(--font-mono); letter-spacing: 8px; text-align: center; } .all { align-self: flex-start; width: auto; }
    .linking { display: flex; gap: 18px; padding: 0 14px 16px; flex-wrap: wrap; } .linking svg { width: 190px; border-radius: var(--radius-md); }
    .steps { flex: 1; min-width: 230px; display: flex; flex-direction: column; gap: 10px; align-items: flex-start; font-size: 13.5px; } .steps form { display: flex; gap: 8px; } code { font-family: var(--font-mono); overflow-wrap: anywhere; }
    .ask { display: flex; flex-direction: column; gap: 12px; } .bad { color: var(--danger); font-size: 13px; }
    .codes { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 14px; } .codes code { background: var(--surface-2); padding: 8px; border-radius: var(--radius-sm); text-align: center; }
    @media (max-width: 720px) { .body { padding: 14px 12px 28px; } .more { padding-left: 14px; } .linking { justify-content: center; } }
  `],
})
export class DevicesPageComponent {
  private api = inject(DevicesService);
  private auth = inject(AuthService);
  private dialogs = inject(DialogService);
  private toasts = inject(ToastService);
  state = signal<DevicesState | null>(null);
  error = signal('');
  busy = signal(false);
  open = signal('');
  link = signal<{ secret: string; uri: string; path: string } | null>(null);
  recovery = signal<string[]>([]);
  ask = signal<Ask | null>(null);
  askError = signal('');
  code = '';
  sorted = computed(() => {
    const s = this.state();
    const last = (d: Device) => d.visits[0]?.until || d.created_at;
    return [...(s?.devices || [])].sort((a, b) => +(b.id === s!.me) - +(a.id === s!.me) || last(b).localeCompare(last(a)));
  });

  constructor() {
    void this.load();
    const timer = setInterval(() => { if (!document.hidden) void this.load(); }, 4000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  async load() {
    try { this.state.set(await this.api.state()); this.error.set(''); }
    catch (e) { if (!this.state()) this.error.set(deviceError(e)); }
  }

  icon(kind: string) { return kind === 'phone' ? 'phone' : kind === 'tablet' ? 'tablet' : 'laptop'; }
  now(d: Device) { return !!d.visits[0] && Date.now() - Date.parse(d.visits[0].until) < 5 * 60000; }
  when(at: string) { return fmt.dateTime(new Date(at)); }
  codesLeft(n: number) { return tr('Linked. Recovery codes left: {0}', n); }
  line(d: Device) {
    const v = d.visits[0];
    const client = d.client === 'app' ? tr('App') : tr('Web site');
    if (!v) return client;
    return [client, v.home ? tr('at home') : tr('from outside home'), this.now(d) ? tr('now') : this.when(v.until)].join(' · ');
  }

  /** Runs, says how it went, reads the list again. */
  private async act(run: () => Promise<unknown>, done = '') {
    this.busy.set(true);
    try { await run(); if (done) this.toasts.success(done); await this.load(); return true; }
    catch (e) { this.toasts.error(deviceError(e)); return false; }
    finally { this.busy.set(false); }
  }

  first() {
    return this.act(async () => {
      const me = this.api.here();
      const made = await this.api.post<{ token: string }>('first', me);
      this.auth.recognised(made.token);
    }, tr('Done: this device is recognised.'));
  }

  private withCode(title: string, label: string, done: string, run: (code: string) => Promise<unknown>) {
    this.code = '';
    this.askError.set('');
    this.ask.set({ title, label, done, run, text: tr('Write the code of your authenticator app, or a recovery code.') });
  }
  async answer() {
    const a = this.ask();
    if (!a || !this.code) return;
    this.busy.set(true);
    try { await a.run(this.code); this.ask.set(null); if (a.done) this.toasts.success(a.done); await this.load(); }
    catch (e) { this.askError.set(deviceError(e)); }
    finally { this.busy.set(false); this.code = ''; }
  }

  approve(w: WaitingDevice) {
    const run = async (code = '') => {
      // The first approval closes the house: this device enters first, or it would find itself outside.
      if (!this.state()?.closed) this.auth.recognised((await this.api.post<{ token: string }>('first', this.api.here())).token);
      return this.api.post(`waiting/${w.id}/approve`, { code, same: this.same(w) });
    };
    if (!w.needs_code) return void this.act(run, tr('Approved: it can enter.'));
    this.withCode(tr('Approve the device'), tr('Approve'), tr('Approved: it can enter.'), run);
  }
  /** What the owner picked; before that the device it says it was, or at home the one with its same name. */
  picked: Record<string, string> = {};
  same(w: WaitingDevice) { return this.picked[w.id] ?? (w.can_be.find(d => d.id === w.was) || w.home && w.can_be.find(d => d.name === w.name) || null)?.id ?? ''; }
  /** The other lines that may be this same computer or phone. */
  twins(d: Device) { return d.blocked || d.app ? [] : (this.state()?.devices || []).filter(o => o.id !== d.id && o.kind === d.kind && !o.blocked); }
  async join(d: Device) {
    const into = await this.dialogs.choose(tr('Which one is «{0}»?', d.name), tr('They become one line. Nobody has to ask to enter again.'),
      this.twins(d).map(o => ({ value: o.id, label: o.name })));
    if (into) await this.act(() => this.api.post(`${d.id}/join`, { with: into }), tr('Done: it is one device now.'));
  }
  refuse(w: WaitingDevice) { return this.act(() => this.api.post(`waiting/${w.id}/refuse`), tr('Refused.')); }

  rename(d: Device, name: string) {
    if (name.trim() && name.trim() !== d.name) return this.act(() => this.api.rename(d.id, name.trim()), tr('Saved'));
    return undefined;
  }

  async lost(d: Device) {
    const how = await this.dialogs.choose(tr('Block «{0}»?', d.name),
      tr('It stops entering at once. Its offline copy is erased when it goes online again.'), [
        { value: 'all', label: tr('Block it, stop Telegram and close the way from outside'), variant: 'danger' },
        { value: 'one', label: tr('Block only this device') }]);
    if (how) await this.block(d.id, { telegram: how === 'all', tunnel: how === 'all', others: false });
  }
  async blockOthers() {
    if (await this.dialogs.confirm(tr('Block every device but this one?'), this.state()?.authenticator ? tr('To let them in again you need the code of your authenticator app.')
      : tr('You can let them in again only from this device.'), tr('Block them'), true))
      await this.block('others', { telegram: false, tunnel: false, others: true });
  }
  private block(id: string, body: object) {
    return this.act(async () => {
      const r = await this.api.post<{ telegram: boolean; tunnel: boolean }>(`${id}/block`, body);
      const left = [!r.telegram && 'Telegram', !r.tunnel && tr('the way from outside')].filter(Boolean).join(', ');
      if (left) this.toasts.error(tr('Blocked, but I could not stop: {0}. Try again.', left)); else this.toasts.success(tr('Blocked.'));
    });
  }
  unblock(d: Device) {
    if (!this.state()?.authenticator) return void this.act(() => this.api.post(`${d.id}/unblock`), tr('It can enter again.'));
    this.withCode(tr('Let «{0}» in again', d.name), tr('Let it in again'), tr('It can enter again.'), code => this.api.post(`${d.id}/unblock`, { code }));
  }
  resume() {
    if (!this.state()?.authenticator) return void this.act(() => this.api.post('telegram/resume'), tr('Telegram works again.'));
    this.withCode(tr('Let Telegram in again'), tr('Let it in again'), tr('Telegram works again.'), code => this.api.post('telegram/resume', { code }));
  }
  async remove(d: Device) {
    if (await this.dialogs.confirm(tr('Remove «{0}»?', d.name), tr('To enter again it will have to ask, as a new device.'), tr('Remove'), true)) await this.act(() => this.api.remove(d.id));
  }

  startLink() {
    const start = async (code = '') => {
      const r = await this.api.post<{ secret: string; uri: string }>('authenticator', { code });
      // In the authenticator's list it has the name the owner gave the assistant.
      const uri = r.uri.replaceAll('Hestia', encodeURIComponent(assistantName().slice(0, 12)));
      this.link.set({ secret: r.secret, uri, path: qrPath(uri) });
      this.code = '';
    };
    if (this.state()?.authenticator) this.withCode(tr('Change the authenticator'), tr('Go on'), '', start); else void this.act(() => start());
  }
  async confirmLink() {
    await this.act(async () => {
      const r = await this.api.post<{ recovery: string[] }>('authenticator/confirm', { code: this.code });
      this.link.set(null);
      this.recovery.set(r.recovery);
    });
    this.code = '';
  }
}

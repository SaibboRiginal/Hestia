import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { goSafe, hasSafeAddress } from '../../core/secure-address';
import { tr, TrPipe } from '../../core/i18n';
import { UI } from '../../ui';

type System = 'windows' | 'apple' | 'phone' | 'other';

/** «Safe address»: one file and one Yes, then this same page moves by itself to https
 *  (docs/work/2027-01-01-everything-from-the-page §3.1). On a phone the app is already safe. */
@Component({
  selector: 'app-secure-page',
  imports: [TrPipe, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main>
      @if (state() === 'safe') {
        <span class="mark good"><hx-icon name="lock" [size]="34" tone="success" /></span>
        <h1>{{ "Done, the address is safe" | tr }}</h1>
        <p>{{ "The microphone works here, and the pages you open stay on this device also without network." | tr }}</p>
        @if (heard()) { <p class="said" role="status">{{ heard() }}</p> }
        <div class="acts">
          <button hx-btn [variant]="back ? 'secondary' : 'primary'" size="lg" icon="mic" [loading]="busy()" (click)="tryMic()">{{ "Try the microphone" | tr }}</button>
          <a hx-btn [variant]="back ? 'primary' : 'secondary'" size="lg" [href]="back || '/'">{{ back ? ('Back to where you were' | tr) : ('Open {assistant}' | tr) }}</a>
        </div>
      } @else if (state() === 'none') {
        <span class="mark"><hx-icon name="offline" [size]="34" tone="warning" /></span>
        <h1>{{ "There is no safe address here" | tr }}</h1>
        <p>{{ "{assistant} has it only on the network of your home. If you are at home, update {assistant} and try again." | tr }}</p>
        <div class="acts"><a hx-btn size="lg" [href]="back || '/'">{{ "Back to where you were" | tr }}</a></div>
      } @else if (state() === 'ask') {
        <span class="mark"><hx-icon name="mic" [size]="34" tone="accent" /></span>
        @if (system === 'phone') {
          <h1>{{ "On the phone, talk to me from the app" | tr }}</h1>
          <p>{{ "The browser gives the microphone only to safe addresses, and the app is one. It opens also outside home and without network." | tr }}</p>
          <div class="acts"><a hx-btn variant="primary" size="lg" icon="phone" href="/connect">{{ "Open the app" | tr }}</a></div>
        } @else {
          <h1>{{ "To talk to me from here one Yes is needed" | tr }}</h1>
          <p>{{ "The browser gives the microphone only to safe addresses. Mine is ready: this computer only has to trust it, once." | tr }}</p>
          <ol>
            @for (s of steps; track s.title; let i = $index) {
              <li class="hx-card"><span class="n">{{ i + 1 }}</span><span class="main"><b>{{ s.title }}</b><span>{{ s.text }}</span></span></li>
            }
          </ol>
          <div class="acts"><a hx-btn variant="primary" size="lg" icon="download" [href]="file" download (click)="waiting.set(true)">{{ "Download the file" | tr }}</a></div>
          @if (waiting()) {
            <p class="wait" role="status"><hx-spinner [size]="16" /> {{ "I'm waiting for your Yes: then this page moves by itself. If it does not, close the browser and open it again." | tr }}</p>
          }
        }
        <a class="later" [href]="back || '/'">{{ "Later" | tr }}</a>
      } @else { <hx-spinner /> }
    </main>`,
  styles: [`
    :host { display: grid; min-height: 100dvh; background: var(--backdrop, var(--bg)); overflow: auto; }
    main { width: min(620px, 100%); margin: auto; padding: 28px 20px; display: flex; flex-direction: column; align-items: center; gap: 16px; text-align: center; }
    .mark { width: 76px; height: 76px; border-radius: 50%; display: grid; place-items: center; background: var(--accent-soft); } .good { background: var(--success-soft); }
    h1 { font-size: 26px; font-weight: 600; letter-spacing: -.3px; text-wrap: balance; } p { color: var(--text-2); max-width: 520px; text-wrap: pretty; }
    ol { list-style: none; margin: 4px 0; padding: 0; width: 100%; display: flex; flex-direction: column; gap: 9px; text-align: left; }
    li { display: flex; gap: 14px; align-items: center; padding: 13px 16px; } .main { display: flex; flex-direction: column; gap: 2px; } b { font-weight: 600; } .main span { font-size: 13.5px; color: var(--text-3); }
    .n { width: 30px; height: 30px; flex: none; border-radius: 50%; display: grid; place-items: center; font-weight: 600; color: var(--accent); background: var(--accent-soft); }
    .acts { display: flex; gap: 10px; flex-wrap: wrap; justify-content: center; }
    .wait { display: flex; gap: 10px; align-items: center; font-size: 13.5px; text-align: left; } .later { color: var(--text-3); font-size: 14px; } .said { color: var(--success); font-weight: 600; }
  `],
})
export class SecurePageComponent {
  readonly state = signal<'look' | 'ask' | 'safe' | 'none'>('look');
  readonly waiting = signal(false);
  readonly busy = signal(false);
  readonly heard = signal('');
  /** Same-origin paths only. */
  readonly back = (() => {
    const to = inject(ActivatedRoute).snapshot.queryParamMap.get('back') || '';
    return to.startsWith('/') && !/^\/[\\/]/.test(to) ? to : '';
  })();
  readonly system = systemOf(navigator.userAgent);
  readonly file = `/api/webui/secure/file?system=${this.system}`;
  readonly steps = STEPS[this.system] ?? [];

  constructor() {
    let open = true;
    inject(DestroyRef).onDestroy(() => { open = false; });
    void (async () => {
      if (window.isSecureContext) { this.state.set('safe'); return; }
      if (!(await hasSafeAddress())) { this.state.set('none'); return; }
      while (open && !(await goSafe())) {
        this.state.set('ask');
        await new Promise(r => setTimeout(r, document.hidden ? 4000 : 2000));
      }
    })();
  }

  async tryMic(): Promise<void> {
    this.busy.set(true);
    try {
      (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach(t => t.stop());
      this.heard.set(tr('The microphone works.'));
    } catch { this.heard.set(tr('The browser does not give me the microphone: allow it from the lock beside the address.')); }
    this.busy.set(false);
  }
}

function systemOf(agent: string): System {
  if (/Android|iPhone|iPad/i.test(agent)) return 'phone';
  return /Windows/i.test(agent) ? 'windows' : /Macintosh/i.test(agent) ? 'apple' : 'other';
}

const STEPS: Partial<Record<System, { title: string; text: string }[]>> = {
  windows: [
    { title: tr('Download the file and open it with two clicks'), text: tr('If the browser asks, choose «Keep»; if Windows asks, «Run».') },
    { title: tr('Press Yes in the window of Windows'), text: tr('It says that this computer trusts the address of your {assistant}. Only once.') },
  ],
  apple: [
    { title: tr('Download the file and open it'), text: tr('The Mac says that a profile has arrived.') },
    { title: tr('In System Settings open the profile and install it'), text: tr('You find it by searching «Profiles».') },
  ],
  other: [
    { title: tr('Download the file'), text: tr('It is the certificate of your {assistant}.') },
    { title: tr('Add it to the browser'), text: tr('In its settings search «certificates», then import it among the authorities and trust it for web sites.') },
  ],
};

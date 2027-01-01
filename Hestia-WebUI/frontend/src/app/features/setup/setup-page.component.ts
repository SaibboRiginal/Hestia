import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { ArrivingComponent } from '../../layout/arriving.component';
import { FormsModule } from '@angular/forms';
import { marked } from 'marked';
import { Router, RouterLink } from '@angular/router';
import { UI } from '../../ui';
import { ConnectionsComponent } from '../connections/connections.component';
import { PluginOutletComponent } from '../plugins/plugin-outlet.component';
import { PluginsService } from '../plugins/plugins.service';
import { AssistantTextComponent } from '../chat/assistant-text.component';
import { DEFAULT_ASSISTANT, IdentityService } from '../../services/identity.service';
import { Download, SetupApi, SetupState, TunnelState, setupError } from './setup.api';
import { tr, TrPipe } from '../../core/i18n';
import { copyText } from '../../core/clipboard';
import { canRetry, downloadLine } from '../../core/progress';
import { whyNot } from '../../core/why';

type Screen = 'welcome' | 'who' | 'models' | 'brain' | 'listen' | 'voice' | 'telegram' | 'backup' | 'external_ais' | 'away' | 'ready';
const SCREEN_KEY = 'hestia_setup_screen';
/** The steps list (from the bar on top): one line per screen. */
const TITLES: Record<Screen, string> = {
  welcome: tr('Start'), who: tr('You and me'), models: tr('Models'), brain: tr('Models ready'), listen: tr('Listening'),
  voice: tr('Voice'), telegram: 'Telegram', backup: tr('Backup'), external_ais: tr('Calendar and Garmin'), away: tr('Outside home'), ready: tr('End'),
};
/** No address after this long: say so instead of a spinner forever. */
const TUNNEL_PATIENCE_MS = 90_000;

function stored(key: string): string {
  try { return localStorage.getItem(key) || ''; } catch { return ''; }
}
function store(key: string, value: string): void {
  try { localStorage.setItem(key, value); } catch { /* private window: resume falls back to the first open step */ }
}

/**
 * Guided setup «Welcome» (docs/work/2026-10-30-one-click-setup §4.2, layout of round 7): full screen, one column, one
 * question per screen with the buttons always at the bottom; on top the step («3/11 Memory») opens the list of the
 * steps and the downloads. The recommended answer is preselected, «Later» on the optional ones. Every answer is
 * saved at once (server side), and the screen is remembered, so closing the browser resumes where it was. Secrets go
 * to Hephaestus and never come back. The models are chosen on the page Models itself (Oracle's plugin), the same
 * one of the settings: every change is saved there at once.
 */
@Component({
  selector: 'app-setup-page',
  imports: [TrPipe, ArrivingComponent, ...UI, FormsModule, RouterLink, ConnectionsComponent, PluginOutletComponent, AssistantTextComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header class="bar">
      <span class="brand"><hx-icon name="sparkle" [size]="18" tone="accent" /> {{ identity.assistant() }}</span>
      @if (state()) {
        <button type="button" class="pill" [class.on]="panel()" (click)="panel.set(!panel())" [attr.aria-expanded]="panel()"  [attr.aria-label]="'Steps and downloads' | tr">
          <span class="pn">{{ index() + 1 }}/{{ screens().length }}</span> {{ title(screen()) }}
          @if (activeDownloads()) { <span class="dlc"><hx-icon name="download" [size]="13" /> {{ activeDownloads() }}</span> }
          <hx-icon [name]="panel() ? 'chevron-up' : 'chevron-down'" [size]="14" tone="muted" />
        </button>
      }
      <span class="sp"></span>
      <a class="out" routerLink="/today" (click)="leave()">{{ "I finish after" | tr }}</a>
    </header>
    <div class="progress" aria-hidden="true"><span [style.width.%]="100 * (index() + 1) / screens().length"></span></div>

    @if (panel() && state()) {
      <div class="scrim" (click)="panel.set(false)"></div>
      <aside class="drop"  [attr.aria-label]="'Steps and downloads' | tr">
        <ol class="steps-nav">
          @for (s of screens(); track s; let i = $index) {
            <li>
              <button type="button" [class.cur]="s === screen()" [disabled]="!canJump(s)" (click)="jump(s)">
                <hx-icon [name]="stepIcon(s)" [size]="16" [tone]="stepTone(s)" />
                <span><b>{{ title(s) }}</b>@if (stepNote(s); as n) { <small>{{ n }}</small> }</span>
              </button>
            </li>
          }
        </ol>
        @if (downloads().length) {
          <div class="dlh"><hx-icon name="download" [size]="15" tone="muted" /> {{ "alt::Download" | tr }} <small>{{ "run on their own" | tr }}</small></div>
          <ul class="dl">
            @for (d of downloads(); track (d.module || '') + d.id) {
              <li>
                <hx-icon [name]="d.state === 'done' ? 'check-circle' : d.state === 'error' ? 'alert' : 'download'" [size]="16"
                         [tone]="d.state === 'done' ? 'success' : d.state === 'error' ? 'danger' : 'info'" />
                <span><b>{{ d.what }}</b><small>{{ downloadText(d) }}</small>
                  @if (canRetry(d) && d.module) { <button hx-btn size="sm" icon="refresh" (click)="retryDownload(d)">{{ "Try again" | tr }}</button> }
                  @if (d.state === 'running' && d.size) { <span class="meter"><span [style.width.%]="100 * d.done / d.size"></span></span> }
                </span>
              </li>
            }
          </ul>
          <a class="more" href="/download" target="_blank" rel="noopener">{{ "Downloads page" | tr }} <hx-icon name="external" [size]="13" /></a>
        }
      </aside>
    }

    <main class="scroll">
      <hx-arriving />
      <div class="col" [class.wide]="screen() === 'models'">
        @if (!state()) {
          <div class="center">
            @if (loadError()) {
              <hx-icon name="offline" [size]="28" tone="warning" />
              <p>{{ loadError() }}</p>
              <button hx-btn variant="primary" icon="refresh" (click)="load()">{{ "Try again" | tr }}</button>
            } @else { <hx-spinner /> }
          </div>
        } @else {
          @switch (screen()) {
            @case ('welcome') {
              <div class="hero">
                <span class="mark"><hx-icon name="sparkle" [size]="26" tone="accent" /></span>
                <h1>{{ "Hi, I'm" | tr }} {{ identity.assistant() }}</h1>
                <p class="lead">{{ "I'll set everything up in a few steps. Every answer is saved right away: you can close and resume whenever you want." | tr }}</p>
                <p class="fact top"><hx-icon name="host" [size]="16" tone="muted" /><span>{{ hardwareText() }}</span></p>
              </div>
            }

            @case ('who') {
              <h1>{{ "What's your name?" | tr }}</h1>
              <p class="lead">{{ "So I know who you are and what to call you. You can also give me another name." | tr }}</p>
              <hx-field  [label]="'Your name' | tr">
                <input class="hx-input" autocomplete="given-name" maxlength="40" [(ngModel)]="ownerName" />
              </hx-field>
              <hx-field  [label]="'What you want me to call you' | tr"  [hint]="'A nickname or short name. Empty = your name.' | tr">
                <input class="hx-input" autocomplete="nickname" maxlength="40" [(ngModel)]="ownerCall" />
              </hx-field>
              <hx-field  [label]="'My name' | tr">
                <input class="hx-input" autocomplete="off" maxlength="40" [(ngModel)]="assistantName" />
              </hx-field>
              <hx-field  [label]="'I am' | tr">
                <hx-segmented [options]="genderOptions" [value]="assistantGender()" (changed)="assistantGender.set($event)" />
              </hx-field>
              <hx-field  [label]="'Your language' | tr"  [hint]="'For the notifications and the messages I write to you. In chat I answer in the language you write in.' | tr">
                <select class="hx-select" [value]="language()" (change)="language.set($any($event.target).value)">
                  @for (l of languages(); track l.value) {
                    <option [value]="l.value" [selected]="l.value === language()">{{ l.label }}</option>
                  }
                </select>
              </hx-field>
            }

            @case ('models') {
              <h1>{{ "With which models do I think?" | tr }}</h1>
              <p class="lead">{{ "For each thing I do there is a list: the first model answers, and if it can't the next one does." | tr }}</p>
              <hx-plugin-outlet module="oracle" element="oracle-models" [ctx]="modelsCtx" />
            }

            @case ('brain') {
              <h1>{{ "The models are ready" | tr }}</h1>
              <div class="msg">
                @if (hello(); as h) {
                  @if (h.ok) { <hx-assistant-text [html]="h.html || ''" /><small>{{ "Written with" | tr }} {{ h.model }}</small> }
                  @else {
                    <p class="warn"><hx-icon name="alert" [size]="15" tone="warning" /> {{ activeDownloads() ? ('The model is still downloading: I\\'ll write to you as soon as it\\'s ready.' | tr) : h.detail }}</p>
                    @if (!activeDownloads()) { <div class="row start"><button hx-btn variant="secondary" size="sm" icon="refresh" [loading]="helloBusy()" (click)="sayHello()">{{ "Try again" | tr }}</button></div> }
                  }
                } @else { <hx-assistant-text [streaming]="true" /> }
              </div>
              @if (activeDownloads()) { <p class="note">{{ downloadHint() }}</p> }
            }

            @case ('telegram') {
              <h1>Telegram</h1>
              <p class="lead">{{ "To write and talk with {assistant} from the phone." | tr }}</p>
              @if (state()!.telegram.linked) {
                <p class="fact"><hx-icon name="check-circle" [size]="16" tone="success" /> {{ "Linked: {assistant} recognises you." | tr }}</p>
              } @else if (!state()!.telegram.token) {
                <ol class="howto">
                  <li>{{ "On Telegram open" | tr }} <b>&#64;BotFather</b> {{ "and write" | tr }} <code>/newbot</code>.</li>
                  <li>{{ "Choose a name: it gives you a token." | tr }}</li>
                  <li>{{ "Paste it here." | tr }}</li>
                </ol>
              }
              <hx-secret [label]="'Bot token' | tr" [value]="botToken" (valueChange)="botToken = $event; formError.set('')" [saved]="state()!.telegram.token_hint" placeholder="123456789:AA…"
                         [result]="formError() ? 'bad' : botSaved && botToken.trim() === botSaved ? 'ok' : ''" [note]="formError()" />
              @if (!state()!.telegram.linked) {
                @if (code()) {
                  <p class="fact">{{ "Open your bot on Telegram and send it this code:" | tr }}</p>
                  <div class="code mono">{{ code() }}</div>
                  <p class="fact"><hx-spinner /> {{ "I'm waiting for your message (valid for 10 minutes)." | tr }}</p>
                } @else if (state()!.telegram.token && !newToken()) {
                  <p class="fact">{{ "The bot is there: it only needs to recognise you." | tr }}</p>
                  <div class="row start"><button hx-btn variant="primary" [loading]="busy()" (click)="newCode()">{{ "Show the code" | tr }}</button></div>
                }
              }
            }

            @case ('backup') {
              <h1>{{ "Backup password" | tr }}</h1>
              @if (state()!.backup.passphrase) {
                <p class="lead">{{ "Already set. Copies made before a change still open only with the phrase of then." | tr }}</p>
              } @else {
                <p class="lead">{{ "Backups are encrypted with this phrase: save it in your password manager, without it they can't be opened." | tr }}</p>
              }
              <hx-secret [label]="'Phrase (at least 12 characters)' | tr" [value]="passphrase" (valueChange)="passphrase = $event; formError.set('')" [saved]="state()!.backup.hint" autocomplete="new-password" [open]="made()"
                         [result]="formError() ? 'bad' : phraseSaved && passphrase === phraseSaved ? 'ok' : ''" [note]="formError()" />
              @if (!state()!.backup.passphrase) {
                <div class="row start"><button hx-btn variant="secondary" icon="sparkle" (click)="suggest()">{{ "Generate one" | tr }}</button></div>
              }
            }

            @case ('external_ais') {
              <h1>{{ "Your services" | tr }}</h1>
              <p class="lead">{{ "If you want, link them now. You can also do it later from the Connections page." | tr }}</p>
              <div class="outlets">
                <hx-connections place="setup" />
              </div>
            }

            @case ('away') {
              <h1>{{ "Outside home" | tr }}</h1>
              @if (tunnel()?.on && tunnel()!.url) {
                <p class="fact"><hx-icon name="check-circle" [size]="16" tone="success" /> {{ "Done. Even without the home Wi-Fi open:" | tr }}</p>
                <div class="urlrow">
                  <span class="code mono small">{{ tunnel()!.url }}</span>
                  <a hx-btn variant="primary" icon="external" [href]="tunnel()!.url" target="_blank" rel="noopener">{{ "Open" | tr }}</a>
                  <button hx-btn variant="ghost" icon="copy" (click)="copyUrl()">{{ copied() ? ('Copied' | tr) : ('Copy' | tr) }}</button>
                </div>
                <p class="note">{{ "It asks for access, like here. It changes when {assistant} restarts: the bot on Telegram always gives you the right one." | tr }}</p>
                <div class="row start"><button hx-btn variant="ghost" size="sm" icon="x" [loading]="busy()" (click)="switchTunnel(false)">{{ "Turn off" | tr }}</button></div>
              } @else if (busy() || tunnel()?.on || tunnel()?.phase === 'error') {
                @if (tunnel()?.phase === 'error' || tunnelLate()) {
                  <p class="fact warn"><hx-icon name="alert" [size]="15" tone="warning" /> {{ tunnel()?.phase === 'error' ? tunnel()!.detail : ('The address doesn\\'t arrive. Usually it\\'s the network blocking Cloudflare (office, school) or the internet not working.' | tr) }}</p>
                  <div class="row start">
                    <button hx-btn variant="secondary" icon="refresh" (click)="retryTunnel()">{{ "Try again" | tr }}</button>
                    <button hx-btn variant="ghost" icon="x" (click)="switchTunnel(false)">{{ "Turn off" | tr }}</button>
                  </div>
                } @else {
                  <ol class="progress-list">
                    @for (st of tunnelSteps; track st.id; let i = $index) {
                      <li>
                        @if (tunnelStep() > i) { <hx-icon name="check-circle" [size]="16" tone="success" /> }
                        @else if (tunnelStep() === i) { <hx-spinner /> }
                        @else { <hx-icon name="minus" [size]="16" tone="muted" /> }
                        {{ st.label }}
                      </li>
                    }
                  </ol>
                  <p class="note">{{ "You can go on: it finishes by itself." | tr }}</p>
                }
              } @else {
                <p class="lead">{{ "To open {assistant} from the phone even outside the home Wi-Fi. Without it, you use it at home and from Telegram." | tr }}</p>
                <p class="note">{{ "Create a secure address with Cloudflare, free and without an account. From there {assistant} always asks for access. Turn it off when you want." | tr }}</p>
                <div class="row start"><button hx-btn variant="primary" icon="cloud" [loading]="busy()" (click)="switchTunnel(true)">{{ "Turn on" | tr }}</button></div>
              }
            }

            @case ('ready') {
              <h1>{{ "All set" | tr }}</h1>
              <p class="lead">{{ "Tap a row to change it." | tr }}</p>
              <div class="recap">
                @for (s of recapSteps(); track s) {
                  <button type="button" class="rrow" (click)="jump(s)">
                    <hx-icon [name]="isDone(s) ? 'check-circle' : 'clock'" [size]="18" [tone]="isDone(s) ? 'success' : 'muted'" />
                    <span><b>{{ title(s) }}</b><small>{{ recapText(s) }}</small></span>
                    <hx-icon name="chevron-right" [size]="15" tone="muted" />
                  </button>
                }
              </div>
            }
          }

          @if (screen() === 'listen' || screen() === 'voice') {
            <h1>{{ (screen() === 'listen' ? 'How does it listen to you?' : 'With which voice does it answer you?') | tr }}</h1>
            <p class="lead">{{ (screen() === 'listen' ? 'To understand what you say by voice.' : 'It speaks in the language you write in: if you write in English, it answers with an English voice.') | tr }}</p>
            @if (screen() === 'listen') { <hx-plugin-outlet module="echo" element="echo-models" [ctx]="listenCtx" /> }
            @else { <hx-plugin-outlet module="echo" element="echo-models" [ctx]="voiceCtx" /> }
          }
        }
      </div>
    </main>

    @if (state()) {
      <footer class="foot">
        <div class="col">
          @if (formError() && !['away', 'telegram', 'backup'].includes(screen())) {
            <p class="fact warn"><hx-icon name="alert" [size]="15" tone="danger" /> {{ formError() }}</p>
          } @else if (screen() === 'away' && formError()) {
            <p class="fact warn"><hx-icon name="alert" [size]="15" tone="danger" /> {{ formError() }}</p>
          }
          <div class="navrow">
            @if (index() > 0) { <button hx-btn variant="ghost" icon="chevron-left" (click)="back()">{{ "Back" | tr }}</button> }
            <span class="sp"></span>
            @if (optional()) { <button hx-btn variant="ghost" (click)="later()">{{ "Later" | tr }}</button> }
            <button hx-btn variant="primary" [loading]="busy()" [disabled]="!canNext()" (click)="next()">{{ nextLabel() }}</button>
          </div>
        </div>
      </footer>
    }`,
  styles: [`
    :host { display: grid; grid-template-rows: auto auto 1fr auto; height: 100vh; height: 100dvh; background: var(--bg); color: var(--text); position: relative; }
    .bar { display: flex; align-items: center; gap: 12px; padding: 10px 20px; background: var(--surface); }
    .brand { display: inline-flex; gap: 6px; align-items: center; font-weight: 600; font-size: 15px; }
    .pill { display: inline-flex; gap: 6px; align-items: center; font-size: 13px; color: var(--text); background: var(--surface-2); border: 1px solid transparent;
            border-radius: var(--radius-full); padding: 5px 10px 5px 12px; min-width: 0; }
    .pill.on, .pill:hover { border-color: var(--border-strong); }
    .pn { color: var(--text-3); font-variant-numeric: tabular-nums; }
    .dlc { display: inline-flex; gap: 3px; align-items: center; font-size: 12px; font-weight: 600; color: var(--info, var(--accent)); }
    .out { font-size: 13px; color: var(--text-3); white-space: nowrap; }
    .sp { flex: 1; }
    .progress { height: 3px; background: var(--surface-3); }
    .progress span { display: block; height: 100%; background: var(--accent); transition: width var(--dur) var(--ease); }
    .scrim { position: fixed; inset: 0; z-index: 40; background: rgba(0,0,0,.25); }
    .drop { position: absolute; z-index: 41; top: 52px; left: 50%; transform: translateX(-50%); width: min(380px, calc(100vw - 24px)); max-height: calc(100dvh - 80px);
            overflow-y: auto; padding: 8px; display: flex; flex-direction: column; gap: 8px; background: var(--surface-float); border: 1px solid var(--border);
            border-radius: var(--radius-lg, 14px); box-shadow: var(--shadow-lg, 0 12px 32px rgba(0,0,0,.18)); }
    .steps-nav { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 1px; }
    .steps-nav button { display: flex; gap: 10px; align-items: flex-start; width: 100%; text-align: left; padding: 7px 8px; border-radius: var(--radius-sm); background: none; color: var(--text); border: 0; }
    .steps-nav button:hover:not(:disabled) { background: var(--surface-2); }
    .steps-nav button.cur { background: var(--accent-soft); }
    .steps-nav button:disabled { opacity: .5; cursor: default; }
    .steps-nav span, .dl li > span, .rrow > span { display: flex; flex-direction: column; gap: 1px; min-width: 0; flex: 1; }
    .steps-nav b, .dl b { font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
    .steps-nav small, .dl small { font-size: 12px; color: var(--text-3); overflow-wrap: anywhere; }
    .dlh { display: flex; gap: 6px; align-items: center; font-size: 13px; font-weight: 600; color: var(--text-2); padding: 8px 8px 0; border-top: 1px solid var(--border); }
    .dlh small { font-weight: 400; color: var(--text-3); }
    .dl { list-style: none; margin: 0; padding: 0 8px; display: flex; flex-direction: column; gap: 10px; }
    .dl li { display: flex; gap: 10px; align-items: flex-start; }
    .meter { display: block; height: 4px; border-radius: var(--radius-full); background: var(--surface-3); overflow: hidden; margin-top: 4px; }
    .meter span { display: block; height: 100%; background: var(--accent); transition: width var(--dur) var(--ease); }
    .more { font-size: 12px; display: inline-flex; gap: 4px; align-items: center; padding: 0 8px 6px; }
    .scroll { overflow-y: auto; overscroll-behavior: contain; min-height: 0; }
    .col { width: 100%; max-width: 640px; margin: 0 auto; padding: 0 20px; box-sizing: border-box; }
    main .col.wide { max-width: 900px; }
    main .col { padding-top: 36px; padding-bottom: 40px; display: flex; flex-direction: column; gap: 16px; }
    .center { display: grid; place-items: center; gap: 12px; padding: 48px 0; text-align: center; color: var(--text-2); }
    .hero { display: flex; flex-direction: column; gap: 14px; align-items: flex-start; padding-top: 24px; }
    .mark { display: grid; place-items: center; width: 52px; height: 52px; border-radius: var(--radius-lg, 14px); background: var(--accent-soft); }
    .mark.ok { background: var(--success-soft, var(--surface-2)); }
    h1 { font-family: var(--font-serif); font-weight: 500; font-size: 28px; line-height: 1.2; color: var(--text); margin: 0; }
    .lead { color: var(--text-2); font-size: 15px; line-height: 1.5; margin: -6px 0 4px; }
    .hero .lead { margin: 0; }
    .fact { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 14px; color: var(--text-2); line-height: 1.45; margin: 0; }
    .fact.warn { color: var(--text); }
    .fact.top { flex-wrap: nowrap; align-items: flex-start; }
    .fact.top hx-icon { margin-top: 2px; flex: none; }
    .note { font-size: 13px; color: var(--text-3); line-height: 1.5; margin: 0; }
    code { font-family: var(--font-mono); font-size: 13px; background: var(--surface-2); padding: 1px 5px; border-radius: var(--radius-xs); }
    .howto { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: var(--text-2); line-height: 1.5; }
    .rrow b { font-size: 14px; font-weight: 600; }
    .rrow small { font-size: 12px; color: var(--text-3); line-height: 1.4; overflow-wrap: anywhere; }
    .outlets { display: flex; flex-direction: column; gap: 12px; }
    .outlets hx-connections { flex: none; }
    .urlrow { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .urlrow .code { flex: 1 1 220px; min-width: 0; text-align: left; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
    .row.start { justify-content: flex-start; }
    .code { font-size: 38px; letter-spacing: .25em; text-align: center; padding: 14px; border-radius: var(--radius-md); background: var(--surface-2); color: var(--text); }
    .code.small { font-size: 14px; letter-spacing: 0; overflow-wrap: anywhere; user-select: all; padding: 10px 12px; }
    .progress-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; font-size: 14px; color: var(--text-2); }
    .progress-list li { display: flex; gap: 8px; align-items: center; }
    .recap { display: flex; flex-direction: column; gap: 6px; }
    .rrow { display: flex; gap: 12px; align-items: center; width: 100%; text-align: left; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); color: var(--text); }
    .rrow:hover { border-color: var(--border-strong); }
    .msg { display: flex; flex-direction: column; gap: 6px; }
    .msg small { font-size: 12px; color: var(--text-3); }
    .msg .warn { display: flex; gap: 6px; align-items: center; margin: 0; font-size: 14px; color: var(--text-2); }
    .foot { background: var(--surface); border-top: 1px solid var(--border); }
    .foot .col { padding-top: 12px; padding-bottom: 12px; padding-bottom: max(12px, env(safe-area-inset-bottom)); display: flex; flex-direction: column; gap: 8px; }
    .navrow { display: flex; align-items: center; gap: 8px; }
    @media (max-width: 560px) {
      .bar { padding: 8px 12px; gap: 8px; }
      .brand { font-size: 0; gap: 0; }
      .col { padding: 0 16px; }
      main .col { padding-top: 24px; }
      h1 { font-size: 23px; }
      .code { font-size: 30px; }
      .drop { top: 48px; }
    }
  `],
})
export class SetupPageComponent {
  private api = inject(SetupApi);
  private router = inject(Router);
  /** The list of the steps + the downloads, opened from the step on the bar at the top. */
  panel = signal(false);

  state = signal<SetupState | null>(null);
  downloads = signal<Download[]>([]);
  loadError = signal('');
  busy = signal(false);
  formError = signal('');
  /** A phrase made here is shown: its owner has to copy it. */
  made = signal(false);
  code = signal('');

  /** What was typed stays in its field, saved or not (never emptied by the page): beside it, the last one saved. */
  botToken = '';
  botSaved = '';
  passphrase = '';
  phraseSaved = '';
  newToken(): boolean { return !!this.botToken.trim() && this.botToken.trim() !== this.botSaved; }
  newPhrase(): boolean { return this.passphrase.length >= 12 && this.passphrase !== this.phraseSaved; }
  /** «Tu e io»: who the owner is and who the assistant is (personal settings, live for every module). */
  readonly identity = inject(IdentityService);
  ownerName = '';
  ownerCall = '';
  assistantName = DEFAULT_ASSISTANT;
  assistantGender = signal<'she' | 'he'>('she');
  language = signal('it');
  readonly languages = this.identity.languages;
  readonly genderOptions: { value: 'she' | 'he'; label: string }[] = [{ value: 'she', label: tr('A woman') }, { value: 'he', label: tr('A man') }];

  screen = signal<Screen>('welcome');
  /** The furthest screen reached in this run: the summary jumps back freely, forward only up to here. */
  reached = signal(0);
  /** Models, Listening and Voice are one page, the one of the settings (kit ModelChoice): saved there at every change. */
  readonly modelsCtx = { surface: 'page', id: 'models', params: { place: 'setup' } };
  readonly listenCtx = { surface: 'page', id: 'voice', params: { place: 'setup', only: 'listen' } };
  readonly voiceCtx = { surface: 'page', id: 'voice', params: { place: 'setup', only: 'voice' } };
  private static readonly ALL: Screen[] = ['welcome', 'who', 'models', 'brain', 'listen', 'voice', 'telegram', 'backup', 'external_ais', 'away', 'ready'];
  /** Where Hestia is installed without the voice (Raspberry, 2026-12-24) its two steps are not there. */
  private withoutVoice = computed(() => this.state()?.voice_available === false);
  screens = computed<Screen[]>(() => SetupPageComponent.ALL.filter(s => !this.withoutVoice() || (s !== 'listen' && s !== 'voice')));
  index = computed(() => Math.max(0, this.screens().indexOf(this.screen())));
  optional = computed(() => (['listen', 'voice'].includes(this.screen()) && !this.voiceQueued())
    || (['telegram', 'backup'].includes(this.screen()) && !this.stepDone(this.screen())));
  /** Listening and voice confirmed, in this run or in one before. */
  voiceQueued = computed(() => !!Object.keys(this.state()?.voice || {}).length);
  tunnel = signal<TunnelState | null>(null);
  private tunnelSince = signal(0);
  private now = signal(Date.now());
  /** Patience counts only while waiting for the address (the download before it can take longer). */
  tunnelLate = computed(() => this.tunnel()?.phase === 'address' && !!this.tunnelSince() && this.now() - this.tunnelSince() > TUNNEL_PATIENCE_MS);
  readonly tunnelSteps = [
    { id: 'download', label: tr('Downloading the Cloudflare program (only the first time)') },
    { id: 'start', label: tr('I\'ll start it') },
    { id: 'address', label: tr('Waiting for the address from Cloudflare') },
  ];
  tunnelStep = computed(() => {
    const ph = this.tunnel()?.phase || (this.busy() ? 'start' : '');
    return ph === 'download' ? 0 : ph === 'start' ? 1 : ph === 'address' ? 2 : ph === 'ready' ? 3 : 1;
  });

  constructor() {
    inject(PluginsService).start();   // the «Google» and «Garmin» cards of the external AIs screen are Hecate's plugin elements
    const timer = setInterval(() => this.poll(), 3000);
    inject(DestroyRef).onDestroy(() => { clearInterval(timer); });
    void this.load();
  }

  async load() {
    this.loadError.set('');
    try {
      const state = await this.api.state();
      this.state.set(state);
      const saved = stored(SCREEN_KEY) as Screen;
      const asked = this.router.parseUrl(this.router.url).queryParams['step'] as Screen;   // a link to one step (Backup → passphrase)
      this.screen.set(this.screens().includes(asked) ? asked : this.screens().includes(saved) ? saved : this.firstOpen(state));
      this.reached.set(this.modelsDone(state) ? this.screens().length - 1 : this.index());
      if (this.screen() === 'brain') void this.sayHello();
      this.api.tunnel().then(t => this.tunnel.set(t)).catch(() => undefined);
      void this.refreshDownloads();
      void this.identity.load(true).then(() => {
        this.ownerName ||= this.identity.ownerName();      // already typing while it was read: the typed name stays
        this.ownerCall ||= this.identity.ownerCall();
        this.assistantName = this.identity.assistant();
        this.assistantGender.set(this.identity.gender());
        this.language.set(this.identity.language());
      });
    } catch (e) {
      this.loadError.set(setupError(e));
    }
  }

  /** Somebody can answer (chosen here, or on a home set up before). */
  private modelsDone(s: SetupState | null): boolean { return !!(s?.brain.done || s?.brain.recipe); }

  private firstOpen(s: SetupState): Screen {
    if (!this.modelsDone(s)) return 'welcome';
    for (const step of ['telegram', 'backup'] as Screen[]) if (!this.stepDone(step) && !s.later.includes(step)) return step;
    return 'ready';
  }

  stepDone(step: Screen): boolean {
    const s = this.state();
    if (!s) return false;
    return step === 'telegram' ? s.telegram.linked : step === 'backup' ? s.backup.passphrase : false;
  }

  private go(screen: Screen) {
    this.formError.set('');
    if (screen === 'away') this.api.tunnel().then(t => this.tunnel.set(t)).catch(() => undefined);
    if (screen === 'brain' && !this.hello()?.ok) { this.hello.set(null); void this.sayHello(); }
    this.screen.set(screen);
    this.reached.set(Math.max(this.reached(), this.screens().indexOf(screen)));
    store(SCREEN_KEY, screen);
  }

  back() { const list = this.screens(); this.go(list[Math.max(0, this.index() - 1)]); }
  private forward() { const list = this.screens(); this.go(list[Math.min(list.length - 1, this.index() + 1)]); }

  /** «Finish later»: the Home shows a card to come back; the guard does not bring the browser here again this session. */
  leave() { try { sessionStorage.setItem('hestia_setup_seen', '1'); } catch { /* ignore */ } }

  // ── The steps list (from the bar) ──
  title(s: Screen): string { return TITLES[s]; }
  canJump(s: Screen): boolean {
    const i = this.screens().indexOf(s);
    if (s === 'brain') return this.modelsDone(this.state());
    return i <= this.reached() || !!this.state()?.completed;      // opened again from Settings: any step
  }
  jump(s: Screen) { if (this.canJump(s)) { this.go(s); this.panel.set(false); } }
  isDone(s: Screen): boolean {
    const st = this.state();
    if (!st) return false;
    switch (s) {
      case 'welcome': return this.reached() > 0;
      case 'who': return !!this.identity.ownerName();
      case 'models': case 'brain': return this.modelsDone(st);
      case 'listen': case 'voice': return this.voiceQueued();
      case 'telegram': return st.telegram.linked;
      case 'backup': return st.backup.passphrase;
      case 'external_ais': return !!st.later?.includes('external_ais');   // optional cards, connected now or later
      case 'away': return !!this.tunnel()?.on;
      default: return false;
    }
  }
  stepIcon(s: Screen): string {
    if (s === this.screen()) return 'chevron-right';
    if (this.isDone(s)) return 'check-circle';
    return this.state()?.later.includes(s) ? 'clock' : 'minus';
  }
  stepTone(s: Screen): string {
    if (s === this.screen()) return 'accent';
    return this.isDone(s) ? 'success' : 'muted';
  }
  stepNote(s: Screen): string {
    const st = this.state();
    if (!st) return '';
    switch (s) {
      case 'listen': case 'voice': return this.voiceQueued() ? tr('Choice') : st.later.includes('voice') ? tr('Later') : '';
      case 'telegram': return st.telegram.linked ? tr('Linked') : st.later.includes('telegram') ? tr('Later') : '';
      case 'backup': return st.backup.passphrase ? tr('Ready') : st.later.includes('backup') ? tr('Later') : '';
      case 'away': return this.tunnel()?.on ? tr('Active') : '';
      default: return '';
    }
  }

  // ── «The models are ready»: the assistant's first message, written with the models just chosen ──
  hello = signal<{ ok: boolean; text?: string; html?: string; model?: string; detail?: string } | null>(null);
  helloBusy = signal(false);
  async sayHello() {
    if (this.helloBusy()) return;
    this.helloBusy.set(true);
    try {
      const h = await this.api.hello();
      // Same rendering as the chat: markdown → HTML, then the chat's own assistant text component.
      this.hello.set(h.ok ? { ...h, html: marked.parse(h.text || '', { gfm: true, async: false }) as string } : h);
    }
    catch (e) { this.hello.set({ ok: false, detail: setupError(e) }); }
    finally { this.helloBusy.set(false); }
    this.helloWait = this.hello()?.ok === false && this.activeDownloads() > 0;
  }
  /** It failed while a model was downloading: write again once the downloads are over (once). */
  private helloWait = false;

  /** «All ready»: one row per choice, a tap goes back to it. */
  recapSteps(): Screen[] { return (['who', 'models', 'voice', 'telegram', 'backup', 'away'] as Screen[]).filter(s => this.screens().includes(s)); }
  recapText(s: Screen): string {
    const st = this.state()!;
    switch (s) {
      case 'who': return this.identity.ownerName() ? tr("{0} and {1}.", this.identity.ownerCall() || this.identity.ownerName(), this.identity.assistant()) : tr('You haven\'t told me your name yet.');
      case 'models': return st.brain.summary || tr('pl::Not chosen yet.');
      case 'voice': return this.voiceQueued() ? tr('Chosen.') : tr('Later.');
      case 'telegram': return st.telegram.linked ? tr('Linked.') : tr('Later.');
      case 'backup': return st.backup.passphrase ? tr('Ready.') : tr('Later.');
      case 'away': return this.tunnel()?.on ? (this.tunnel()!.url || tr('Active.')) : tr('Only at home and from Telegram.');
      default: return '';
    }
  }

  canNext(): boolean {
    switch (this.screen()) {
      case 'who': return !!this.ownerName.trim();
      case 'telegram': return this.state()!.telegram.linked || this.newToken();
      case 'backup': return this.state()!.backup.passphrase ? !this.passphrase || this.passphrase.length >= 12 : this.newPhrase();
      default: return true;
    }
  }

  nextLabel(): string {
    switch (this.screen()) {
      case 'welcome': return tr('Let\'s start');
      case 'telegram': return this.newToken() ? tr('alt::Link') : tr('alt::Next');
      case 'backup': return this.newPhrase() ? tr('Save') : tr('alt::Next');
      case 'voice': return this.voiceQueued() ? tr('alt::Next') : tr('Confirm');
      case 'listen': return tr('alt::Next');
      case 'away': return this.tunnel()?.on ? tr('alt::Next') : tr('Later');
      case 'ready': return tr('f::Start');
      default: return tr('alt::Next');
    }
  }

  async next() {
    const screen = this.screen();
    const following = this.screens()[this.index() + 1];
    this.busy.set(true);
    this.formError.set('');
    try {
      if (screen === 'who') {
        await this.identity.save({ assistant: this.assistantName, gender: this.assistantGender(), ownerName: this.ownerName, ownerCall: this.ownerCall, language: this.language() });
        this.assistantName = this.identity.assistant();
      }
      if (following === 'brain') { await this.applyBrain(); return; }
      if (screen === 'voice' && !this.voiceQueued()) {
        const out = await this.api.voiceApply();
        if (!out.ok) { this.formError.set(out.detail || tr('I couldn\'t save the choice.')); return; }
        await this.refresh();
        void this.refreshDownloads();
        this.forward();   // the downloads go on by themselves, shown at the side
        return;
      }
      if (screen === 'telegram' && this.newToken()) { await this.linkTelegram(); return; }
      if (screen === 'backup' && this.newPhrase()) {
        const r = await this.api.backup(this.passphrase);
        this.phraseSaved = this.passphrase;
        await this.refresh();
        if (!r.ok) { this.formError.set(tr('The password is saved, but the backup did not start again with it. Press «Next» to start it once more.')); return; }
      }
      if (screen === 'external_ais') await this.api.later('external_ais').then(s => this.state.set(s)).catch(() => undefined);
      if (screen === 'away' && !this.tunnel()?.on) await this.api.later('away').then(s => this.state.set(s)).catch(() => undefined);
      if (screen === 'ready') {
        await this.api.complete();
        try { localStorage.removeItem(SCREEN_KEY); } catch { /* ignore */ }
        this.leave();
        void this.router.navigateByUrl('/today');
        return;
      }
      this.forward();
    } catch (e) {
      this.formError.set(setupError(e));
    } finally {
      this.busy.set(false);
    }
  }

  async later() {
    const step = this.screen() === 'listen' ? 'voice' : this.screen();   // the voice is one step on the server
    try { this.state.set(await this.api.later(step)); } catch { /* the step stays open: nothing lost */ }
    this.forward();
  }

  private async applyBrain() {
    const out = await this.api.apply();
    if (!out.ok) { this.formError.set(out.detail || tr('I couldn\'t save the choice.')); return; }
    this.hello.set(null);                          // written again by the models of now
    await Promise.all([this.refresh(), this.refreshDownloads()]);
    this.forward();
  }

  // ── Telegram ──
  private async linkTelegram() {
    const typed = this.botToken.trim();
    const r = await this.api.telegramToken(typed);
    if (r.ok) this.botSaved = typed;
    await this.refresh();
    if (r.ok) this.code.set(this.state()?.telegram.linked ? '' : r.code || '');
    else this.formError.set(r.detail || tr('The bot did not start: check the token.'));
  }

  async newCode() {
    this.busy.set(true);
    try { this.code.set((await this.api.telegramCode()).code); } catch (e) { this.formError.set(setupError(e)); } finally { this.busy.set(false); }
  }

  // ── Backup ──
  suggest() {
    const abc = 'abcdefghjkmnpqrstuvwxyz23456789';
    const bytes = crypto.getRandomValues(new Uint8Array(20));
    this.passphrase = Array.from(bytes, b => abc[b % abc.length]).join('').replace(/(.{5})(?!$)/g, '$1-');
    this.made.set(true);
  }

  // ── Away from home ──
  async switchTunnel(on: boolean) {
    this.busy.set(true);
    this.formError.set('');
    this.tunnelSince.set(on ? Date.now() : 0);
    try {
      this.tunnel.set(await this.api.setTunnel(on));
    } catch (e) {
      this.formError.set(setupError(e));
      this.tunnelSince.set(0);
    } finally {
      this.busy.set(false);
    }
  }
  copied = signal(false);
  async copyUrl() {
    if (!await copyText(this.tunnel()?.url || '')) { this.formError.set(tr('Copy failed: select it by hand')); return; }
    this.copied.set(true);
    setTimeout(() => this.copied.set(false), 2000);
  }
  async retryTunnel() { await this.switchTunnel(false); await this.switchTunnel(true); }

  // ── polling: the code being claimed, the downloads, the tunnel address ──
  private async refresh() { try { this.state.set(await this.api.state()); } catch { /* keep the last one */ } }

  private async refreshDownloads() {
    try { this.downloads.set(await this.api.allDownloads()); return; } catch { /* only the models then */ }
    try { this.downloads.set(await this.api.pulls()); } catch { /* not ready yet */ }
  }

  activeDownloads = computed(() => this.downloads().filter(d => d.state === 'queued' || d.state === 'running').length);
  downloadHint(): string { return this.activeDownloads() === 1 ? tr('A download in progress: you can see it at the top.') : tr("{0} downloads in progress: you can see them at the top.", this.activeDownloads()); }
  private ticks = 0;

  private poll() {
    this.now.set(Date.now());
    this.ticks++;
    const screen = this.screen();
    if (screen === 'telegram' && this.code()) {
      void this.refresh().then(() => { if (this.state()?.telegram.linked) this.code.set(''); });
    }
    // the local model was still downloading: write again as soon as the downloads are over
    if (screen === 'brain' && this.helloWait && !this.activeDownloads() && !this.helloBusy()) { this.helloWait = false; void this.sayHello(); }
    const list = this.downloads();
    if (this.activeDownloads() || (!list.length && this.ticks % 5 === 0) || this.ticks % 20 === 0) void this.refreshDownloads();
    const t = this.tunnel();
    if (t?.on && !t.url) {
      if (t.phase !== 'address' || !this.tunnelSince()) this.tunnelSince.set(Date.now());
      this.api.tunnel().then(x => this.tunnel.set(x)).catch(() => undefined);
    }
  }

  downloadText(d: Download): string { return downloadLine(d); }
  canRetry = canRetry;
  async retryDownload(d: Download): Promise<void> {
    try { await this.api.downloadOp(d, 'retry'); } catch (e) { this.formError.set(whyNot(e)); }
    await this.refreshDownloads();
  }

  hardwareText(): string {
    const hw = this.state()?.hardware || {};
    const ram = hw.ram_gb ? tr("{0} GB of memory", Math.round(hw.ram_gb)) : '';
    const vram = hw.vram_gb || 0;
    const gpu = vram >= 12 ? tr("{0} GB graphics card: great for the models on your computer.", Math.round(vram))
      : vram >= 6 ? tr("{0} GB graphics card: fine for medium models.", Math.round(vram))
      : tr('No suitable graphics card: the cloud will be faster.');
    return hw.ram_gb || hw.vram_gb ? [ram, gpu].filter(Boolean).join(' · ') : tr('I don\'t know what this computer is like yet: I suggest the safest choice.');
  }
}

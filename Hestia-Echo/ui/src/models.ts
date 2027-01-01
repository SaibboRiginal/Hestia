/**
 * <echo-models> — page Voice → Engines and the steps «Listening» and «Voice» of the guided setup: the kit's ModelChoice on
 * Echo's doors (`/api/voice/models/…`, core/voice_choice.py). What it has of its own: a voice is heard and a listening
 * model is tried where it is chosen, before choosing it.
 */
import { ModelChoice, html, tr } from '@hestia/webui-sdk';
import type { ChoiceRow, ChoiceService } from '@hestia/webui-sdk';
import { API, Recorder, blobToB64, playB64 } from './util';

type Trial = { key: string; state: '' | 'busy' | 'playing' | 'recording'; text: string };

export class EchoModels extends ModelChoice {
  static properties = { ...ModelChoice.properties, heard: { state: true } };
  declare heard: Trial;
  private audio: HTMLAudioElement | null = null;
  private mic: Recorder | null = null;
  private turn = 0;

  constructor() { super(); this.heard = { key: '', state: '', text: '' }; }
  disconnectedCallback() { super.disconnectedCallback(); this.quiet(); }

  protected get base() { return `${API}/models`; }
  protected get words() {
    return { kicker: tr('Voice'), title: tr('Who listens to you and who speaks to you.'), sub: tr('The first of the list does it; if it is not there, the next one does.'),
      example: tr('speak with a calmer voice'), services: tr('Listening and voices come from here: cloud services, or this computer.'),
      setup: this.ctx?.params?.only === 'voice' ? tr('The voice I use') : tr('Who understands your voice'), add: tr('Add another one'), search: tr('Search by name'), none: tr('Nobody yet'),
      more: tr('Search others to download') };
  }
  /** In the tab of the page Voice the title is already there. */
  render() { return this.ctx?.params?.place ? super.render() : html`<div class="col" style="gap:16px">${this.body()}</div>`; }

  protected libraryOf(use: string): ChoiceService[] { return this.services.filter(s => s.ready && s.type === (use === 'voice' ? 'piper' : 'whisper_local')).slice(0, 1); }
  protected fetchAgain() { return this.host.api('POST', `${this.base}/prefetch`); }

  private keyOf(row: ChoiceRow, provider: string, model: string) { return `${row.use}|${provider}|${model}`; }
  protected tried(row: ChoiceRow, provider: string, model: string): string { return this.heard.key === this.keyOf(row, provider, model) ? this.heard.text : ''; }

  protected trial(row: ChoiceRow, provider: string, model: string, label: string) {
    const key = this.keyOf(row, provider, model), on = this.heard.key === key ? this.heard.state : '', speaks = row.use === 'voice';
    const text = on === 'playing' || on === 'recording' ? tr('Stop') : speaks ? tr('Listen to {0}', label) : tr('Try {0} with your voice', label);
    return html`<button class="i" aria-label=${text} title=${text} ?disabled=${on === 'busy'} aria-expanded=${!!on} @click=${() => speaks ? this.hearVoice(key, provider, model) : this.hearMe(key, provider, model)}>
      <hxk-icon name=${on === 'busy' ? 'refresh' : on ? 'stop' : speaks ? 'play' : 'mic'}></hxk-icon></button>`;
  }

  private quiet() { this.turn++; this.audio?.pause(); this.audio = null; void this.mic?.stop(); this.mic = null; }
  private tell(key: string, state: Trial['state'], text = '') { this.heard = { key, state, text }; }

  /** One sentence said by that voice; another tap stops it, a later voice stops the one before. */
  private async hearVoice(key: string, provider: string, model: string) {
    const stop = this.heard.key === key && this.heard.state === 'playing';
    this.quiet();
    if (stop) { this.tell('', ''); return; }
    const turn = this.turn;
    this.tell(key, 'busy', tr('Preparing the voice…'));
    const r = await this.host.api('POST', `${this.base}/preview`, { body: { provider, voice: model } });
    if (turn !== this.turn || !this.isConnected) return;
    if (!r.ok || !r.data.audio_b64) { this.tell(key, '', r.data?.detail || r.error || tr("It didn't answer.")); return; }
    this.tell(key, 'playing');
    this.audio = playB64(r.data.audio_b64, r.data.mime_type || 'audio/mpeg');
    const done = () => { if (turn === this.turn) this.tell('', ''); };
    this.audio.addEventListener('ended', done);
    this.audio.addEventListener('error', () => { if (turn === this.turn) this.tell(key, '', tr('The browser did not play it.')); });
  }

  /** Say something, tap again, and read what that model understood. */
  private async hearMe(key: string, provider: string, model: string) {
    if (this.mic && this.heard.key === key && this.heard.state === 'recording') {
      const mic = this.mic, blob = await mic.stop(), turn = ++this.turn;
      this.mic = null;
      if (!blob || blob.size < 1500) { this.tell(key, '', tr('Too short: tap, speak for a few seconds, tap again.')); return; }
      this.tell(key, 'busy', tr('I am listening to it again…'));
      const r = await this.host.api('POST', `${this.base}/hear`, { body: { provider, model, audio_b64: await blobToB64(blob), mime_type: mic.mime } });
      if (turn === this.turn) this.tell(key, '', r.ok && r.data.ok ? tr('I understood: «{0}»', r.data.text) : r.data?.detail || r.error || tr("It didn't answer."));
      return;
    }
    this.quiet();
    const mic = new Recorder();
    try { await mic.start(); } catch { this.tell(key, '', tr("The browser doesn't give me the microphone (permission or an https address is needed).")); return; }
    this.mic = mic;
    this.tell(key, 'recording', tr("I'm listening: speak, then tap again."));
  }
}

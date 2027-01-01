import { uid } from '../core/uid';
import { Injectable, Injector, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { marked } from 'marked';
import { SignalRService } from './signalr.service';
import { ChatMessage, ChatNotice, ThinkingStep, ServerEvent, PendingQuestion } from '../models/chat.models';
import { NoticePrefsService } from './notice-prefs.service';
import { PresenceService } from './presence.service';
import { MascotService, StageOrder } from './mascot.service';
import { ToastService } from '../ui';
import { VoiceService } from './voice.service';
import { tr } from '../core/i18n';
import { PluginsService } from '../features/plugins/plugins.service';
import { SessionService } from './session.service';

/** A leading emoji (⚠️ 🔄 🤖: Telegram's) is not drawn on the site, which uses its own icons; the tags before it stay. */
const noLeadEmoji = (s: string) => s.replace(/^((?:<[^>]+>|\s)*)[\p{Extended_Pictographic}\u{FE0F}\s]+/u, '$1');
type HistoryItem = { role: string; content: string; at?: string; model?: string; steps?: ServerEvent[] };

/**
 * Chat state over the SignalR stream. Root instance = the Chat page ("main" channel);
 * the "Create with the assistant" drawer provides its own instance with channel "assistant".
 */
/** Status frames that only echo a cancel (the chat is already freed by `cancelStream`). */
const STATUS_IGNORED = new Set(['Cancelled', 'Stream cancelled']);

export type WaitingText = { id: string; text: string; context?: string; sent?: boolean };

@Injectable({ providedIn: 'root' })
export class ChatService {
  /** Which chat this instance is: events are routed to the channel that sent last. */
  channel = 'main';
  private signalR = inject(SignalRService);
  private noticePrefs = inject(NoticePrefsService);
  private toast = inject(ToastService);
  private injector = inject(Injector);
  private mascot = inject(MascotService);
  private presence = inject(PresenceService);
  /** Answers to queued messages arrived here: they have no stream whose end can be seen. */
  readonly lateAnswers = signal(0);
  /** Last assistant message: notices (e.g. memory saved) can arrive after `final`. */
  private lastAssistantId: string | null = null;

  messages = signal<ChatMessage[]>([]);
  isStreaming = signal(false);
  currentStreamingId = signal<string | null>(null);
  pendingQuestion = signal<PendingQuestion | null>(null);
  /** Written while the answer runs (dossier 2026-11-18-real-test-problems B): sent when it ends, or «Add now»
   *  hands one to the running answer (`sent` = asked, it disappears when the assistant takes it). */
  waiting = signal<WaitingText[]>([]);
  /** Session and mode of the running answer: the waiting texts go there. */
  private stopped = false;
  private filesLeft = 0;
  private running: { sessionId: string; mode: string; model: string; context?: string } | null = null;
  /** Where the answer to the assistant's own question goes on (same chat, mode and page context). */
  private resumeTarget: { sessionId: string; mode: string; context?: string } | null = null;
  /** The answer being written comes from a file upload (its own request, no `stream_done` frame). */
  private uploading = false;
  private restored = false;
  /** An `attach` was sent: its `live` answer says whether an answer of this conversation is still running. */
  private attachPending = false;

  private thinkingBuffer: ThinkingStep[] = [];
  private stepCounter = 0;

  constructor() {
    this.signalR.events$.subscribe(event => {
      // Answers to messages queued while Oracle was offline reach every tab: the Chat page shows them.
      if (event.type === 'queued_answer') { if (this.channel === 'main') this.handleQueuedAnswer(event); return; }
      if (this.signalR.activeChannel === this.channel) this.handleEvent(event);
    });
    // She wrote first (Athena «talks to you», a notification whose payload has `_chat`): it also appears in the open
    // chat, like a message of hers. Oracle knows it through its awareness line, so the answer has its context.
    this.signalR.notifications$.subscribe(push => {
      const chat = (push['payload'] as { _chat?: boolean } | undefined)?._chat;
      const text = String(push['message'] ?? '').trim();
      if (this.channel !== 'main' || push.kind !== 'notification' || !chat || !text || push['silent']) return;
      this.messages.update(msgs => [...msgs, { id: uid(), role: 'assistant', content: text, timestamp: new Date() }]);
      this.mascot.moment?.({ why: 'wrote_first', text });
    });
    // The connection came back (network, phone back from another app): the server stopped READING the answer when
    // it dropped, Oracle kept writing it. The conversation is drawn again and the answer followed from its start.
    this.signalR.reconnected$.subscribe(() => {
      const target = this.running?.sessionId;
      if (this.channel !== 'main' || !this.currentStreamingId() || !target) return;
      if (this.uploading) return;   // a file is analysed over its own request, not over this connection
      const id = this.currentStreamingId()!;
      const waiting = this.waiting().map(w => ({ ...w, sent: false }));
      this.messages.update(msgs => msgs.filter(m => m.id !== id));
      this.currentStreamingId.set(null);
      this.isStreaming.set(false);
      void this.resumeConversation(target).then(() => {
        void this.loadPending();
        // What he wrote meanwhile still waits for this answer (drawing the conversation again emptied the list).
        if (waiting.length && !this.waiting().length) this.waiting.set(waiting);
      });
    });
    // Another chat took the connection: the server cancelled our stream.
    this.signalR.claims$.subscribe(ch => {
      const id = this.currentStreamingId();
      if (ch !== this.channel && id) this.finalizeStreaming(id, null);
    });
  }

  async sendMessage(text: string, sessionId: string, mode = 'auto', model = 'generic', context?: string,
                    userMessageId?: string, spoken = false): Promise<void> {
    this.signalR.claim(this.channel);
    this.isStreaming.set(true);
    this.running = { sessionId, mode, model, context };
    this.stopped = false;
    this.uploading = false;
    this.thinkingBuffer = [];
    this.stepCounter = 0;

    // Create placeholder for streaming assistant message
    const streamId = uid();
    this.currentStreamingId.set(streamId);
    this.lastAssistantId = streamId;

    if (userMessageId && this.messages().some(m => m.id === userMessageId)) {
      // A voice message already on screen: its transcript becomes the text sent.
      this.messages.update(msgs => msgs.map(m => m.id === userMessageId ? { ...m, content: text, transcribing: false } : m));
    } else {
      const userMsg: ChatMessage = {
        id: uid(),
        role: 'user',
        content: text,
        timestamp: new Date()
      };
      this.messages.update(msgs => [...msgs, userMsg]);
    }

    const assistantMsg: ChatMessage = {
      id: streamId,
      role: 'assistant',
      content: '',
      timestamp: new Date(),
      isStreaming: true,
      thinkingSteps: []
    };
    this.messages.update(msgs => [...msgs, assistantMsg]);

    const stage = this.mascot.scene?.();
    try {
      await this.signalR.post({
        type: 'chat',
        message: text,
        session_id: sessionId,
        mode,
        model,
        ...(context ? { context } : {}),
        // Live mode «Talk»: the assistant answers as speech, short (docs/work/2026-11-06-living-hestia F1).
        ...(spoken ? { spoken: true } : {}),
        ...(stage?.who.length ? { stage } : {}),
      });
    } catch (err: any) {
      // Not sent: do not leave the placeholder "streaming" forever.
      this.messages.update(msgs => msgs.map(m => m.id === streamId
        ? { ...m, isStreaming: false, error: true, content: err?.message || tr('Sending failed') } : m));
      this.currentStreamingId.set(null);
      this.isStreaming.set(false);
    }
  }

  /**
   * A voice message (voice dossier §7.2): the audio bubble appears at once, the voice module transcribes it
   * (recording kept with the message), then the text goes to Hestia exactly like a typed one.
   */
  async sendVoice(audio: Blob, mime: string, seconds: number, sessionId: string, mode = 'auto', context?: string): Promise<string | null> {
    if (this.isStreaming()) return null;
    const id = uid();
    this.messages.update(msgs => [...msgs, { id, role: 'user', content: '', timestamp: new Date(), transcribing: true,
                                             audio: { url: URL.createObjectURL(audio), seconds } }]);
    const voice = this.injector.get(VoiceService);
    let text = '';
    try {
      text = (await voice.transcribe(audio, mime, id)).text?.trim() || '';
    } catch { text = ''; }
    if (!text) {
      this.messages.update(msgs => msgs.map(m => m.id === id
        ? { ...m, transcribing: false, error: true, content: tr('I couldn\'t listen to it: try again or write it.') } : m));
      return null;
    }
    await this.sendMessage(text, sessionId, mode, 'generic', context, id);
    return text;
  }

  /** Several files: one at a time, each with its own answer; the words are for all. «Stop» or another conversation ends
   * it; a text waiting goes after the last one. */
  async sendDocuments(files: File[], text: string, sessionId: string, mode = 'auto', context?: string): Promise<void> {
    for (let i = 0; i < files.length; i++) {
      this.filesLeft = files.length - 1 - i;
      if (!(await this.sendDocument(files[i], text, sessionId, mode, context))) break;
    }
    this.filesLeft = 0;
  }

  /** Upload a file for analysis (false = interrupted): POST /api/webui/chat/document, NDJSON streamed back. */
  async sendDocument(file: File, text: string, sessionId: string, mode = 'auto', context?: string): Promise<boolean> {
    if (this.isStreaming()) return false;
    this.signalR.claim(this.channel);
    this.signalR.send({ type: 'detach' }).catch(() => {});   // late frames of the answer before are not this one's
    this.isStreaming.set(true);
    this.running = { sessionId, mode, model: 'generic', context };
    this.stopped = false;
    this.uploading = true;
    this.thinkingBuffer = [];
    this.stepCounter = 0;
    const streamId = uid();
    this.currentStreamingId.set(streamId);
    this.lastAssistantId = streamId;
    this.messages.update(msgs => [...msgs,
      { id: uid(), role: 'user', files: [{ name: file.name, ...(file.type.startsWith('image/') ? { url: URL.createObjectURL(file) } : {}) }], content: text, timestamp: new Date() },
      { id: streamId, role: 'assistant', content: '', timestamp: new Date(), isStreaming: true, thinkingSteps: [] }]);

    const form = new FormData();
    form.append('file', file, file.name);
    if (text) form.append('message', text);
    if (sessionId) form.append('sessionId', sessionId);
    if (context) form.append('context', context);
    try {
      const resp = await fetch('/api/webui/chat/document', {
        method: 'POST',
        headers: { 'X-Access-Token': localStorage.getItem('hestia_token') || '' },
        body: form,
      });
      if (!resp.ok || !resp.body) {
        const body = await resp.text().catch(() => '');
        let detail = '';
        try { detail = String(JSON.parse(body).detail || ''); } catch { /* not ours: only the number */ }
        throw new Error(detail || tr('Upload failed ({0}) {1}', resp.status, '').trim());
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        // Stopped and something new asked, or another conversation opened: these frames have no place any more.
        if (this.lastAssistantId !== streamId) { void reader.cancel().catch(() => {}); return false; }
        buf += decoder.decode(value, { stream: true });
        let nl: number;
        while ((nl = buf.indexOf('\n')) >= 0) {
          const line = buf.slice(0, nl).trim();
          buf = buf.slice(nl + 1);
          if (!line) continue;
          try { this.handleEvent(JSON.parse(line) as ServerEvent); } catch { /* skip bad line */ }
        }
      }
      if (this.currentStreamingId() === streamId) this.finalizeStreaming(streamId, null);
    } catch (err: any) {
      if (this.currentStreamingId() === streamId)
        this.finalizeStreaming(streamId, err?.message || tr('Upload failed'), undefined, undefined, true);
    } finally {
      if (this.lastAssistantId === streamId) {
        this.uploading = false;
        if (!this.stopped && !this.isStreaming()) this.flushWaiting();
      }
    }
    return !this.stopped && this.lastAssistantId === streamId;
  }

  /** «Stop»: the server stops the answer and the chat is free at once — never wait for a frame that may not come
   * (the server answers a cancel with a status frame, not with `stream_done`). */
  /** Enter while the answer runs: the text waits and goes as the next message when the answer ends. */
  queue(text: string, context?: string): void {
    const t = text.trim();
    if (t) this.waiting.update(w => [...w, { id: uid(), text: t, context }]);
  }

  /** «Add now»: the running answer reads the text at its next step; if it cannot, the text stays waiting. */
  steer(id: string): void {
    const item = this.waiting().find(w => w.id === id);
    if (!item || item.sent || !this.running || !this.isStreaming()) return;
    this.waiting.update(w => w.map(x => x.id === id ? { ...x, sent: true } : x));
    this.signalR.send({ type: 'steer', message: item.text, session_id: this.running.sessionId, id })
      .catch(() => this.waiting.update(w => w.map(x => x.id === id ? { ...x, sent: false } : x)));
  }

  /** Take a waiting text back (it returns to the box when `edit`). */
  unqueue(id: string): string {
    const item = this.waiting().find(w => w.id === id);
    this.waiting.update(w => w.filter(x => x.id !== id));
    return item?.text ?? '';
  }

  /** The assistant took these «Add now» texts: they become the owner's bubbles above the answer being written. */
  private steered(ids: string[]): void {
    const taken = this.waiting().filter(w => ids.includes(w.id));
    if (!taken.length) return;
    this.waiting.update(w => w.filter(x => !ids.includes(x.id)));
    const streamId = this.currentStreamingId();
    this.messages.update(msgs => {
      const at = streamId ? msgs.findIndex(m => m.id === streamId) : -1;
      const bubbles: ChatMessage[] = taken.map(t => ({ id: uid(), role: 'user', content: t.text, timestamp: new Date() }));
      return at < 0 ? [...msgs, ...bubbles] : [...msgs.slice(0, at), ...bubbles, ...msgs.slice(at)];
    });
  }

  /** The answer ended: what waits goes as one next message (several texts = one turn, written in order). */
  private flushWaiting(): void {
    if (this.filesLeft && !this.stopped) return;
    const items = this.waiting();
    const target = this.running;
    if (!items.length || !target) return;
    this.waiting.set([]);
    void this.sendMessage(items.map(i => i.text).join('\n\n'), target.sessionId, target.mode, target.model, items[items.length - 1].context);
  }

  cancelStream(): void {
    this.stopped = true;
    const id = this.currentStreamingId();
    // The conversation is said too: after a reconnection the server no longer knows which one this page follows.
    if (this.signalR.activeChannel === this.channel) this.signalR.send({ type: 'cancel', session_id: this.running?.sessionId }).catch(() => {});
    if (id) this.finalizeStreaming(id, null, undefined, undefined, false, true);
  }

  retry(sessionId = '', mode = 'auto'): void {
    if (this.isStreaming()) return;
    // The text on screen, not the server's last one: another conversation may be open.
    const last = [...this.messages()].reverse().find(m => m.role === 'user' && m.icon !== 'zap' && (m.content.trim() || m.files?.length));
    const asked = last ? [...(last.files ?? []).map(f => f.name), last.content.trim()].filter(Boolean).join(' — ') : '';
    this.running = { sessionId, mode, model: 'generic' };
    this.stopped = false;
    this.uploading = false;
    // New placeholder for the regenerated answer (events need a streaming target).
    this.signalR.claim(this.channel);
    this.isStreaming.set(true);
    this.thinkingBuffer = [];
    this.stepCounter = 0;
    const streamId = uid();
    this.currentStreamingId.set(streamId);
    this.lastAssistantId = streamId;
    this.messages.update(msgs => [...msgs,
      { id: streamId, role: 'assistant', content: '', timestamp: new Date(), isStreaming: true, thinkingSteps: [] }]);
    this.signalR.post({ type: 'retry', message: asked, session_id: sessionId, mode }).catch((err: any) =>
      this.finalizeStreaming(streamId, err?.message || tr('Sending failed'), undefined, undefined, true));
  }

  answerQuestion(questionId: string, answer: string, sessionId = '', mode = 'auto', context?: string): void {
    const asked = this.pendingQuestion()?.questionId === questionId ? this.pendingQuestion() : null;
    if (asked) this.pendingQuestion.set(null);
    if (!answer.trim()) return;                 // «Skip»: nothing to tell
    this.signalR.claim(this.channel);
    this.resumeTarget = { sessionId, mode, context };
    this.signalR.send({ type: 'question_answer', question_id: questionId, answer, session_id: sessionId }).catch(() => {
      // Not sent: the question is there again, to be answered when the connection is back.
      if (asked && !this.pendingQuestion()) this.pendingQuestion.set(asked);
      this.toast.error(tr('Not sent: {assistant} does not answer. Your question is still here.'));
    });
  }

  /**
   * After a reload: draw again what is still waiting in this conversation — messages in the queue (hourglass) and the
   * assistant's open question (oracle-offline v3 A + G). Once per page load.
   */
  async restorePending(): Promise<void> {
    if (this.restored) return;
    this.restored = true;
    // The page was reloaded or reopened: the conversation in course comes back, with the answer still being
    // written (docs/work/2026-11-27-chat-turn-survives). Before: the chat started empty and looked lost.
    if (!this.messages().length) await this.resumeConversation();
    await this.loadPending();
  }

  /** What still waits in the conversation on screen: queued messages and the assistant's open question. */
  async loadPending(): Promise<void> {
    type Pending = { session_id?: string; questions?: ServerEvent[]; queued?: { queue_id: number; text: string; created_at?: string }[] };
    let p: Pending;
    try {
      p = await firstValueFrom(this.injector.get(HttpClient).get<Pending>('/api/webui/chat/pending'));
    } catch { return; }
    const here = this.injector.get(SessionService).sessionId();
    if (p.session_id && here && p.session_id !== here) return;   // another conversation was opened meanwhile
    const known = new Set(this.messages().map(m => m.queuedId).filter(Boolean));
    const add: ChatMessage[] = [];
    for (const q of p.queued ?? []) {
      if (known.has(q.queue_id)) continue;
      const at = q.created_at ? new Date(q.created_at) : new Date();
      add.push({ id: uid(), role: 'user', content: q.text, timestamp: at },
               { id: uid(), role: 'assistant', content: tr('I can\'t answer right now: message queued, I\'ll answer as soon as possible.'),
                 timestamp: at, queuedId: q.queue_id });
    }
    if (add.length) this.messages.update(msgs => [...msgs, ...add]);
    const open = (p.questions ?? [])[0];
    if (open && !this.pendingQuestion()) this.setQuestion({ ...open, type: 'question' });
  }

  /** Show the result of a command (palette) in the conversation. */
  addSystemReply(title: string, html: string): void {
    this.messages.update(msgs => [...msgs,
      { id: uid(), role: 'user', icon: 'zap', content: title, timestamp: new Date() },
      { id: uid(), role: 'assistant', content: html, timestamp: new Date() }]);
  }

  /** Empties the chat (new conversation, another conversation opened). An answer still running is no longer
   * followed here, but it is not stopped: it ends and is saved in its own conversation (only «Stop» stops it). */
  clearMessages(): void {
    if (this.currentStreamingId() || this.isStreaming()) {
      if (this.signalR.activeChannel === this.channel) this.signalR.send({ type: 'detach' }).catch(() => {});
      this.currentStreamingId.set(null);
      this.isStreaming.set(false);
    }
    this.pendingQuestion.set(null);             // it belongs to the conversation that leaves the screen
    this.messages.set([]);
    this.waiting.set([]);
    this.uploading = false;
    this.thinkingBuffer = [];
    this.lastAssistantId = null;
  }

  private handleEvent(event: ServerEvent): void {
    const streamId = this.currentStreamingId();

    switch (event.type) {
      case 'token':
        if (streamId && event.text) {
          this.appendToStreaming(streamId, event.text);
        }
        break;

      case 'thinking':
        this.handleThinking(event);
        break;

      case 'agent':
        // Module agent at work (operating mode «agents»): shown as steps of the reasoning block.
        this.handleAgent(event);
        break;

      case 'reaction': {
        // Hestia reacts to the owner's message of this turn (the last user bubble before the answer).
        if (!event.emoji) break;
        const msgs = this.messages();
        const at = streamId ? msgs.findIndex(m => m.id === streamId) : msgs.length;
        for (let i = (at < 0 ? msgs.length : at) - 1; i >= 0; i--) {
          if (msgs[i].role === 'user') { this.patch(msgs[i].id, { reaction: event.emoji }); break; }
        }
        break;
      }

      case 'final':
        if (streamId && event.reaction_only) {
          // The reaction is the whole answer: no empty bubble.
          this.finalizeStreaming(streamId, '');
          this.messages.update(list => list.filter(m => m.id !== streamId));
          if (this.lastAssistantId === streamId) this.lastAssistantId = null;
          break;
        }
        if (streamId && event.reply) {
          this.presence.answered(true);
          this.finalizeStreaming(streamId, event.reply, event.domain, event.session_id);
          if (event.origin?.label) this.patch(streamId, { origin: event.origin });
          if (event.trace_id) this.patch(streamId, { traceId: event.trace_id });
          if (event.model) this.patch(streamId, { model: event.model });
        }
        break;

      case 'changes': {
        // «Done» under the answer (Cindy 13): can arrive before or after `final`.
        const target = streamId ?? this.lastAssistantId;
        if (target && event.items?.length) this.patch(target, { changes: event.items.map(c => ({ ...c, done: false })) });
        break;
      }

      case 'error':
        this.failed(streamId, event.content || tr('I couldn\'t finish the answer'));
        break;

      case 'queued':
        // Oracle offline: the message waits in Archive and gets its answer when Oracle is back.
        this.presence.answered(false);
        if (streamId) {
          this.finalizeStreaming(streamId, event.content || tr('Message queued'));
          this.messages.update(msgs => msgs.map(m => m.id === streamId ? { ...m, queuedId: event.queue_id } : m));
        }
        break;

      case 'live':
        this.onLive(event);
        break;

      case 'stream_done':
        if (streamId) {
          this.finalizeStreaming(streamId, null, undefined, undefined);
        }
        // The turn is over on the server too: what was written meanwhile goes now (not after a stop: the page
        // puts it back in the box).
        if (!this.stopped) queueMicrotask(() => { if (!this.isStreaming()) this.flushWaiting(); });
        break;

      case 'status':
        // What the assistant is doing while no text has arrived yet («Loading history…», «Finishing a background
        // job…»): shown under the answer being prepared. Emoji are Telegram's; the site draws its own dot.
        if (streamId && event.content && !STATUS_IGNORED.has(event.content)) {
          const status = String(event.content).replace(/^[^\p{L}\p{N}]+/u, '').trim();
          if (status) this.patch(streamId, { status });
        }
        break;

      case 'signal':
        // Machine events; the user-facing version arrives as a `notice` packet. «Add now» taken: its bubbles.
        if (event.event === 'chat.steer_taken') this.steered((event.data?.ids ?? []).map(String));
        // An order of the assistant to the characters on screen (docs/work/2026-12-22-mascot-game).
        if (event.event === 'mascot.stage' && event.data) this.mascot.perform([event.data as unknown as StageOrder]);
        break;

      case 'steer':
        // Not taken (the answer was ending): it stays waiting and goes as the next message.
        if (event.id && !event.accepted) {
          this.waiting.update(w => w.map(x => x.id === event.id ? { ...x, sent: false } : x));
          this.toast.show(tr('This answer cannot take it while it is being written: it goes as soon as the answer ends.'));
        }
        break;

      case 'notice':
        this.handleNotice(event);
        break;

      case 'question':
        this.setQuestion(event);
        break;

      case 'resume':
        // The answer to the assistant's own question goes on as the next message of the same chat.
        if (event.message && this.resumeTarget) {
          const t = this.resumeTarget;
          this.resumeTarget = null;
          void this.sendMessage(event.message, t.sessionId, t.mode, 'generic', t.context);
        }
        break;

      case 'needs_input':
        if (streamId && event.missing_fields?.length) {
          this.appendToStreaming(streamId, tr("\n<i>More data is needed: {0}</i>", event.missing_fields.join(', ')));
        }
        break;
    }
  }

  /** The answer broke off: what was already written stays, with the reason under it. */
  private failed(streamId: string | null, why: string): void {
    if (!streamId) { this.toast.error(why); return; }
    const written = this.messages().find(m => m.id === streamId)?.content.trim();
    this.finalizeStreaming(streamId, written ? null : why, undefined, undefined, !written);
    if (written) this.messages.update(msgs => msgs.map(m => m.id === streamId
      ? { ...m, notices: [...(m.notices ?? []), { id: uid(), kind: 'error', level: 'error', icon: 'alert', title: why, detail: '' }] } : m));
  }

  private setQuestion(event: ServerEvent): void {
    if (!event.question_id) return;
    const opts = (event.options || []).map(o => typeof o === 'string'
      ? { label: o, value: o }
      : { label: String(o.label ?? o.value ?? ''), value: String(o.value ?? o.label ?? '') });
    this.pendingQuestion.set({
      questionId: event.question_id,
      header: event.header || tr('Question'),
      prompt: event.prompt || '',
      kind: (event.kind || (opts.length ? 'single_choice' : 'free_text')) as PendingQuestion['kind'],
      options: event.kind === 'confirm' && !opts.length
        ? [{ label: tr('Yes'), value: 'yes' }, { label: tr('No'), value: 'no' }] : opts,
      required: event.required !== false,
      allowOther: !!event.allow_other,
      expiresAt: event.timeout_sec ? Date.now() + event.timeout_sec * 1000 : undefined,
    });
  }

  private handleQueuedAnswer(event: ServerEvent): void {
    const reply = noLeadEmoji(ChatService.answerHtml(event.reply));
    this.lateAnswers.update(n => n + 1);
    this.presence.answered(true);
    // Several queued messages answered together (v3 C): the reply goes under the last one.
    const ids = event.queue_ids?.length ? event.queue_ids : [event.queue_id];
    const last = ids[ids.length - 1];
    const waiting = this.messages().some(m => m.queuedId !== undefined && ids.includes(m.queuedId));
    if (waiting) {
      this.messages.update(msgs => msgs
        .filter(m => !(m.queuedId !== undefined && ids.includes(m.queuedId) && m.queuedId !== last))
        .map(m => m.queuedId === last
          ? { ...m, content: reply, queuedId: undefined, timestamp: new Date(), sessionId: event.session_id } : m));
      return;
    }
    // The answer of another conversation is not written in this one: it is read there.
    const here = this.injector.get(SessionService).sessionId();
    if (event.session_id && here && event.session_id !== here) {
      this.toast.show(tr('I answered a message that was waiting: you find it in its conversation.'));
      return;
    }
    // Page reloaded meanwhile: show the pair (Oracle saved it in the session history anyway).
    this.messages.update(msgs => [...msgs,
      { id: uid(), role: 'user', content: event.message || '', timestamp: new Date() },
      { id: uid(), role: 'assistant', content: reply, timestamp: new Date(), sessionId: event.session_id }]);
  }

  private handleNotice(event: ServerEvent): void {
    // A settings proposal decided from its chat card (e.g. a dashboard Hestia built): reload the WebUI's own config.
    const qid = String((event.data as Record<string, unknown> | undefined)?.['question_id'] ?? '');
    if (qid.startsWith('themis:')) {
      void import('../features/plugins/plugins.service').then(m => setTimeout(() => void this.injector.get(m.PluginsService).loadConfig(), 800));
    }
    // Something was done from the chat while a page is open next to it: the page shows it at once.
    if (event.kind === 'action.done') {
      void import('../features/plugins/plugins.service').then(m => setTimeout(() => this.injector.get(m.PluginsService).readAgain(), 800));
    }
    const n: ChatNotice = {
      id: uid(), kind: event.kind || 'info', level: event.level || 'info',
      icon: event.icon || 'info', emoji: event.emoji, title: event.title || tr('Info'),
      detail: event.detail || '', data: event.data,
    };
    if (!this.noticePrefs.allows(n)) return;
    const target = this.currentStreamingId() ?? this.lastAssistantId;
    if (target) {
      this.messages.update(msgs => msgs.map(m => m.id === target ? { ...m, notices: [...(m.notices ?? []), n] } : m));
    }
    if (this.noticePrefs.toast()) {
      const tone = n.level === 'error' ? 'danger' : n.level;
      this.toast.show(n.detail ? `${n.title}: ${n.detail}` : n.title, tone);
    }
  }

  private handleThinking(event: ServerEvent): void {
    // A step with nothing to show is not a step: no «Reasoning» block for an empty thought.
    const kind = event.action || 'reasoning';
    if (kind === 'reasoning' ? !(event.content || '').trim() : !event.tool) return;
    // The end of a tool takes the place of its start: one line for each thing done.
    const from = kind === 'tool_result'
      ? this.thinkingBuffer.findIndex(x => x.type === 'tool_call' && x.tool === event.tool && x.turn === (event.turn || 0)) : -1;
    if (from < 0) this.stepCounter++;
    const step: ThinkingStep = {
      stepNumber: from < 0 ? this.stepCounter : this.thinkingBuffer[from].stepNumber,
      type: (event.action as ThinkingStep['type']) || 'reasoning',
      content: kind === 'reasoning' ? event.content || '' : '',      // a tool's answer is in its metadata
      tool: event.tool,
      title: event.title,
      turn: event.turn || 0,
      metadata: event.metadata,
      isExpanded: false
    };

    if (from < 0) this.thinkingBuffer.push(step);
    else this.thinkingBuffer[from] = step;

    const streamId = this.currentStreamingId();
    if (streamId) {
      this.messages.update(msgs => msgs.map(m =>
        m.id === streamId
          ? { ...m, thinkingSteps: [...this.thinkingBuffer] }
          : m
      ));
    }
  }

  private handleAgent(event: ServerEvent): void {
    const label = tr(event.label || event.module || '');
    if (event.event === 'start') {
      this.handleThinking({ type: 'thinking', action: 'reasoning',
        content: tr('{0} at work: {1}', label, event.task || '') } as ServerEvent);
    } else if (event.event === 'tool' && event.tool) {
      this.handleThinking({ type: 'thinking', action: 'tool_result', tool: event.tool, title: event.title,
        metadata: { ok: event.ok, duration_ms: event.ms, ...(event.metadata ?? {}) } } as ServerEvent);
    } else if (event.event === 'end') {
      this.handleThinking({ type: 'thinking', action: 'reasoning',
        content: event.ok ? tr('{0}: done', label) : tr('{0}: failed', label) } as ServerEvent);
    }
  }

  /** Merges fields into one message (e.g. a change marked undone). */
  patch(id: string, fields: Partial<ChatMessage>): void {
    this.messages.update(msgs => msgs.map(m => m.id === id ? { ...m, ...fields } : m));
  }

  /** A file sent, as Oracle keeps it: «[File: name] words». */
  private static readonly FILE = /^\[File: ([^\]]*)\] ?/;
  private static sent(text = ''): Pick<ChatMessage, 'content' | 'files'> {
    const name = ChatService.FILE.exec(text)?.[1];
    return name === undefined ? { content: text } : { content: text.replace(ChatService.FILE, ''), files: [{ name }] };
  }

  /** Shows a past conversation (oldest first) instead of the current one; answers continue in it. */
  showHistory(items: HistoryItem[], sessionId: string): void {
    this.clearMessages();
    this.messages.set(items.filter(i => i.role === 'user' || i.role === 'assistant').map(i => ({
      id: uid(), role: i.role as 'user' | 'assistant', sessionId,
      ...(i.role === 'assistant' ? { content: noLeadEmoji(ChatService.answerHtml(i.content)) } : ChatService.sent(i.content)),
      timestamp: i.at ? new Date(i.at) : new Date(),
      ...(i.model ? { model: i.model } : {}),
      // the reasoning shown while it answered comes back with the answer
      ...(i.role === 'assistant' && i.steps?.length ? { thinkingSteps: this.stepsOf(i.steps) } : {}),
    })));
  }

  /** Saved reasoning frames → the steps of the block, built like the live ones (same rules, nothing shown twice). */
  private stepsOf(frames: ServerEvent[]): ThinkingStep[] {
    const keep = { buffer: this.thinkingBuffer, counter: this.stepCounter, streaming: this.currentStreamingId() };
    this.thinkingBuffer = [];
    this.stepCounter = 0;
    this.currentStreamingId.set(null);
    for (const f of frames) {
      if (f?.type === 'agent') this.handleAgent(f);
      else if (f?.type === 'thinking') this.handleThinking(f);
    }
    const steps = this.thinkingBuffer;
    this.thinkingBuffer = keep.buffer;
    this.stepCounter = keep.counter;
    this.currentStreamingId.set(keep.streaming);
    return steps;
  }

  /** Answers are kept as written by the model: markdown becomes HTML like a live answer. */
  private static answerHtml(text: string | undefined): string {
    return !/<[a-z][^>]*>/i.test(text || '') ? marked.parse(text || '', { gfm: true, async: false }) as string : text || '';
  }

  /**
   * The conversation on screen again from Archive, then the answer still running in it followed live (the page was
   * reloaded, reopened, or lost its connection). His message is saved when he sends it, so it is always there.
   */
  async resumeConversation(sessionId?: string): Promise<void> {
    const session = this.injector.get(SessionService);
    if (!sessionId) {
      if (!session.sessionId()) await session.load();
      sessionId = session.sessionId();
    }
    if (!sessionId) return;
    const r = await this.injector.get(PluginsService).call<{ items?: HistoryItem[] }>(
      'oracle', 'GET', `/api/ui/chats/${encodeURIComponent(sessionId)}/messages`, { query: { limit: 200 } });
    if (this.isStreaming()) return;              // he wrote meanwhile: his new turn owns the chat
    const items = r.ok ? r.data?.items ?? [] : [];
    if (items.length) this.showHistory(items, sessionId);
    this.attachPending = true;
    this.signalR.claim(this.channel);
    this.signalR.send({ type: 'attach', session_id: sessionId }).catch(() => { this.attachPending = false; });
  }

  /** Answer to `attach`: an answer still running gets its bubble back (its frames follow from the start); one that
   *  ended right in between gets its text under his message. */
  private onLive(event: ServerEvent): void {
    if (!this.attachPending) return;
    this.attachPending = false;
    if (this.isStreaming()) return;
    if (!event.running) queueMicrotask(() => { if (!this.isStreaming()) this.flushWaiting(); });
    if (!event.found) return;
    const asked = (event.user_message || '').trim();
    const msgs = this.messages();
    const last = msgs[msgs.length - 1];
    const hisIsLast = !!asked && last?.role === 'user' && last.content.trim() === asked;
    if (!event.running) {
      if (hisIsLast && event.text)
        this.messages.update(list => [...list, { id: uid(), role: 'assistant', sessionId: event.session_id,
          content: ChatService.answerHtml(event.text), timestamp: new Date() }]);
      return;
    }
    if (asked && !hisIsLast)
      this.messages.update(list => [...list, { id: uid(), role: 'user', content: asked, timestamp: new Date() }]);
    const same = this.running?.sessionId === event.session_id ? this.running : null;
    this.running = { sessionId: event.session_id || '', mode: same?.mode ?? '', model: same?.model ?? 'generic' };
    this.stopped = false;
    this.thinkingBuffer = [];
    this.stepCounter = 0;
    const streamId = uid();
    this.currentStreamingId.set(streamId);
    this.lastAssistantId = streamId;
    this.isStreaming.set(true);
    this.messages.update(list => [...list, { id: streamId, role: 'assistant', content: '', timestamp: new Date(),
      isStreaming: true, thinkingSteps: [] }]);
  }

  private appendToStreaming(streamId: string, text: string): void {
    this.messages.update(msgs => msgs.map(m =>
      m.id === streamId
        ? { ...m, content: m.content + text }
        : m
    ));
  }

  /** The owner reacts to one of Hestia's messages (same emoji again = take it away): shown at once, then told to
   *  Hestia so the next turn knows it. */
  async reactTo(messageId: string, emoji: string): Promise<void> {
    const msg = this.messages().find(m => m.id === messageId);
    if (!msg || msg.role !== 'assistant') return;
    const next = msg.reaction === emoji ? '' : emoji;
    this.patch(messageId, { reaction: next || undefined });
    try {
      await firstValueFrom(this.injector.get(HttpClient).post('/api/webui/chat/reaction',
        { emoji: next, text: String(msg.content || '').slice(0, 300) }));
    } catch {
      this.patch(messageId, { reaction: msg.reaction });   // not saved: back as it was
    }
  }

  private finalizeStreaming(streamId: string, content: string | null, domain?: string, sessionId?: string, error = false,
                            stopped = false): void {
    if (content) content = noLeadEmoji(content);
    this.messages.update(msgs => msgs.map(m =>
      m.id === streamId
        ? {
            ...m,
            content: content ?? (stopped && !m.content ? tr('Stopped.') : m.content),
            status: undefined,
            isStreaming: false,
            ...(error ? { error: true } : {}),
            domain: domain || m.domain,
            sessionId: sessionId || m.sessionId,
            thinkingSteps: [...this.thinkingBuffer]
          }
        : m
    ));

    if (this.currentStreamingId() === streamId) {
      this.currentStreamingId.set(null);
      this.isStreaming.set(false);
      this.pendingQuestion.set(null);
    }
  }
}

import { Injectable, inject, signal } from '@angular/core';
import * as signalR from '@microsoft/signalr';
import { HttpClient } from '@angular/common/http';
import { AuthService } from './auth.service';
import { phoneApp } from '../core/phone-app';
import { Subject, Observable } from 'rxjs';
import { ServerEvent, ClientMessage } from '../models/chat.models';
import { tr, localize } from '../core/i18n';

/** Raw Hermes push (snake_case, as Hermes sends it). */
export interface HermesPush { kind: 'notification' | 'update' | string; notification_id: string; [k: string]: unknown; }

@Injectable({ providedIn: 'root' })
export class SignalRService {
  private auth = inject(AuthService);
  private http = inject(HttpClient);
  private hub: signalR.HubConnection | null = null;
  private eventSubject = new Subject<ServerEvent>();
  private notificationSubject = new Subject<HermesPush>();

  connectionState = signal<'disconnected' | 'connecting' | 'connected'>('disconnected');
  events$: Observable<ServerEvent> = this.eventSubject.asObservable();
  /** Hermes pushes (notification / update), broadcast to every open browser. */
  notifications$: Observable<HermesPush> = this.notificationSubject.asObservable();

  /**
   * One stream per connection (ChatHub cancels the previous one): the chat that sent last
   * ("main" page chat or the "assistant" drawer) owns the events. Others ignore them.
   */
  activeChannel = 'main';
  private devicesSubject = new Subject<void>();
  /** A device asks to enter, or was answered: read the requests again. */
  devices$: Observable<void> = this.devicesSubject.asObservable();
  private claimSubject = new Subject<string>();
  private reconnectSubject = new Subject<void>();
  /** Fired after an automatic reconnect (pushes may have been missed meanwhile). */
  reconnected$: Observable<void> = this.reconnectSubject.asObservable();
  claims$: Observable<string> = this.claimSubject.asObservable();

  constructor() {
    // Back on the page (phone back from another app, laptop woken) after the connection gave up: connect again and
    // tell the listeners, so the chat follows again the answer still being written (2026-11-27-chat-turn-survives).
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState !== 'visible' || !this.hub) return;
      if (this.hub.state !== signalR.HubConnectionState.Disconnected) return;
      void this.connect().then(() => {
        if (this.hub?.state === signalR.HubConnectionState.Connected) this.reconnectSubject.next();
      });
    });
  }

  claim(channel: string): void {
    const prev = this.activeChannel;
    this.activeChannel = channel;
    if (prev !== channel) this.claimSubject.next(channel);
  }

  async connect(): Promise<void> {
    const token = this.auth.getToken();
    this.connectionState.set('connecting');

    this.hub = new signalR.HubConnectionBuilder()
      // The app: straight to the socket (no other transport fits it), each time with a new way in used once.
      .withUrl(phoneApp ? '/hubs/chat' : `/hubs/chat?access_token=${encodeURIComponent(token ?? '')}`,   // home network: empty is fine
        phoneApp ? { skipNegotiation: true, transport: signalR.HttpTransportType.WebSockets, accessTokenFactory: () => phoneApp!.ticket() } : {})
      // never gives up: an update or a night without network must not leave a dead page
      .withAutomaticReconnect({ nextRetryDelayInMilliseconds: c => [0, 2000, 5000, 10000][c.previousRetryCount] ?? 30000 })
      .configureLogging(signalR.LogLevel.Warning)
      .build();

    this.hub.on('ReceiveEvent', (event: ServerEvent) => {
      this.eventSubject.next(event);
    });

    this.hub.on('ReceiveNotification', (push: HermesPush) => {
      this.notificationSubject.next(localize(push));   // module texts (titles, actions) in the owner's language
    });

    this.hub.on('ReceiveDevices', () => this.devicesSubject.next());

    this.hub.onreconnecting(() => this.connectionState.set('connecting'));
    this.hub.onreconnected(() => { this.connectionState.set('connected'); this.reconnectSubject.next(); });
    this.hub.onclose(() => {
      this.connectionState.set('disconnected');
      // Closed by the site: this device was blocked or removed. The first refused request leads out (auth.interceptor).
      if (this.auth.getToken()) this.http.get('/api/webui/devices').subscribe({ error: () => undefined });
    });

    try {
      await this.hub.start();
      this.connectionState.set('connected');
    } catch (err) {
      this.connectionState.set('disconnected');
      console.error('SignalR connection failed:', err);
    }
  }

  /** Send and wait until the server has handled it (short actions). */
  async send(message: ClientMessage): Promise<void> {
    await this.ready();
    await this.hub!.invoke('SendMessage', message);
  }

  /** Send a message whose answer streams for a while: done as soon as it is sent. Waiting for the end (`invoke`)
   *  would fail when the connection drops, and an answer that goes on would look like a failed message. */
  async post(message: ClientMessage): Promise<void> {
    await this.ready();
    await this.hub!.send('SendMessage', message);
  }

  private get connectedNow(): boolean { return this.hub?.state === signalR.HubConnectionState.Connected; }

  private async ready(): Promise<void> {
    if (!this.connectedNow) {
      if (!this.hub || this.hub.state === signalR.HubConnectionState.Disconnected) {
        await this.connect();
      } else {
        // Connecting again right now (network back, update just finished): a few seconds of patience, not an error.
        for (let i = 0; i < 32 && !this.connectedNow; i++) await new Promise(r => setTimeout(r, 250));
      }
    }
    // Never drop silently: the caller marks the message as failed.
    if (!this.connectedNow) throw new Error(tr('Connection to the server not available'));
  }

  async disconnect(): Promise<void> {
    if (this.hub) {
      await this.hub.stop();
      this.connectionState.set('disconnected');
    }
  }
}

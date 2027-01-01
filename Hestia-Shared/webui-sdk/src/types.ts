/**
 * Hestia WebUI plugin contract (SDK v1) — what the WebUI gives a plugin element.
 * Full contract: docs/work/2026-10-17-client-plugins/SPEC.md §4.
 *
 * The WebUI creates the plugin's custom element and sets two properties before connecting it:
 *   el.host = HestiaHost   (what the plugin can do)
 *   el.ctx  = PluginContext (where it is: route params, widget params, size, theme)
 */

export type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'danger' | 'accent';
export type WidgetSize = 's' | 'm' | 'l' | 'xl';
export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export interface ApiResult<T = any> {
  status: number;          // HTTP status from the module (0 = offline / unreachable)
  ok: boolean;
  data: T;
  error?: string;          // a sentence for people, already translated (status 0 = offline, 502/503/504 = module not available)
  at?: number;             // when the copy of this device was taken, if that is what came
  old?: boolean;           // the copy is shown because nobody answers now
}

export interface Upload {
  name: string;
  mime: string;
  data_b64: string;        // ≤ 8 MB after on-device resize
  width?: number;
  height?: number;
}

export interface PluginContext {
  module: string;                    // 'scout'
  surface: 'page' | 'widget' | 'settings_panel';   // settings_panel: inside the module's own settings
  id: string;                        // local surface id ('houses', 'new')
  params: Record<string, string>;    // route params (':id') for pages, configured params for widgets
  query: Record<string, string>;     // page query string
  size?: WidgetSize;                 // widgets only
  title?: string;                    // widget title override
  theme: 'light' | 'dark';
  client: 'webui';
  phone: boolean;                    // < 861 px
}

export interface AssistantOpen {
  label: string;                     // chip the user sees
  hints?: Record<string, string | number>;   // compact key/values for Oracle (ids, dates)
  prompt?: string;
  suggestions?: string[];
}

export interface KeyValueStore {
  get<T = any>(key: string): Promise<T | undefined>;
  set(key: string, value: unknown): Promise<void>;
  delete(key: string): Promise<void>;
  keys(): Promise<string[]>;
  all<T = any>(): Promise<Array<[string, T]>>;
}

export type HostEvent = 'refresh' | 'theme' | 'visible' | 'hidden' | 'online' | 'offline' | 'read';      // 'read' = what could not be read changed (`host.missing`)

/** A mark made without network, still to be sent (`path` = the module's own address). */
export interface WaitingMark { method: string; path: string; query: Record<string, string>; body: any; at: string }

export interface HestiaHost {
  readonly sdk: '1';
  readonly module: string;
  /** Calls ITS OWN module through WebUI → Hub. Path must start with the manifest's api_prefix. */
  api<T = any>(method: HttpMethod, path: string, opts?: { query?: Record<string, any>; body?: unknown; optional?: boolean }): Promise<ApiResult<T>>;
  /** Something this page asked (without `optional`) could not be read: 'offline' = no network and no copy here, 'down' =
   *  the module does not answer. Then nothing is told as empty: `hxk-empty` and `hxk-state kind=empty` change their words
   *  by themselves, a page that writes «there is nothing» by hand asks this first. */
  missing?(): '' | 'offline' | 'down';
  /** Looks for Hestia and reads the page again. */
  readAgain?(): void;
  /** URL of an image served by its module (module answers {mime, data_b64}; the WebUI serves bytes). */
  image(path: string): string;
  /** Lets the user pick a photo/file, resizes images on the device (long side ≤ maxSide). */
  upload(opts?: { accept?: string; maxSide?: number; multiple?: boolean; capture?: boolean }): Promise<Upload[]>;
  /** Navigate inside the plugin ('case/123') or to another module's page ({module, page}). */
  navigate(page: string, params?: Record<string, string>, module?: string): void;
  link(page: string, params?: Record<string, string>, module?: string): string;
  /** Opens Settings on one central setting (its key, highlighted), or on this module's settings (no key):
   *  the shortcut to put next to a value the user can change there. */
  openSetting(key?: string): void;
  /** Opens the «Connections» page on one card (its id, e.g. 'comfyui' of this module, or '<module>.<id>' of another
   *  module, e.g. 'hecate.external_mcp'), or the whole list. `start`: its sign-in begins at once (a notice's button). */
  openConnection(id?: string, start?: boolean): void;
  toast(text: string, tone?: Tone, action?: { label: string; run: () => void }): void;
  confirm(title: string, text: string, opts?: { label?: string; danger?: boolean }): Promise<boolean>;
  assistant(open: AssistantOpen): void;
  /** Sends what the owner wrote in the page's box; the answer opens next to it (kit `hxk-say`). */
  say?(text: string, hints?: Record<string, string | number>): void;
  /** What is open on this page: its name as the owner reads it («The red coat», '' = the page itself) and the compact
   *  hints for the assistant. The chat opened from here has it attached. `hxk-say` tells it by itself (its `hints` and `about`). */
  here?(about: string, hints?: Record<string, string | number>): void;
  /** The site's own chat inside the page, on one thing of it: `el` is the page's element, that draws a `<slot name="chat">`.
   *  `session` = the thing (its conversation is found again there), `answered` = an answer ended, the data may have changed.
   *  Gives back how to take it away. An older WebUI lacks it: then keep `hxk-say`. */
  chat?(el: HTMLElement, opts: { session: string; hints?: Record<string, string | number>; placeholder?: string; answered?: () => void }): () => void;
  /** Where the assistant's figure sits while this element is on the page (kit `hxk-hero`). */
  seat?(el: HTMLElement | null): void;
  /** The page has a box at the bottom (kit `hxk-say` tells it by itself). */
  box?(): void;
  /** What the page lists in the side bar under its own name (folders, mailboxes): there is no second menu on a page.
   *  Kept until the page changes; call it again when something in it changes. */
  side?(sections: SideSection[]): void;
  /** Browser notification (asks permission once). Returns false when not allowed. */
  notify(title: string, body?: string, opts?: { tag?: string }): Promise<boolean>;
  /** Per-client preferences of this plugin (stored by the WebUI in its own settings). */
  readonly config: { get<T = any>(key: string, fallback?: T): T; set(key: string, value: unknown): Promise<void> };
  /** IndexedDB key/value store namespaced 'hestia.<module>.<name>' (offline data, sync queues). */
  store(name: string): KeyValueStore;
  /** The marks of this module that wait for the network, in the order of the taps. The page draws them as done: a tap
   *  that seems lost is made twice. Empty when nothing waits (an older WebUI may lack it: `host.waiting?.()`). */
  waiting?(): WaitingMark[];
  readonly online: boolean;
  on(event: HostEvent, cb: () => void): () => void;
  /** Tells the site what the owner just did (docs/work/2026-11-27-webui-rethink piece 4): the WebUI turns it into a
   *  short reaction of the assistant/mascot by fixed rules (no model). Kinds: `mood_logged` {score 1-5},
   *  `workout_done` {name?, records?}, `deadline_done` {title?}, `budget_over` {category?, over?}, `item_added` {what?}.
   *  `changed` = this module's data changed without a call of the page (a job finished): the site reads it again.
   *  Unknown kinds are ignored; optional (an older WebUI may lack it: call `host.event?.(…)`). */
  event?(kind: PageEventKind, data?: Record<string, unknown>): void;
}

export interface SideItem {
  label: string;
  icon?: string;
  count?: number;
  page?: string;                     // a page of this module ('documents'); without it, `run` answers the click
  run?: () => void;
  checked?: boolean;                 // a thing to show or hide: a tick of the given colour instead of the icon
  color?: string;
  query?: Record<string, string>;
  active?: boolean;
  depth?: number;                    // inset, for things inside others
}
export interface SideSection {
  label?: string;
  items: SideItem[];
  /** A small month: the day chosen, the days with something, what a click does (days are «YYYY-MM-DD»). */
  month?: { day: string; marked: string[]; pick: (day: string) => void };
}

export type PageEventKind = 'mood_logged' | 'workout_done' | 'deadline_done' | 'budget_over' | 'item_added' | (string & {});

/** Quick action chip returned by a dynamic `source` (§4.2b). */
export interface QuickChip {
  id: string;
  label: string;
  icon?: string;
  state?: 'todo' | 'done' | 'late';
  hint?: string;            // "2/3 this week"
  favorite?: boolean;
}

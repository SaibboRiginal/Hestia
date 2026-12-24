/** The app of phone and tablet (Hestia-WebUI/phone-app/hestia.js): there these same pages live at a fixed address and
 *  reach Hestia at home or from outside through it. `null` = the plain site. */
export interface PhoneApp {
  base: string;
  ready: Promise<void>;
  readonly place: 'home' | 'outside' | 'off';
  readonly home: string;
  readonly way: string | null;
  /** The way from outside is open now (told by Hestia at the last connection). */
  readonly open: boolean;
  readonly device: string;
  readonly bot: string;
  /** The link that opens the bot with «connect me» ready; '' = Telegram not linked. */
  readonly ask: string;
  look(): Promise<boolean>;
  /** Opens the way from outside while still at home; false = not ready yet. */
  prepare(): Promise<boolean>;
  key(): Promise<string>;
  recognised(id: string): Promise<void>;
  forget(): Promise<void>;
  ticket(): Promise<string>;
}

/** Where the app is published (GitHub Pages, .github/workflows/phone-app.yml). */
export const APP_URL = 'https://saibboriginal.github.io/Hestia/';

export const phoneApp: PhoneApp | null = (globalThis as { hestiaApp?: PhoneApp }).hestiaApp ?? null;

/** The page's path as the router knows it («/p/…»), wherever the site lives. */
export function pagePath(): string {
  return phoneApp && location.pathname.startsWith(phoneApp.base) ? '/' + location.pathname.slice(phoneApp.base.length) : location.pathname;
}

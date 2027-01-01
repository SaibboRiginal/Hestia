import { tr } from '../../core/i18n';

/**
 * The chapters of Settings and of its side bar (docs/work/2026-12-22-pages-redesign §3.6): what the owner wants to
 * change, never the module that holds it. «For you» = five chapters; «System» = five more, each with the pages of the
 * system that belong to it. Everything has one place: a setting goes to the first chapter whose `keys` start its key,
 * else to the one that lists its module; a space goes to «Your spaces», what is left to «Development».
 */
export interface Chapter {
  id: string; part: 'you' | 'system'; label: string; icon: string; help: string;
  /** Sections of the personal settings (personal-rows.ts) shown here. */
  personal: string[];
  keys?: string[];
  modules?: string[];
  /** Pages of the system listed under this entry of the side bar (page ids), in order. */
  pages?: string[];
  /** Rows of the first page of Settings: personal row ids and setting keys. */
  main?: string[];
}

export const CHAPTERS: Chapter[] = [
  { id: 'you', part: 'you', label: tr('You'), icon: 'user', help: tr('Who you are, where you live, how we call each other.'), personal: ['you', 'units'],
    main: ['themis.personal.owner_call', 'themis.personal.assistant_name', 'themis.personal.language', 'themis.personal.places'] },
  { id: 'notices', part: 'you', label: tr('Notices'), icon: 'bell', help: tr('When and how I write to you.'), personal: ['messages'],
    keys: ['athena.talk.', 'athena.recap.', 'chronos.reminders.', 'chronos.sync.notify_new'], modules: ['hermes', 'telegram'],
    main: ['athena.talk.eagerness', 'athena.talk.max_per_day', 'push', 'notice_mode'] },
  { id: 'voice', part: 'you', label: tr('Voice and answers'), icon: 'mic', help: tr('How I talk and how I answer.'), personal: ['assistant', 'session'],
    modules: ['echo'], main: ['tone', 'thinking', 'oracle.chat.mode'] },
  { id: 'look', part: 'you', label: tr('Look'), icon: 'palette', help: tr('Colours, shapes, special days, who lives on the site.'), personal: ['look'],
    modules: ['aphrodite'], pages: ['aphrodite.look'], main: ['look', 'assistant_figure', 'pet'] },
  { id: 'spaces', part: 'you', label: tr('Your spaces'), icon: 'grid', help: tr('What each space may do, and which ones you see.'), personal: ['plugin'], modules: ['chronos'] },
  { id: 'health', part: 'system', label: tr('How it is going'), icon: 'heart', help: tr('Checks, limits and repairs.'), personal: [],
    modules: ['argus', 'hub'], pages: ['app.system', 'app.setup', 'argus.health', 'argus.performance', 'hub.map', 'hephaestus.repairs'] },
  { id: 'models', part: 'system', label: tr('Models and usage'), icon: 'brain', help: tr('Who thinks for me, and how much it uses.'), personal: [],
    modules: ['oracle', 'mcp', 'atlas'], pages: ['oracle.models', 'oracle.brain', 'echo.voice', 'mcp.commands'] },
  { id: 'links', part: 'system', label: tr('Connections'), icon: 'link', help: tr('Accounts, devices and services.'), personal: [],
    keys: ['chronos.sync.'], modules: ['hecate', 'iris'], pages: ['app.connections', 'app.computers', 'app.devices', 'app.download'] },
  { id: 'copies', part: 'system', label: tr('Updates and copies'), icon: 'refresh', help: tr('New versions, copies of your data, export and import.'), personal: ['transfer'],
    modules: ['archive', 'themis', 'webui'], pages: ['app.updates'] },
  { id: 'dev', part: 'system', label: tr('Development'), icon: 'code', help: tr('How I think on my own and how I improve.'), personal: [],
    keys: ['chronos.presence.'], modules: ['hephaestus', 'metis', 'athena'],
    pages: ['hephaestus.development', 'metis.improvement', 'athena.thoughts', 'chronos.agenda', 'themis.log'] },
];

export const chapter = (id: string): Chapter | undefined => CHAPTERS.find(c => c.id === id);
export const chapterOfSection = (section: string): string => CHAPTERS.find(c => c.personal.includes(section))?.id ?? '';
/** Chapter of a system page: the one that lists it, a new one goes to «Development». */
export const chapterOfPage = (pageId: string): string => CHAPTERS.find(c => c.pages?.includes(pageId))?.id ?? 'dev';
/** Chapter of a module (its panels, a shortcut to «the settings of…»). `space` = the module is one of the owner's spaces. */
export function chapterOfModule(module: string, space: boolean): string {
  return CHAPTERS.find(c => c.modules?.includes(module))?.id ?? (space ? 'spaces' : 'dev');
}
/** Chapter of a setting. */
export function chapterOfKey(key: string, module: string, space: boolean): string {
  let best = '', at = '';
  for (const c of CHAPTERS) for (const k of c.keys ?? []) if (key.startsWith(k) && k.length > best.length) { best = k; at = c.id; }
  return at || chapterOfModule(module, space);
}

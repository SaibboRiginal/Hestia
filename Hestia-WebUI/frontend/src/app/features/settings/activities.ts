import { tr } from '../../core/i18n';

/** The System part of Settings is split by what you want to change, not by module (2026-12-14 settings cleanup,
 *  Marko: System chapters by activity). A core module belongs to one activity; one not listed goes to
 *  «Other». Order = order of the chapters. */
export interface Activity { id: string; label: string; icon: string; modules: string[]; }

export const ACTIVITIES: Activity[] = [
  { id: 'brain', label: tr('Brain and models'), icon: 'brain', modules: ['oracle', 'mcp', 'atlas'] },
  { id: 'voice', label: tr('Voice'), icon: 'mic', modules: ['echo'] },
  { id: 'notify', label: tr('Notifications and messages'), icon: 'bell', modules: ['hermes', 'iris', 'telegram'] },
  { id: 'calendar', label: tr('Calendar and accounts'), icon: 'calendar', modules: ['chronos', 'hecate'] },
  { id: 'thoughts', label: tr('Thoughts and proposals'), icon: 'sparkle', modules: ['athena', 'metis'] },
  { id: 'repair', label: tr('Maintenance and repairs'), icon: 'pulse', modules: ['argus', 'hub'] },
  { id: 'dev', label: tr('Development'), icon: 'code', modules: ['hephaestus'] },
  { id: 'data', label: tr('Data and security'), icon: 'folder', modules: ['archive', 'themis', 'webui'] },
];
const OTHER: Activity = { id: 'other', label: tr('Other'), icon: 'puzzle', modules: [] };

export function activityOf(module: string): Activity {
  return ACTIVITIES.find(a => a.modules.includes(module)) ?? OTHER;
}
export function activityOrder(module: string): number {
  const i = ACTIVITIES.findIndex(a => a.modules.includes(module));
  return i < 0 ? ACTIVITIES.length : i;
}

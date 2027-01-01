import { tr } from '../../core/i18n';

export interface ComputerNode {
  id: string; name: string; role: string; address: string; joined_at: number; last_seen: number | null;
  online: boolean; modules: { name: string; online: boolean }[];
}
export interface HomeHardware { os?: string; model?: string; gpu?: string; vram_gb?: number; ram_gb?: number; lan_ip?: string; }
export interface ComputersState { this: { role: string; hardware: HomeHardware }; nodes: ComputerNode[]; brain_on: string; }

/** The helper this browser runs on: known when it was linked from here. */
export const HERE = 'hestia.helper';

/** What it does, in plain words: people never read the name of a module. */
const JOB: Record<string, string> = {
  atlas: tr('reads sites and listings'), echo: tr('listens and speaks'), metis: tr('trains the models'),
};

export function jobsOf(n: ComputerNode): string {
  const names = n.modules.filter(m => m.online).map(m => JOB[m.name]).filter(Boolean);
  return [...new Set(names)].join(', ') || tr('f::linked');
}

/** Just linked is not «off»: what it lends takes a few minutes to switch on. */
export function stateOf(n: ComputerNode): 'on' | 'starting' | 'off' {
  return n.online ? 'on' : Date.now() / 1000 - n.joined_at < 900 ? 'starting' : 'off';
}

/** The computer she lives on, as the owner calls it. */
export function homeName(h: HomeHardware): string {
  return /raspberry/i.test(h.model ?? '') ? tr('{assistant} lives on the Raspberry') : tr('{assistant} lives on the computer where you installed her');
}

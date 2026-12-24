import { Injectable, computed, inject } from '@angular/core';
import { OwnerPrefsService } from '../core/prefs/owner-prefs.service';
import { ChatNotice } from '../models/chat.models';

/** How system notices (Oracle `notice` packets) are shown. The same on every device, part of the owner's look. */
export type NoticeMode = 'inline' | 'toast' | 'both' | 'important' | 'hidden';
export type NoticeStyle = 'compact' | 'rich';
export type NoticeGroup = 'memory' | 'actions' | 'subscriptions' | 'other';

export interface NoticePrefs { mode: NoticeMode; style: NoticeStyle; groups: Record<NoticeGroup, boolean>; }

const DEFAULTS: NoticePrefs = { mode: 'inline', style: 'compact', groups: { memory: true, actions: true, subscriptions: true, other: true } };

export function noticeGroup(kind: string): NoticeGroup {
  return kind.startsWith('memory.') ? 'memory' : kind.startsWith('action.') ? 'actions'
    : kind.startsWith('subscription.') ? 'subscriptions' : 'other';
}

@Injectable({ providedIn: 'root' })
export class NoticePrefsService {
  private look = inject(OwnerPrefsService);
  readonly prefs = computed<NoticePrefs>(() => {
    const { mode, style, groups } = this.look.get('notices');
    return { mode: mode ?? DEFAULTS.mode, style: style ?? DEFAULTS.style, groups: { ...DEFAULTS.groups, ...(groups ?? {}) } };
  });

  update(p: Partial<NoticePrefs>) {
    const cur = this.prefs();
    this.look.patch('notices', { ...cur, ...p, groups: { ...cur.groups, ...(p.groups ?? {}) } });
  }
  reset() { this.update({ ...DEFAULTS, groups: { ...DEFAULTS.groups } }); }

  /** Notice passes the group/importance filter (errors always pass unless hidden). */
  allows(n: ChatNotice, p = this.prefs()): boolean {
    if (p.mode === 'hidden') return false;
    if (!p.groups[noticeGroup(n.kind)] && n.level !== 'error') return false;
    if (p.mode === 'important') return n.level === 'warning' || n.level === 'error' || n.kind.startsWith('action.');
    return true;
  }
  inline(p = this.prefs()) { return p.mode === 'inline' || p.mode === 'both' || p.mode === 'important'; }
  toast(p = this.prefs()) { return p.mode === 'toast' || p.mode === 'both'; }
}

import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { Router } from '@angular/router';
import { Place, Shows, Thing, ThinkingStep } from '../../models/chat.models';
import { PluginsService } from '../plugins/plugins.service';
import { ButtonComponent, IconComponent } from '../../ui';
import { tr, TrPipe } from '../../core/i18n';

/** What an answer found that can be looked at or opened: one for each tool, the last reading of a thing wins. */
export function thingsOf(steps: ThinkingStep[] | undefined): Shows[] {
  const seen = new Map<string, Shows>();
  for (const s of steps ?? []) {
    const x = s.metadata?.shows;
    if (!x || !(x.items?.some(i => i.open || i.url || i.image) || x.open || x.image || x.images?.length || x.files?.length)) continue;
    seen.delete(x.title);
    seen.set(x.title, x);
  }
  return [...seen.values()].slice(-4);
}

/** The address on the site of a place of a module; empty when that page is not there (module off, page hidden). */
export function hrefOf(plugins: PluginsService, place: Place | undefined, service: string | undefined): string {
  const module = place?.module || service || '';
  if (!module) return '';
  const first = plugins.allPages().filter(p => p.module === module && !p.detail && !p.parent).sort((a, b) => a.order - b.order)[0];
  if (!place?.page) return first ? plugins.link(module, first.local_id) : '';
  return plugins.matchPage(module, place.page) ? plugins.link(module, place.page, place.params) : '';
}

const pictures = (x: Shows): string[] => [...new Set([x.image, ...(x.images ?? []), ...(x.items ?? []).map(i => i.image)].filter((u): u is string => !!u))];

/**
 * <hx-answer-things [things]="thingsOf(m.thinkingSteps)" (look)="…" /> — the buttons under an answer that open what the
 * assistant found, each with its preview (the first pictures, or how many things are in it).
 */
@Component({
  selector: 'hx-answer-things',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (x of things(); track x.title) {
      <button type="button" class="card" (click)="look.emit(x)">
        @if (pics(x); as p) {
          @if (p.length) { <span class="pics" [attr.data-n]="p.length > 2 ? 3 : p.length" aria-hidden="true">@for (u of p.slice(0, 3); track u) { <img [src]="u" alt="" loading="lazy" (error)="gone($event)"> }</span> }
          @else { <span class="ic"><hx-icon [name]="icon(x)" [size]="20" /></span> }
        }
        <span class="t"><b>{{ x.title }}</b><small>{{ x.subtitle || count(x) }}</small></span>
        <span class="go">{{ "alt::Open" | tr }}</span>
      </button>
    }`,
  styles: [`
    :host { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; } :host:empty { display: none; }
    .card { display: flex; align-items: center; gap: 12px; min-height: 62px; max-width: 420px; flex: 1 1 290px; padding: 8px 14px 8px 8px; text-align: left; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); transition: border-color var(--dur-fast), background var(--dur-fast); }
    .card:hover { border-color: var(--accent); background: var(--surface-2); }
    .pics { display: grid; gap: 2px; width: 84px; height: 56px; flex: none; border-radius: var(--radius-md); overflow: hidden; background: var(--surface-2); }
    .pics[data-n="2"] { grid-template-columns: 1fr 1fr; } .pics[data-n="3"] { grid-template-columns: 2fr 1fr; grid-template-rows: 1fr 1fr; } .pics[data-n="3"] img:first-child { grid-row: span 2; }
    img { width: 100%; height: 100%; object-fit: cover; min-width: 0; min-height: 0; }
    .ic { width: 46px; height: 46px; flex: none; display: grid; place-items: center; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); }
    .t { flex: 1; min-width: 0; } .t b { display: block; font-weight: 600; font-size: 14px; line-height: 1.3; } .t small { display: block; color: var(--text-3); font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .go { font-size: 13px; font-weight: 600; color: var(--accent); }
  `],
})
export class AnswerThingsComponent {
  private plugins = inject(PluginsService);
  readonly things = input.required<Shows[]>();
  readonly look = output<Shows>();
  readonly pics = pictures;
  count(x: Shows): string { const n = x.count ?? x.items?.length ?? 0; return n ? (n === 1 ? tr('1 thing') : tr('{0} things', n)) : ''; }
  icon(x: Shows): string { return this.plugins.allPages().find(p => p.module === (x.open?.module || x.service) && !p.detail)?.icon || 'list'; }
  gone(e: Event): void { (e.target as HTMLElement).style.visibility = 'hidden'; }
}

/** <hx-things-view [x]="shows" /> — what was found, to look at: pictures, things with their links, the page with all of it. */
@Component({
  selector: 'hx-things-view',
  imports: [NgTemplateOutlet, TrPipe, ButtonComponent, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (x(); as x) {
      @if (!small() && loose().length) { <div class="album">@for (u of loose(); track u) { <a [href]="u" target="_blank" rel="noopener"><img [src]="u" alt="" loading="lazy" (error)="gone($event)"></a> }</div> }
      @for (l of x.lines ?? []; track $index) { <p>{{ l }}</p> }
      @if (x.items?.length) {
        <ul>
          @for (i of x.items; track $index) {
            <li>
              @if (at(i); as u) { <a [href]="u" (click)="go($event, u)" [attr.target]="u.startsWith('/') ? null : '_blank'" rel="noopener"><ng-container [ngTemplateOutlet]="row" [ngTemplateOutletContext]="{ $implicit: i, link: true }" /></a> }
              @else { <div class="a"><ng-container [ngTemplateOutlet]="row" [ngTemplateOutletContext]="{ $implicit: i }" /></div> }
            </li>
          }
        </ul>
        @if ((x.count ?? 0) > (x.items?.length ?? 0)) { <p class="more">{{ "And {0} more." | tr: (x.count ?? 0) - (x.items?.length ?? 0) }}</p> }
      }
      @if (x.footer) { <p class="more">{{ x.footer }}</p> }
      @if (all()) { <a hx-btn variant="primary" size="sm" icon="external" class="all" [href]="all()" (click)="go($event, all())">{{ "Open the page" | tr }}</a> }
    }
    <ng-template #row let-i let-link="link">
      @if (i.image && !small()) { <img class="pic" [src]="i.image" alt="" loading="lazy" (error)="gone($event)"> } @else { <span class="dot" [attr.data-tone]="i.tone"></span> }
      <span class="t"><b>{{ i.title }}</b>@if (i.meta?.length) { <small>{{ i.meta.join(' · ') }}</small> }</span>
      @if (link) { <hx-icon name="chevron-right" [size]="15" /> }
    </ng-template>`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 8px; font-size: 13.5px; }
    p { margin: 0; color: var(--text-2); } .more { font-size: 12.5px; color: var(--text-3); }
    .album { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 6px; } .album img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: var(--radius-md); display: block; }
    ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
    li > * { display: flex; align-items: center; gap: 11px; min-height: 40px; padding: 5px 8px; margin: 0 -8px; border-radius: var(--radius-md); color: var(--text); text-decoration: none; }
    a:hover { background: var(--surface-2); }
    .pic { width: 74px; height: 56px; object-fit: cover; border-radius: var(--radius-md); flex: none; background: var(--surface-2); }
    .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--text-3); flex: none; }
    .dot[data-tone=success] { background: var(--success); } .dot[data-tone=warning] { background: var(--warning); } .dot[data-tone=danger] { background: var(--danger); } .dot[data-tone=info] { background: var(--info, var(--accent)); }
    .t { flex: 1; min-width: 0; } .t b { display: block; font-weight: 500; line-height: 1.35; overflow-wrap: anywhere; } .t small { display: block; color: var(--text-3); font-size: 12.5px; }
    li hx-icon { color: var(--text-3); flex: none; } .all { align-self: flex-start; margin-top: 4px; }
  `],
})
export class ThingsViewComponent {
  private plugins = inject(PluginsService);
  private router = inject(Router);
  readonly x = input.required<Shows>();
  /** Inside a step of the conversation: no pictures. */
  readonly small = input(false);
  /** A page of the site was opened from here. */
  readonly left = output<void>();
  /** Pictures that belong to no single thing. */
  readonly loose = computed(() => { const own = new Set((this.x().items ?? []).map(i => i.image)); return pictures(this.x()).filter(u => !own.has(u)); });
  readonly all = computed(() => hrefOf(this.plugins, this.x().open, this.x().service));
  at(i: Thing): string { return (i.open ? hrefOf(this.plugins, i.open, this.x().service) : '') || i.url || ''; }
  go(e: MouseEvent, url: string): void {
    if (!url.startsWith('/') || e.ctrlKey || e.metaKey || e.button) return;
    e.preventDefault();
    void this.router.navigateByUrl(url);
    this.left.emit();
  }
  gone(e: Event): void { (e.target as HTMLElement).style.visibility = 'hidden'; }
}

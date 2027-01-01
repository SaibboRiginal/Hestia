import { HttpClient } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, OnDestroy, inject, signal } from '@angular/core';
import { TrPipe } from '../core/i18n';
import { IconComponent } from '../ui';

interface Arriving { arriving: boolean; done: number; total: number; }

/** A new home is used while the installer still downloads the other modules (dossier 2027-01-01-everything-from-the-page):
 *  how many are here. One question at the start; it asks again only while something is arriving. */
@Component({
  selector: 'hx-arriving',
  imports: [IconComponent, TrPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (now(); as n) { <p role="status"><hx-icon name="download" [size]="16" tone="accent" />{{ 'The other spaces are arriving, {0} of {1}' | tr:n.done:n.total }}</p> }`,
  styles: `p { margin: 0; padding: 8px 16px; display: flex; gap: 8px; align-items: center; justify-content: center; font-size: 14px; color: var(--text-2); background: var(--surface); border-bottom: 1px solid var(--border); }`,
})
export class ArrivingComponent implements OnDestroy {
  private readonly http = inject(HttpClient);
  private timer = 0;
  readonly now = signal<Arriving | null>(null);

  constructor() { this.look(); }

  ngOnDestroy(): void { clearTimeout(this.timer); }

  private look(): void {
    this.http.get<Arriving>('/api/webui/setup/arriving').subscribe({
      next: a => { this.now.set(a.arriving ? a : null); if (a.arriving) this.timer = window.setTimeout(() => this.look(), 8000); },
      error: () => { if (this.now()) this.timer = window.setTimeout(() => this.look(), 15000); },
    });
  }
}

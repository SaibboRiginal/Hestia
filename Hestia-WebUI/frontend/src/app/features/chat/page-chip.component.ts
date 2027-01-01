import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { TrPipe } from '../../core/i18n';
import { ChatDoorService } from '../../services/chat-door.service';
import { IconComponent } from '../../ui';

/** The page attached to the conversation, to take off with its X: the writing bar and «Talk» show the same one. */
@Component({
  selector: 'hx-page-chip',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (door.attached(); as p) {
      <span class="chip" [title]="'The page you are on: I know what is open on it' | tr">
        <hx-icon [name]="p.icon" [size]="15" /><span>{{ p.label }}</span>
        <button type="button" (click)="door.detach()" [attr.aria-label]="('alt::Remove' | tr) + ': ' + p.label" [title]="'alt::Remove' | tr"><hx-icon name="x" [size]="13" /></button>
      </span>
    }`,
  styles: [`
    :host { display: flex; min-width: 0; }
    .chip { display: inline-flex; align-items: center; gap: 8px; max-width: 100%; height: 34px; padding: 0 5px 0 11px; border-radius: var(--radius-full); background: var(--chip, var(--surface-2)); color: inherit; font-size: 13px; font-weight: 500; }
    .chip > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .chip > hx-icon { color: var(--chip-icon, var(--accent)); flex: none; }
    button { position: relative; flex: none; width: 24px; height: 24px; min-height: 0; border-radius: 50%; display: grid; place-items: center; opacity: .75; } button:hover { opacity: 1; background: color-mix(in srgb, currentColor 14%, transparent); }
    button::after { content: ''; position: absolute; inset: -10px; }
  `],
})
export class PageChipComponent { readonly door = inject(ChatDoorService); }

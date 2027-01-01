import { ChangeDetectionStrategy, Component, inject, input } from '@angular/core';
import { MascotService } from '../../services/mascot.service';
import { WriteBarComponent } from '../chat/write-bar.component';

/** The writing bar inside a page. On the home and on the day the answer comes in the small chat next to the assistant;
 *  with a `session` (the chat inside a page) it is written there. */
@Component({
  selector: 'hx-write-box',
  imports: [WriteBarComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '<hx-write-bar [hint]="hint()" [session]="session()" [context]="context()" (sent)="sent()" />',
  styles: [':host { display: block; }'],
})
export class WriteBoxComponent {
  readonly hint = input('');
  readonly session = input('');
  readonly context = input('');
  private mascot = inject(MascotService);
  sent(): void { if (!this.session()) this.mascot.chatOpen.set(true); }
}

import { Component, effect, inject } from '@angular/core';
import { Router, RouterOutlet } from '@angular/router';
import { AuthService } from './services/auth.service';
import { ThemeService } from './core/theme/theme.service';
import { DialogHostComponent, ToastHostComponent } from './ui/overlays';
import { TooltipService } from './ui/tooltip';
import { BoardElement, startBoards } from './ui/board';
import { OwnerPrefsService } from './core/prefs/owner-prefs.service';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, ToastHostComponent, DialogHostComponent],
  // Messages and questions live here, not in the shell: the guided setup and the sign-in are outside it.
  template: `<router-outlet /><hx-toast-host /><hx-dialog-host />`,
})
export class AppComponent {
  private auth = inject(AuthService);
  private router = inject(Router);
  // Instantiated at boot so the theme is applied before the first page renders.
  private theme = inject(ThemeService);

  private prefs = inject(OwnerPrefsService);

  constructor() {
    startBoards({
      get: key => this.prefs.get('boards')[key] ?? {},
      set: (key, value) => { const { [key]: _, ...rest } = this.prefs.get('boards'); this.prefs.set('boards', value ? { ...rest, [key]: value } : rest); },
    });
    effect(() => { this.prefs.get('boards'); for (const b of BoardElement.all) b.load(); });      // arranged on another device
    inject(TooltipService).init();   // one tooltip for every title on the site, plugins included
    const t = new URLSearchParams(window.location.search).get('token');
    if (t) {
      void this.auth.login(t).then(ok => {
        history.replaceState({}, '', '/');
        this.router.navigate([ok ? '/' : '/login']);
      });
    }
  }
}

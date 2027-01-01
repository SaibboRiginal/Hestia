import { Routes } from '@angular/router';
import { authGuard } from './guards/auth.guard';
import { setupGuard } from './guards/setup.guard';
import { APP_MODULES } from './app.modules';
import { ShellComponent } from './layout/shell.component';
import { pluginPageMatcher } from './features/plugins/plugin-routes';
import { assistantName, tr } from './core/i18n';

export const routes: Routes = [
  { path: 'login', loadComponent: () => import('./features/login/login-page.component').then(m => m.LoginPageComponent) },
  // Guided setup after the install (docs/work/2026-10-30-one-click-setup §4.2): full screen, outside the shell.
  // The address is the same in every language (the installer prints it); the old Italian one still works.
  { path: 'setup', canActivate: [authGuard], title: tr('Setup · {assistant}'),
    loadComponent: () => import('./features/setup/setup-page.component').then(m => m.SetupPageComponent) },
  { path: 'welcome', redirectTo: 'setup' },
  // No guard: the microphone is missing also on a device that is still asking to enter.
  { path: 'secure', loadComponent: () => import('./features/connection/secure-page.component').then(m => m.SecurePageComponent), title: tr('Safe address · {assistant}') },
  // No guard: the computer to link writes only its code and is never a recognised device.
  { path: 'link', data: { alone: true }, loadComponent: () => import('./features/computers/link-computer.component').then(m => m.LinkComputerComponent), title: tr('Link a computer · {assistant}') },
  {
    path: '',
    component: ShellComponent,
    canActivate: [authGuard, setupGuard],
    children: [
      ...APP_MODULES.map(m => ({ path: m.path, loadComponent: m.load, title: `${m.label} · ${assistantName()}` })),
      // Built-in pages that moved into their module as plugins (old links, bookmarks, ?task=… keep working).
      { path: 'notifications', redirectTo: '/p/hermes/notifications' },
      { path: 'commands', redirectTo: '/p/mcp/commands' },
      { path: 'forge', redirectTo: '/p/hephaestus/development' },
      { path: 'documents', redirectTo: '/p/oracle/documents' },
      { path: 'calendar', redirectTo: '/p/chronos/agenda' },
      { path: 'download', loadComponent: () => import('./features/downloads/downloads-page.component').then(m => m.DownloadsPageComponent), title: tr('Downloads · {assistant}') },
      { path: 'updates', loadComponent: () => import('./features/updates/updates-page.component').then(m => m.UpdatesPageComponent), title: tr('Updates · {assistant}') },
      { path: 'computers', loadComponent: () => import('./features/computers/computers-page.component').then(m => m.ComputersPageComponent), title: tr('Computers and phones · {assistant}') },
      { path: 'computers/link', loadComponent: () => import('./features/computers/link-computer.component').then(m => m.LinkComputerComponent), title: tr('Link a computer · {assistant}') },
      { path: 'machines', redirectTo: 'computers' },
      { path: 'connections', loadComponent: () => import('./features/connections/connections-page.component').then(m => m.ConnectionsPageComponent), title: tr('Connections · {assistant}') },
      { path: 'connection', loadComponent: () => import('./features/connection/connection-page.component').then(m => m.ConnectionPageComponent), title: tr('Connection · {assistant}') },
      { path: 'devices', loadComponent: () => import('./features/devices/devices-page.component').then(m => m.DevicesPageComponent), title: tr('Devices and access · {assistant}') },
      { path: 'p/webui/devices', redirectTo: 'devices' },   // the link of the notice «A new device asks to enter»
      { path: 'p/hecate/devices', redirectTo: 'connections' },
      { path: 'spaces', loadComponent: () => import('./features/spaces/spaces-page.component').then(m => m.SpacesPageComponent), title: tr('Spaces · {assistant}') },
      { path: 'system', loadComponent: () => import('./features/system/system-page.component').then(m => m.SystemPageComponent), title: tr('System · {assistant}') },
      { path: 'd/:id', loadComponent: () => import('./features/plugins/dashboard-page.component').then(m => m.DashboardPageComponent), title: tr('Dashboard · {assistant}') },
      { matcher: pluginPageMatcher, loadComponent: () => import('./features/plugins/plugin-page.component').then(m => m.PluginPageComponent), title: assistantName() },
      { path: '', pathMatch: 'full' as const, redirectTo: 'today' },
    ],
  },
  { path: '**', redirectTo: '' },
];

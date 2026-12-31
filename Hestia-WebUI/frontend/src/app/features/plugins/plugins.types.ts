/** Client plugins as the WebUI sees them (Hub catalog, client=webui). SPEC docs/work/2026-10-17-client-plugins §4. */

export type WidgetSize = 's' | 'm' | 'l' | 'xl';

export interface PluginModule {
  module: string;
  title: string;
  icon: string;
  color: string;
  description: string;
  version: string;
  online: boolean;
  kind?: 'domain' | 'core';  // core = system module, shown under «System» in the sidebar
}

interface Contribution {
  id: string;            // "<module>.<local id>"
  local_id: string;
  module: string;
  label: string;
  icon?: string;
  online: boolean;
}

export interface PluginPage extends Contribution {
  element: string;
  order: number;
  parent: string;        // local id of the parent page ('' = top level)
  detail: boolean;       // opened from an item ('case/:id'), no sidebar entry
  help?: string;
  badge?: { source: string; field: string } | null;   // GET under api_prefix → number shown next to the entry
  /** Where it lives in the navigation: space · agenda · assistant · notifications · system ('' = from the module kind). */
  place?: string;
  /** Its name in the list of its own space, when `label` names the whole space. */
  inside?: string;
  /** Its living card on the home (hestia_common.tiles): GET `source` → TileView; rank 0 = only if the owner adds it. */
  tile?: { source: string; rank: number } | null;
}

export interface ParamSpec { type: string; label: string; default?: unknown; options?: string[]; }

export interface PluginWidget extends Contribution {
  element: string;
  sizes: WidgetSize[];
  size: WidgetSize;
  auto: boolean;
  params: Record<string, ParamSpec>;
  open_page: string;
  help?: string;
}

export interface QuickActionDef extends Contribution {
  method: string;
  path: string;
  group: string;
  source: string;
  confirm: string | null;
  undo: { method: string; path: string } | null;
  params: Record<string, ParamSpec>;
  favorite: boolean;
  order: number;
}

/** A panel shown inside the module's own settings (Settings → System → <module>), e.g. the backup history. */
export interface PluginSettingsPanel extends Contribution {
  element: string;
  order: number;
  help?: string;
}

/** An external service a module links (hestia_common.connections): the live state comes from `source`. */
export interface PluginConnection extends Contribution {
  what: string;
  group: 'account' | 'device' | 'home_service' | string;
  keywords: string[];
  in_setup: boolean;
  order: number;
  source: string;        // GET under the module's api_prefix → {items}
}

/** A search provider (catalog type «search», hestia_common.search): GET path?q=&limit= → {items: SearchHit[]}. */
export interface PluginSearch extends Contribution {
  path: string;
  icon: string;
  order: number;
}
/** One result of a provider: `link` = a page of the module («person/12») or `chat:<session_id>`. */
/** An entry a page puts in the side bar (SDK `SideItem`, link resolved). */
export interface SideLink { label: string; icon?: string; count?: number; link: string; query: Record<string, string>; active?: boolean; depth?: number;
  run?: () => void; checked?: boolean; color?: string; }
export interface SideMonth { day: string; marked: string[]; pick: (day: string) => void; }
export interface SideGroup { label?: string; items: SideLink[]; month?: SideMonth; }

export interface SearchHit { title: string; hint: string; icon: string; link: string; }

/** What opens from the rows of a list (`hestia_common.plugin_client.each_of`). */
export interface Each { source: string; rows: string; take: string[]; pictures?: string[]; where?: Record<string, unknown> }
export interface PluginBundle { id: string; module: string; entry: string; api_prefix: string; sdk: string; version: string; online: boolean;
  /** What the owner's devices may keep of this module; none = nothing. */
  offline?: { hide: string[]; paths: string[]; prices?: boolean; writes?: string[]; ready?: string[]; each?: Each[] }; }

export interface PluginCatalog {
  revision: number;
  ui_revision: string;
  modules: PluginModule[];
  contributions: { webui?: { page?: PluginPage[]; widget?: PluginWidget[]; quick_action?: QuickActionDef[];
                             settings_panel?: PluginSettingsPanel[]; connection?: PluginConnection[]; search?: PluginSearch[];
                             bundle?: PluginBundle[] } };
}

/** One placed widget on a dashboard (WebUI setting webui.dashboards). */
export interface DashboardItem {
  widget: string;                       // "<module>.<widget id>"
  size: WidgetSize;
  params?: Record<string, unknown>;
  title?: string;
}

export interface Dashboard {
  id: string;
  title: string;
  icon?: string;
  auto?: boolean;                       // Home before the user edits it: composed from auto widgets
  kind?: 'domain' | 'core';             // which auto widgets an automatic dashboard takes (Home: domain, System: core)
  removed?: boolean;                    // the user deleted the ready-made «System»: kept as a marker so it does not come back
  created_by?: 'user' | 'oracle' | string;
  items: DashboardItem[];
  dismissed?: string[];                 // auto widgets the user removed from an automatic dashboard
}

/** A quick-action chip of the moment (static action, or one item of a dynamic `source`). */
export interface QuickChipView {
  key: string;                          // "<module>.<action>" or "<module>.<action>:<chip id>" (pin key)
  action: QuickActionDef;
  chipId: string;                       // fills {id}; '' for static actions
  label: string;
  icon?: string;
  state?: 'todo' | 'done' | 'late';
  hint?: string;
  favorite?: boolean;
}

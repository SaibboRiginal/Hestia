/**
 * @hestia/webui-sdk — what every WebUI plugin imports (SPEC docs/work/2026-10-17-client-plugins §4.3–4.5).
 *
 * At runtime the WebUI serves ONE copy of this SDK (and of Lit) at /plugins/_sdk/sdk.js and maps the bare
 * imports `@hestia/webui-sdk`, `lit` and `lit/*` to it with an import map, so plugin bundles stay small and
 * all plugins share the same kit (`hxk-*` elements) and styles.
 */
export * from 'lit';
export { customElement, property, state, query } from 'lit/decorators.js';
export { repeat } from 'lit/directives/repeat.js';
export { classMap } from 'lit/directives/class-map.js';
export { styleMap } from 'lit/directives/style-map.js';

export * from './types';
export { tr, language, locale, named, assistantName, moduleLabel } from './i18n';
export { tokens, kitStyles, talkStyles, tapStyles, toneColor } from './styles';
export { HestiaElement, definePlugin, fillPath, plural } from './base';
export { HxkIcon, HxkButton, HxkBadge, HxkCard, HxkStat, HxkState, HxkList } from './kit/basics';
export { HxkPageHead, HxkEmpty, HxkHero, HxkSay, askEvent } from './kit/page';
export { HxkDialog } from './kit/dialog';
export { HxkMail, HxkPath, fromMail } from './kit/mail';
export type { MailLook, Step } from './kit/mail';
export { HxkChart } from './kit/chart';
export type { ChartSeries } from './kit/chart';
export { HxkField, HxkImagePicker } from './kit/forms';
export { HxkSecret, HxkCopy } from './kit/secret';
export { HxkJob, bytes, canRetry, downloadLine } from './kit/progress';
export type { DownloadState } from './kit/progress';
export { HxkDoing, DoingNow, clockTime, lasted } from './kit/doing';
export type { DoingJob } from './kit/doing';
export { bought } from './kit/bought';
export type { Bought } from './kit/bought';
export { HxkQuicklog } from './kit/quicklog';
export { HxkChain } from './kit/chain';
export { HxkLimits, atTime } from './kit/limits';
export type { ServiceLimit } from './kit/limits';
export { HxkConnections } from './kit/connections';
export type { ConnectionSource } from './kit/connections';
export { HxkModels } from './kit/models';
export type { ModelTarget } from './kit/models';
export type { ChainOpt, ChainStep, ChainStepState } from './kit/chain';
export type { QuickAction } from './kit/quicklog';

import { definePlugin } from './base';
import { HxkBadge, HxkButton, HxkCard, HxkIcon, HxkList, HxkStat, HxkState } from './kit/basics';
import { HxkChart } from './kit/chart';
import { HxkDialog } from './kit/dialog';
import { HxkField, HxkImagePicker } from './kit/forms';
import { HxkCopy, HxkSecret } from './kit/secret';
import { HxkJob } from './kit/progress';
import { HxkDoing } from './kit/doing';
import { HxkQuicklog } from './kit/quicklog';
import { HxkChain } from './kit/chain';
import { HxkLimits } from './kit/limits';
import { HxkConnections } from './kit/connections';
import { HxkModels } from './kit/models';
import { HxkMail, HxkPath } from './kit/mail';
import { HxkEmpty, HxkHero, HxkPageHead, HxkSay } from './kit/page';

/** Kit elements, registered once for every plugin (prefix `hxk-` so they never clash with the WebUI's own `hx-*`). */
definePlugin({
  'hxk-icon': HxkIcon, 'hxk-button': HxkButton, 'hxk-badge': HxkBadge, 'hxk-card': HxkCard, 'hxk-stat': HxkStat,
  'hxk-state': HxkState, 'hxk-list': HxkList, 'hxk-chart': HxkChart, 'hxk-field': HxkField, 'hxk-secret': HxkSecret, 'hxk-copy': HxkCopy, 'hxk-job': HxkJob,
  'hxk-image-picker': HxkImagePicker, 'hxk-quicklog': HxkQuicklog, 'hxk-chain': HxkChain, 'hxk-connections': HxkConnections, 'hxk-models': HxkModels,
  'hxk-page-head': HxkPageHead, 'hxk-empty': HxkEmpty, 'hxk-hero': HxkHero, 'hxk-say': HxkSay, 'hxk-dialog': HxkDialog, 'hxk-limits': HxkLimits, 'hxk-mail': HxkMail, 'hxk-path': HxkPath, 'hxk-doing': HxkDoing,
});

export const SDK_VERSION = '1';

/**
 * Hestia-Athena WebUI plugin bundle (plugin contract, docs/work/2026-10-17-client-plugins/SPEC.md §4).
 * Pages/widgets/quick actions declared in Hestia-Athena/app/main.py (PluginClient.webui); elements are `athena-*`.
 * Inside view of Athena: docs/work/2026-10-18-core-modules-and-external-mcp §A2. Recap: docs/work/2026-10-20-daily-recap.
 * Diary, What I know about you, What I noticed: docs/work/2026-12-22-pages-redesign §3.4.
 */
import { definePlugin } from '@hestia/webui-sdk';
import { AthenaDiary } from './diary';
import { AthenaKnown } from './known';
import { AthenaNoticed } from './noticed';
import { AthenaRecaps } from './recaps';
import { AthenaThoughts } from './thoughts';
import { AthenaSignals } from './signals';
import { AthenaLearning } from './learning';
import { AthenaLastWidget } from './widgets';

definePlugin({ 'athena-diary': AthenaDiary, 'athena-known': AthenaKnown, 'athena-noticed': AthenaNoticed,
               'athena-thoughts': AthenaThoughts, 'athena-signals': AthenaSignals, 'athena-last-widget': AthenaLastWidget,
               'athena-recaps': AthenaRecaps, 'athena-learning': AthenaLearning });

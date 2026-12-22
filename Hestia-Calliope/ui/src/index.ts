/**
 * Calliope («Documents») WebUI plugin (plugin contract docs/work/2026-10-17-client-plugins/SPEC.md §4). The page is a file
 * explorer (docs/work/2026-12-22-pages-redesign §3.2), declared in Hestia-Calliope/app/main.py.
 */
import { definePlugin } from '@hestia/webui-sdk';
import { CalliopeDocs } from './explorer';

definePlugin({ 'calliope-docs': CalliopeDocs });

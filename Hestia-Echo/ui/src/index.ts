/**
 * Hestia-Echo WebUI plugin bundle (plugin contract, docs/work/2026-10-17-client-plugins/SPEC.md §4).
 * Page declared in Hestia-Echo/app/main.py (PluginClient.webui); every element is `echo-*`.
 */
import { definePlugin } from '@hestia/webui-sdk';
import { EchoModels } from './models';
import { EchoVoice } from './voice';
import { EchoYourVoice } from './yourvoice';

definePlugin({ 'echo-voice': EchoVoice, 'echo-models': EchoModels, 'echo-your-voice': EchoYourVoice });

/**
 * Hestia-Iris WebUI plugin bundle (plugin contract, docs/work/2026-10-17-client-plugins/SPEC.md §4): the owner's mail
 * (today, everything, sent) and what the modules are given of it. docs/work/2026-12-22-pages-redesign §3.9.
 */
import { definePlugin } from '@hestia/webui-sdk';
import { IrisBox, IrisEmail } from './box';
import { IrisMail, IrisWrite } from './mail';
import { IrisRules } from './rules';
import { IrisPurchases } from './purchases';

definePlugin({ 'iris-email': IrisEmail, 'iris-box': IrisBox, 'iris-rules': IrisRules, 'iris-mail': IrisMail, 'iris-write': IrisWrite, 'iris-purchases': IrisPurchases });

/** Kinds of files, their coloured icons and the words of the list. */
import { html, locale, tr } from '@hestia/webui-sdk';

export interface Doc { id: string; title: string; name: string; format: string; mime: string; size: number; folder: string; by: string;
  facts?: { from?: string; date?: string; amount?: number; currency?: string; due?: string; summary?: string };
  blob_id: string; readable: boolean; created_at: string; updated_at: string; trashed_at?: string; }
export interface Folder { id: string; name: string; parent: string; path: string; files: number; folders: number; updated_at?: string; trashed_at?: string; }

const KIND: Record<string, [string, string]> = {
  pdf: ['PDF', '#c2453f'], docx: ['Word', '#3f6fb8'], doc: ['Word', '#3f6fb8'], xlsx: ['Excel', '#2f8a5b'], xls: ['Excel', '#2f8a5b'], csv: ['CSV', '#2f8a5b'],
  pptx: ['PowerPoint', '#c8692f'], zip: ['ZIP', '#7a6a4f'],
};
const PICTURES = ['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'heic'];
export const kindOf = (f: string): string => KIND[f]?.[0] ?? (PICTURES.includes(f) ? tr('Picture') : f === 'txt' || f === 'md' ? tr('Text') : f ? f.toUpperCase() : tr('File'));
const colorOf = (f: string): string => KIND[f]?.[1] ?? (PICTURES.includes(f) ? '#8a5bb5' : '#75828c');

export const folderIcon = (size = 20) => html`<svg width=${size} height=${size} viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2.5 2.5 0 0 1 2.5-2.5h4L12 7h6.5A2.5 2.5 0 0 1 21 9.500V17a2.5 2.5 0 0 1-2.500 2.500h-13A2.5 2.5 0 0 1 3 17z" fill="#e3b35a"/><path d="M3 10.500h18V17a2.500 2.500 0 0 1-2.500 2.500h-13A2.500 2.500 0 0 1 3 17z" fill="#f0c878"/></svg>`;
export const fileIcon = (f: string, size = 20) => html`<svg width=${size} height=${size} viewBox="0 0 24 24" aria-hidden="true"><path d="M6 2.500h8.500L19 7v12.500a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2z" fill=${colorOf(f)}/><path d="M14.500 2.500V7H19z" fill="#fff" opacity=".55"/><path d="M7.500 12h8M7.500 15h8M7.500 18h5" stroke="#fff" stroke-width="1.400"/></svg>`;

export const weight = (n: number): string => n >= 1048576 ? `${(n / 1048576).toLocaleString(locale(), { maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`;

export const day = (iso: string): string => new Date(`${iso}T12:00`).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' });
export const amount = (n: number, currency = 'EUR'): string => {
  try { return n.toLocaleString(locale(), { style: 'currency', currency }); } catch { return `${n} ${currency}`; }
};

/** «today, 18:40», «15 December», «3 March 2025». */
export function when(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso), now = new Date();
  if (d.toDateString() === now.toDateString()) return tr('today, {0}', d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' }));
  return d.toLocaleDateString(locale(), { day: 'numeric', month: 'long', ...(d.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) });
}

import { uid } from '../../core/uid';
import { tr } from '../../core/i18n';

/** A file waiting in the writing bar: seen before it is sent, taken away with its ✕. */
export interface Waiting { id: string; file: File; name: string; size: string; url: string; }

const MAX = 50 * 1024 * 1024;      // of one file, the same as the server's

const size = (n: number) => n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} kB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

/** Files ready to be shown; the ones too big or empty come back as the reason. */
export function prepare(files: Iterable<File>): { ready: Waiting[]; refused: string[] } {
  const ready: Waiting[] = [], refused: string[] = [];
  for (const file of files) {
    if (!file.size) { refused.push(tr('{0} is empty.', file.name)); continue; }
    if (file.size > MAX) { refused.push(tr('{0} is too big: {1}, the most is 50 MB.', file.name, size(file.size))); continue; }
    ready.push({ id: uid(), file, name: file.name, size: size(file.size), url: file.type.startsWith('image/') ? URL.createObjectURL(file) : '' });
  }
  return { ready, refused };
}

/** The files of a paste or of a drop. */
export const filesOf = (d: DataTransfer | null): File[] => [...(d?.files ?? [])];
export const hasFiles = (d: DataTransfer | null): boolean => !!d && [...d.types].includes('Files');

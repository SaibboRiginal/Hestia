/* What the app remembers, readable by the page and by the worker (IndexedDB `hestia-app`): the key of this device,
 * Hestia's public key, her addresses. Never data of the owner: that is in the copy of the pages. */
self.hestiaStore = (() => {
  let opened;
  const db = () => opened ??= new Promise((yes, no) => {
    const r = indexedDB.open('hestia-app', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('kv');
    r.onsuccess = () => yes(r.result);
    r.onerror = () => { opened = null; no(r.error); };
  });
  const run = async (mode, how) => {
    const t = (await db()).transaction('kv', mode), r = how(t.objectStore('kv'));
    return new Promise((yes, no) => { t.oncomplete = () => yes(r.result); t.onerror = t.onabort = () => no(t.error); });
  };
  return {
    get: k => run('readonly', s => s.get(k)),
    set: (k, v) => run('readwrite', s => (v === undefined ? s.delete(k) : s.put(v, k))),
  };
})();

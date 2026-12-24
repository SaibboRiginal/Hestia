/** Tiny IndexedDB key/value store (one database per plugin store). */
export function kvStore(dbName: string) {
  let dbp: Promise<IDBDatabase> | null = null;
  const db = () => dbp ??= new Promise<IDBDatabase>((res, rej) => {
    const req = indexedDB.open(dbName, 1);
    req.onupgradeneeded = () => req.result.createObjectStore('kv');
    req.onsuccess = () => res(req.result);
    req.onerror = () => rej(req.error);
  });
  const run = async <T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>) => {
    const d = await db();
    return new Promise<T>((res, rej) => {
      const r = fn(d.transaction('kv', mode).objectStore('kv'));
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
  };
  return {
    get: (key: string) => run('readonly', s => s.get(key)),
    set: async (key: string, value: unknown) => { await run('readwrite', s => s.put(value, key)); },
    delete: async (key: string) => { await run('readwrite', s => s.delete(key)); },
    keys: async () => (await run('readonly', s => s.getAllKeys())).map(String),
    all: async () => {
      const [keys, values] = await Promise.all([run('readonly', s => s.getAllKeys()), run('readonly', s => s.getAll())]);
      return keys.map((k, i) => [String(k), values[i]] as [string, unknown]);
    },
  };
}

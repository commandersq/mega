const DB = 'payam-local-v1';
const STORE = 'snapshots';
function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
export async function readSnapshot<T>(user: string, kind: string, id = ''): Promise<T | null> {
  if (!user || !('indexedDB' in window)) return null;
  try {
    const db = await openDb();
    return await new Promise((resolve, reject) => {
      const request = db.transaction(STORE, 'readonly').objectStore(STORE).get([user, kind, id].join(':'));
      request.onsuccess = () => { resolve((request.result as T) ?? null); db.close(); };
      request.onerror = () => { reject(request.error); db.close(); };
      db.onversionchange = () => db.close();
    });
  } catch { return null; }
}
export async function writeSnapshot(user: string, kind: string, value: unknown, id = ''): Promise<void> {
  if (!user || !('indexedDB' in window)) return;
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.objectStore(STORE).put(value, [user, kind, id].join(':'));
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
    db.close();
  } catch {}
}
export async function clearUserSnapshots(user: string): Promise<void> {
  if (!user || !('indexedDB' in window)) return;
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      const store = tx.objectStore(STORE);
      const request = store.openCursor();
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor) return;
        if (String(cursor.key).startsWith(user + ':')) cursor.delete();
        cursor.continue();
      };
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {}
}
export function rememberUser(user: string) {
  if (user) localStorage.setItem('payam:last-user', user);
}
export function rememberedUser(): string {
  return localStorage.getItem('payam:last-user') || '';
}

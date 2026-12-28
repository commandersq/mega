const table = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
export const crc32 = (d: Uint8Array) => { let c = 0xffffffff; for (let i = 0; i < d.length; i++) c = table[(c ^ d[i]) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
const wait = (ms: number) => new Promise(r => setTimeout(r, ms));
type Info = { id: string; offset: number; chunk: number; error?: string };

export async function uploadFile(file: File, progress: (sent: number, speed: number) => void, signal: AbortSignal) {
  const key = `up:${file.name}:${file.size}:${file.lastModified}`;
  const headers = { Authorization: 'Bearer ' + localStorage.getItem('dg') };
  const api = async (url: string, init: RequestInit = {}) => {
    const r = await fetch(url, { ...init, signal, headers: { ...headers, ...init.headers } });
    return { status: r.status, data: (await r.json().catch(() => ({}))) as Info };
  };
  try {
    let saved = localStorage.getItem(key), res = saved ? await api('/api/upload/' + saved) : null;
    if (!res || res.status !== 200) res = await api('/api/upload', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: file.name, size: file.size }) });
    if (res.status !== 200) throw new Error(res.data.error ?? 'خطای سرور');
    const { id, chunk } = res.data;
    let { offset } = res.data, fails = 0;
    localStorage.setItem(key, id);
    while (offset < file.size) {
      const start = Date.now(), data = new Uint8Array(await file.slice(offset, offset + chunk).arrayBuffer());
      try {
        const r = await api(`/api/upload/${id}?offset=${offset}&crc=${crc32(data)}`, { method: 'PUT', body: data });
        if (r.status !== 200) throw new Error(r.data.error);
        offset = r.data.offset; fails = 0;
        progress(offset, data.length / Math.max(Date.now() - start, 1) * 1000);
      } catch (e) {
        if (signal.aborted || ++fails > 8) throw e;
        progress(offset, 0);
        await wait(Math.min(1000 * 2 ** fails, 15000));
        const s = await api('/api/upload/' + id).catch(() => null);
        if (s?.status === 200) offset = s.data.offset;
      }
    }
    return { id, key };
  } catch (e) {
    const id = localStorage.getItem(key);
    if (signal.aborted && id) { localStorage.removeItem(key); await fetch('/api/upload/' + id, { method: 'DELETE', headers }).catch(() => {}); }
    throw e;
  }
}

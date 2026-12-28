import express from 'express';
import { randomBytes, createHash } from 'crypto';
import { unlink, stat, readdir, readFile } from 'fs/promises';
import { resolve, extname } from 'path';
import { MAX_FILE, QUOTA, CHUNK, received, writeChunk } from './storage.js';
const path = id => resolve('uploads', id);
const types = { '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.gif': 'image/gif', '.webp': 'image/webp', '.mp4': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime', '.m4v': 'video/x-m4v', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.wav': 'audio/wav', '.weba': 'audio/webm' };
const tickets = new Map();

export function setup(app, q, hash) {
  const auth = async (req, res, next) => {
    const [s] = await q('select user_id from sessions where token=$1 and expires>now()', [hash((req.get('authorization') || '').slice(7))]).catch(() => []);
    if (!s) return res.status(401).json({ error: 'unauthorized' });
    req.me = s.user_id; next();
  };
  const own = async req => (await q('select * from files where id::text=$1 and owner=$2 and not attached', [req.params.id, req.me]))[0];
  const safe = fn => (req, res) => fn(req, res).catch(e => { console.error(e.message); if (!res.headersSent) res.status(500).json({ error: 'خطای سرور' }); });
  app.post('/api/upload', auth, safe(async (req, res) => {
    const size = Number(req.body.size), name = String(req.body.name || 'file').slice(-200);
    if (!Number.isInteger(size) || size < 1 || size > MAX_FILE) return res.status(413).json({ error: 'حداکثر حجم فایل ۲ گیگابایت است' });
    try {
      const [f] = await q('insert into files(owner,size,name) values($1,$2,$3) returning id', [req.me, size, name]);
      res.json({ id: f.id, offset: 0, chunk: CHUNK });
    } catch (e) { if (e.message !== 'quota') throw e; res.status(413).json({ error: 'فضای ۵ گیگابایتی شما کافی نیست' }); }
  }));
  app.get('/api/upload/:id', auth, safe(async (req, res) => {
    const f = await own(req);
    if (!f) return res.status(404).json({ error: 'not found' });
    const offset = await received(path(f.id));
    if (offset === f.size && !f.done) {
      if (/\.gif$/i.test(f.name)) {
        const bytes = await readFile(path(f.id));
        const digest = createHash('sha256').update(bytes).digest('hex');
        await q('insert into file_blobs(file_id,data,sha256) values($1,$2,$3) on conflict(file_id) do update set data=excluded.data,sha256=excluded.sha256', [f.id, bytes, digest]);
      }
      await q('update files set touched=now(),done=true where id=$1', [f.id]);
    }
    res.json({ id: f.id, offset, chunk: CHUNK });
  }));
  app.put('/api/upload/:id', auth, express.raw({ type: () => true, limit: CHUNK }), safe(async (req, res) => {
    const f = await own(req);
    if (!f) return res.status(404).json({ error: 'not found' });
    try {
      const offset = await writeChunk(path(f.id), Number(req.query.offset), req.body, Number(req.query.crc), f.size);
      if (offset === f.size && /\.gif$/i.test(f.name)) {
        const bytes = await readFile(path(f.id));
        const digest = createHash('sha256').update(bytes).digest('hex');
        await q('insert into file_blobs(file_id,data,sha256) values($1,$2,$3) on conflict(file_id) do update set data=excluded.data,sha256=excluded.sha256', [f.id, bytes, digest]);
      }
      await q('update files set touched=now(), done=$2 where id=$1', [f.id, offset === f.size]);
      res.json({ offset });
    } catch (e) { res.status(409).json({ error: e.message }); }
  }));
  app.delete('/api/upload/:id', auth, safe(async (req, res) => {
    const [f] = await q('delete from files where id::text=$1 and owner=$2 and not attached returning id', [req.params.id, req.me]);
    if (f) await unlink(path(f.id)).catch(() => {});
    res.json({});
  }));
  app.get('/api/file/:ticket', safe(async (req, res) => {
    const t = tickets.get(req.params.ticket);
    const [m] = t && t.until > Date.now() ? (t.fileId
      ? await q(`select s.file_id,s.file_name from saved_gifs s where s.file_id=$1 and s.owner=$2
        and exists(select 1 from sessions where token=$3 and expires>now())`, [t.fileId, t.me, t.token])
      : await q(`select m.file_id,m.file_name from messages m join members x on x.chat_id=m.chat_id and x.user_id=$2
        where m.id=$1 and m.created_at>x.gone and not exists(select 1 from hidden h where h.message_id=m.id and h.user_id=$2)
        and exists(select 1 from sessions where token=$3 and expires>now())`, [t.message, t.me, t.token])) : [];
    if (!m?.file_id) return res.sendStatus(404);
    const type = types[extname(m.file_name).toLowerCase()];
    res.set({ 'Content-Type': type || 'application/octet-stream', 'Content-Disposition': `${type && !req.query.dl ? 'inline' : 'attachment'}; filename*=UTF-8''${encodeURIComponent(m.file_name)}`, 'Cache-Control': 'private, max-age=3600, stale-while-revalidate=86400' });
    const [blob] = await q('select data,sha256 from file_blobs where file_id=$1', [m.file_id]);
    if (blob?.data) {
      res.setHeader('ETag', '"' + blob.sha256 + '"');
      if (req.headers['if-none-match'] === '"' + blob.sha256 + '"') return res.sendStatus(304);
      return res.send(blob.data);
    }
    return res.sendFile(path(m.file_id));
  }));
}
export const link = (me, message, token) => {
  const id = randomBytes(24).toString('hex');
  tickets.set(id, { me, message, token, until: Date.now() + 30 * 24 * 3600e3 });
  return '/api/file/' + id;
};
export const linkGif = (me, fileId, token) => {
  const id = randomBytes(24).toString('hex');
  tickets.set(id, { me, fileId, token, until: Date.now() + 6 * 3600e3 });
  return '/api/file/' + id;
};
export async function gc(q) {
  const gone = await q(`delete from files f where (attached and not exists(select 1 from messages where file_id=f.id)
      and not exists(select 1 from saved_gifs where file_id=f.id))
    or (not attached and touched<now()-interval '24 hours') returning id`);
  for (const f of gone) await unlink(path(f.id)).catch(() => {});
  for (const [k, t] of tickets) if (t.until < Date.now()) tickets.delete(k);
}
export async function backfill(q) {
  for (const f of await q('select id from files where size=0')) {
    const s = await stat(path(f.id)).catch(() => null);
    if (s) await q('update files set size=$2 where id=$1', [f.id, s.size]);
  }
  // One-time migration: preserve any GIFs still present on the previous local disk.
  const legacy = await q(`select f.id from files f where f.name ilike '%.gif' and f.done and not exists(select 1 from file_blobs b where b.file_id=f.id)`);
  for (const f of legacy) {
    const bytes = await readFile(path(f.id)).catch(() => null);
    if (!bytes?.length) continue;
    await q('insert into file_blobs(file_id,data,sha256) values($1,$2,$3) on conflict(file_id) do nothing', [f.id, bytes, createHash('sha256').update(bytes).digest('hex')]);
  }
}

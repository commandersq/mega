import express from 'express';
import { createServer } from 'http';
import { Server } from 'socket.io';
import pg from 'pg';
import { setup, link, linkGif, gc, backfill } from './uploads.js';
import { QUOTA } from './storage.js';
import { official, RESERVED, BOT } from './official.js';
import { isProtected, onText, onButton } from './bot.js';
pg.types.setTypeParser(20, Number);
import bcrypt from 'bcryptjs';
import { randomBytes, randomUUID, createHash } from 'crypto';
import { readFile, writeFile, unlink, mkdir, stat } from 'fs/promises';
import { resolve as resolvePath } from 'node:path';
import { spawn } from 'node:child_process';
import webpush from 'web-push';
import { readFileSync } from 'fs';

const darkgapDatabaseUrl = process.env.DARKGAP_DATABASE_URL;
if (!darkgapDatabaseUrl) throw new Error('DARKGAP_DATABASE_URL is required; refusing to use the Mega Bot database.');
const db = new pg.Pool({ connectionString: darkgapDatabaseUrl });
await db.query(readFileSync('schema.sql', 'utf8'));
await mkdir('uploads', { recursive: true });
const q = async (sql, v) => (await db.query(sql, v)).rows;
const hash = t => createHash('sha256').update(String(t)).digest('hex');
const VAPID_PUBLIC_KEY = String(process.env.DARKGAP_VAPID_PUBLIC_KEY || '').trim();
const VAPID_PRIVATE_KEY = String(process.env.DARKGAP_VAPID_PRIVATE_KEY || '').trim();
const VAPID_SUBJECT = String(process.env.DARKGAP_VAPID_SUBJECT || 'https://dkrobot-production.up.railway.app').trim();
const PUSH_READY = !!(VAPID_PUBLIC_KEY && VAPID_PRIVATE_KEY);
if (PUSH_READY) webpush.setVapidDetails(VAPID_SUBJECT, VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY);
class Bad extends Error {}
const EMOJI = readFileSync('src/emoji.txt', 'utf8').trim().split(/\s+/);

const app = express();
if (process.env.TRUST_PROXY) app.set('trust proxy', process.env.TRUST_PROXY);
app.disable('x-powered-by');
app.use((req, res, next) => {
  res.set({ 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer',
    'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; connect-src 'self' ws: wss:; frame-ancestors 'none'" });
  next();
});
app.use((req, res, next) => {
  if (/^\/(?:manifest\.webmanifest|sw\.js|icon(?:-[\w-]+)?\.(?:svg|png))$/.test(req.path)) {
    res.setHeader('Cache-Control', 'no-cache, no-store, must-revalidate');
    res.setHeader('Pragma', 'no-cache');
  }
  next();
});
app.use(express.json({ limit: '2kb' }), express.static('dist'));
setup(app, async (sql, v) => (await db.query(sql, v)).rows, hash);
await backfill(async (sql, v) => (await db.query(sql, v)).rows);
setInterval(() => gc(q).catch(e => console.error(e.message)), 600000);
const tries = new Map();
setInterval(() => tries.clear(), 60000);
app.post('/api/auth', async (req, res) => {
  try {
    const n = (tries.get(req.ip) || 0) + 1; tries.set(req.ip, n);
    if (n > 10) return res.status(429).json({ error: 'تلاش زیاد؛ یک دقیقه صبر کنید' });
    const { username, password, signup } = req.body;
    if (!/^[a-z0-9_]{3,24}$/.test(username) || typeof password !== 'string' || password.length < 8 || password.length > 72)
      return res.status(400).json({ error: 'نام کاربری یا رمز نامعتبر است' });
    let [u] = await q('select * from users where username=$1', [username]);
    if (signup) {
      if (RESERVED.includes(username) || u || (await q('select 1 from chats where link=$1', [username])).length) return res.status(400).json({ error: 'این نام کاربری گرفته شده' });
      [u] = await q('insert into users(username,pass) values($1,$2) returning *', [username, await bcrypt.hash(password, 10)]);
    } else if (!u || !(await bcrypt.compare(password, u.pass))) return res.status(401).json({ error: 'نام کاربری یا رمز اشتباه است' });
    if (u && (await q('select 1 from user_bans where user_id=$1', [u.id])).length) return res.status(403).json({ error: 'این اکانت بن شده است' });
    const token = randomBytes(32).toString('hex');
    await q('insert into sessions(token,user_id,ua,ip) values($1,$2,$3,$4)', [hash(token), u.id, String(req.get('user-agent') || '').slice(0, 300), req.ip]);
    res.json({ token });
  } catch { res.status(500).json({ error: 'خطای سرور' }); }
});

const http = createServer(app);
const io = new Server(http, { maxHttpBufferSize: 1e6 });
io.use(async (s, next) => {
  try {
    s.data.token = hash(s.handshake.auth.token);
    const [r] = await q('select s.user_id,s.id from sessions s where s.token=$1 and s.expires>now() and not exists(select 1 from user_bans b where b.user_id=s.user_id)', [s.data.token]);
    if (!r) return next(new Error('unauthorized'));
    s.data.me = r.user_id; s.data.sid = r.id; next();
  } catch { next(new Error('server')); }
});

app.post('/api/push/read', async (req, res) => {
  try {
    const bearer = String(req.get('authorization') || '');
    const token = bearer.toLowerCase().startsWith('bearer ') ? bearer.slice(7).trim() : bearer.trim();
    const [session] = token ? await q('select user_id from sessions where token=$1 and expires>now()', [hash(token)]) : [];
    if (!session) return res.status(401).json({ error: 'unauthorized' });
    const chatId = String(req.body?.chatId || '');
    const updated = await q('update members set read_at=now() where chat_id=$1 and user_id=$2 returning chat_id', [chatId, session.user_id]);
    if (!updated.length) return res.status(403).json({ error: 'forbidden' });
    io.to(session.user_id).emit('changed');
    res.json({ ok: true });
  } catch (error) {
    console.error('Push read action failed:', error?.message || error);
    res.status(500).json({ error: 'server error' });
  }
});

const role = async (chat, me) => {
  const [r] = await q('select m.role,m.muted,m.denied,c.kind,c.locked from members m join chats c on c.id=m.chat_id where chat_id=$1 and user_id=$2', [chat, me]);
  if (!r) throw new Bad('دسترسی ندارید');
  return r;
};
const canPost = async (chat, me) => {
  const r = await role(chat, me);
  if (r.kind === 'dm' && (await q('select 1 from blocks b join members m on m.chat_id=$1 and m.user_id<>$2 where (b.user_id=$2 and b.blocked=m.user_id) or (b.blocked=$2 and b.user_id=m.user_id)', [chat, me])).length) throw new Bad('ارسال پیام برای شما بسته است');
  if (r.kind === 'channel' && r.role === 'member') throw new Bad('فقط مدیر کانال');
  if (r.kind === 'group' && r.role === 'member' && (r.locked || r.muted)) throw new Bad('ارسال پیام برای شما بسته است');
  if ((r.kind === 'group' || r.kind === 'channel') && r.role === 'admin' && !can(r, 'send_message')) throw new Bad('اجازه ارسال پیام ندارید');
};
const can = (r, perm) => r.role === 'owner' || (r.role === 'admin' && !r.denied.includes(perm));
const need = (r, perm) => { if (!can(r, perm)) throw new Bad('مجاز نیست'); };
const log = (chat, me, action, target = null) => q('insert into audit(chat_id,actor,action,target) values($1,$2,$3,$4)', [chat, me, action, target]);
const ensureSaved = async me => {
  const [c] = await q("insert into chats(kind,pair) values('saved',$1) on conflict(pair) do update set pair=excluded.pair returning id", [me + ',' + me]);
  await q("insert into members(chat_id,user_id,role) values($1,$2,'owner') on conflict(chat_id,user_id) do update set closed=false, archived=false", [c.id, me]);
};
const pushToUser = async (userId, payload) => {
  if (!PUSH_READY) return;
  const subscriptions = await q('select endpoint,p256dh,auth from push_subscriptions where user_id=$1', [userId]);
  await Promise.all(subscriptions.map(async sub => {
    try {
      await webpush.sendNotification(
        { endpoint: sub.endpoint, keys: { p256dh: sub.p256dh, auth: sub.auth } },
        JSON.stringify(payload), { TTL: 300, urgency: 'high' }
      );
    } catch (error) {
      const status = Number(error?.statusCode || 0);
      if (status === 404 || status === 410) await q('delete from push_subscriptions where endpoint=$1', [sub.endpoint]).catch(() => {});
      else console.error('Web Push delivery failed:', status, error?.message || error);
    }
  }));
};
const notify = async (chat, sender = null, isMessage = false, preview = '', messageId = null, push = isMessage) => {
  const [members, liveRows] = await Promise.all([
    q(`select m.user_id from members m
      where m.chat_id=$1 and exists(select 1 from sessions s where s.user_id=m.user_id and s.expires>now())`, [chat]),
    messageId ? q('select * from messages where id=$1 and chat_id=$2', [messageId, chat]) : Promise.resolve([])
  ]);
  const liveMessage = liveRows[0] || null;
  for (const member of members) {
    if (liveMessage) io.to(member.user_id).emit('message:new', { chat: String(chat), message: liveMessage });
    else io.to(member.user_id).emit('room-changed', { chat: String(chat), messages: !!isMessage });
  }
  if (!push || !isMessage) return;
  let senderName = 'پیام';
  if (sender) {
    const [profile] = await q("select coalesce(nullif(display,''),username) as name from users where id=$1", [sender]);
    senderName = profile?.name || senderName;
  }
  const rawBody = String(preview || 'پیام جدید دریافت شد');
  let body = '', payloadBytes = 0;
  for (const char of Array.from(rawBody)) {
    const bytes = Buffer.byteLength(char, 'utf8');
    if (payloadBytes + bytes > 3000) break;
    body += char;
    payloadBytes += bytes;
  }
  if (body.length < rawBody.length) body += '…';
  const payload = {
    title: 'پیام ● از طرف ' + senderName,
    body, icon: '/icon.svg', badge: '/icon.svg', tag: 'darkgap-' + chat,
    data: { chatId: String(chat) },
    actions: [{ action: 'read', title: 'علامت‌گذاری به‌عنوان خوانده' }]
  };
  for (const member of members) if (member.user_id !== sender) {
    void pushToUser(member.user_id, payload).catch(error =>
      console.error('Web Push delivery failed:', error?.message || error));
  }
};
const join = (c, u, r = 'member') => q('insert into members(chat_id,user_id,role) values($1,$2,$3) on conflict(chat_id,user_id) do nothing', [c, u, r]);
const add = async (me, a, file, clientNonce = null) => {
  await canPost(a.chat, me);
  const senderRole = await role(a.chat, me);
  if (senderRole.role === 'admin' && file && !can(senderRole, 'send_media')) throw new Bad('اجازه ارسال رسانه ندارید');
  if (senderRole.role === 'admin' && /https?:\/\//i.test(String(a.body || '')) && !can(senderRole, 'send_link')) throw new Bad('اجازه ارسال لینک ندارید');
  if (senderRole.role === 'admin' && file && /\.(gif|webp)$/i.test(String(a.name || '')) && !can(senderRole, 'send_stickers')) throw new Bad('اجازه ارسال استیکر و گیف ندارید');
  if (a.reply && !(await q('select 1 from messages where id=$1 and chat_id=$2', [a.reply, a.chat])).length) throw new Bad('پیام پیدا نشد');
  const [inserted] = await q(`insert into messages(chat_id,sender,body,reply_to,file_id,file_name,album,size,duration,client_nonce)
    values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
    on conflict(sender,client_nonce) where client_nonce is not null do nothing
    returning id`,
    [a.chat, me, a.body, a.reply || null, file, file ? a.name : null, a.album || null, a.size ?? null, a.duration ?? null, clientNonce]);
  if (!inserted) return null;
  await q('update members set closed=false where chat_id=$1', [a.chat]);
  const [message] = await q('select * from messages where id=$1', [inserted.id]);
  void notify(a.chat, me, true, a.body, inserted.id).catch(error =>
    console.error('Message notification failed:', error?.message || error));
  return message;
};

const IMAGE_EXT = /\.(png|jpe?g|jfif|webp|bmp|tiff?|tif|avif|heic|heif|gif|ico|ppm|pgm|pbm|pnm)$/i;
const VIDEO_EXT = /\.(mp4|m4v|mov|webm|mkv|avi|3gp|3g2|mpeg|mpg|m2v|ts|mts|m2ts|ogv|flv|wmv|vob|mxf|rm|rmvb)$/i;
const MEDIA_EXT = /\.(png|jpe?g|jfif|webp|bmp|tiff?|tif|avif|heic|heif|gif|ico|ppm|pgm|pbm|pnm|mp4|m4v|mov|webm|mkv|avi|3gp|3g2|mpeg|mpg|m2v|ts|mts|m2ts|ogv|flv|wmv|vob|mxf|rm|rmvb)$/i;
const runMediaProcess = (binary, args, label) => new Promise((resolve, reject) => {
  const child = spawn(binary, args, { stdio: ['ignore', 'ignore', 'pipe'] });
  let stderr = '', timedOut = false;
  const timer = setTimeout(() => { timedOut = true; child.kill('SIGKILL'); }, 120000);
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-6000); });
  child.once('error', error => { clearTimeout(timer); reject(error); });
  child.once('close', code => {
    clearTimeout(timer);
    if (code === 0) resolve();
    else reject(new Error(timedOut ? label + ' timed out after 120 seconds' : stderr.trim() || label + ' exited with code ' + code));
  });
});
const makeGif = async (input, output, filename) => {
  if (IMAGE_EXT.test(filename)) {
    await runMediaProcess('python3', [resolvePath('image_to_gif.py'), input, output], 'Pillow image conversion');
    return;
  }
  if (!VIDEO_EXT.test(filename)) throw new Error('Unsupported media extension');
  await runMediaProcess('ffmpeg', [
    '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', input, '-t', '10',
    '-filter_complex', '[0:v]fps=10,scale=360:-1:flags=lanczos,split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer',
    '-an', '-loop', '0', '-f', 'gif', output
  ], 'FFmpeg video conversion');
};

const wipe = async chat => {
  const members = await q('select user_id from members where chat_id=$1', [chat]);
  await q('delete from photos where owner=$1', [chat]);
  await q('delete from chats where id=$1', [chat]);
  await gc(q);
  for (const m of members) io.to(m.user_id).emit('changed');
};

const roomsFor = async (me, onlyChat = null) => (await q(`with my_chats as (
    select chat_id from members where user_id=$1
  ), my_bots as (
    select distinct m.user_id bot_id from members m join my_chats mc on mc.chat_id=m.chat_id
    join users u on u.id=m.user_id and u.bot
  ), monthly_users as (
    select mb.bot_id, count(distinct x.user_id)::int monthly
    from my_bots mb join members b on b.user_id=mb.bot_id
    join chats d on d.id=b.chat_id and d.kind='dm'
    join members x on x.chat_id=d.id and x.user_id<>mb.bot_id
    where exists(select 1 from sessions z where z.user_id=x.user_id and z.active>now()-interval '30 days')
    group by mb.bot_id
  )
  select c.id,c.created_at,c.kind,c.title,c.about,c.avatar,c.locked,(select archived from members where chat_id=c.id and user_id=$1) archived,(select closed from members where chat_id=c.id and user_id=$1) closed,c.pinned,(select body from messages where id=c.pinned) pinned_body,c.public,c.link,(select json_agg(json_build_object('user_id',u.id,'role',m.role,'muted',m.muted,'bot',u.bot,'monthly',case when u.bot then coalesce((select monthly from monthly_users where bot_id=u.id),0) end,'denied',m.denied,'custom_title',m.custom_title,'read_at',m.read_at,'seen',u.seen,'hide',u.hide,'presence_mode',u.presence_mode,'banner',u.banner,'i_blocked',exists(select 1 from blocks bl where bl.user_id=$1 and bl.blocked=u.id),'blocked_me',exists(select 1 from blocks bl where bl.user_id=u.id and bl.blocked=$1),'profiles',json_build_object('username',u.username,'display',case when exists(select 1 from user_bans ub where ub.user_id=u.id) then 'اکانت بن‌شده' else u.display end,'bio',case when exists(select 1 from user_bans ub where ub.user_id=u.id) then null else u.bio end,'avatar',case when exists(select 1 from user_bans ub where ub.user_id=u.id) then null else u.avatar end,'name_color',u.name_color,'verified',u.verified,'hide',u.hide,'presence_mode',u.presence_mode,'banned',exists(select 1 from user_bans ub where ub.user_id=u.id))))
    from members m join users u on u.id=m.user_id where m.chat_id=c.id) members,
    (select json_build_object('body',body,'at',created_at) from messages where chat_id=c.id and created_at>(select gone from members where chat_id=messages.chat_id and user_id=$1) and not exists(select 1 from hidden h where h.message_id=messages.id and h.user_id=$1) order by created_at desc limit 1) last,
    (select count(*)::int from messages x join members me on me.chat_id=x.chat_id and me.user_id=$1 where x.chat_id=c.id and x.sender<>$1 and x.created_at>me.read_at) unread
    from chats c where exists(select 1 from members where chat_id=c.id and user_id=$1)
      and ($2::uuid is null or c.id=$2)
    order by coalesce((select max(created_at) from messages where chat_id=c.id),c.created_at) desc`, [me, onlyChat])).map(r => ({ ...r, count: r.members.length, members: r.members.filter(m => r.kind !== 'channel' || m.role !== 'member' || m.user_id === me || r.members.some(x => x.user_id === me && x.role !== 'member')).map(m => ({ ...m, seen: m.hide ? null : m.seen, online: !m.hide && m.presence_mode !== 'offline' && io.sockets.adapter.rooms.has(m.user_id) })) }));

const api = {
  sessions: async (me, a, s) => (await q('select id,ua,ip,created,active from sessions where user_id=$1 and expires>now() order by active desc', [me])).map(x => ({ ...x, current: x.id === s.data.sid })),
  async endSession(me, { id }) {
    const [x] = await q('delete from sessions where id=$1 and user_id=$2 returning id', [id, me]);
    if (x) io.in('s:' + x.id).disconnectSockets(true);
  },
  async setPerm(me, { chat, user, perm, on }) {
    if ((await role(chat, me)).role !== 'owner' || !['send_message','send_media','send_stickers','send_link','delete','invite','kick','add_admin','ban','mute','info','pin','story','call','call_manage'].includes(perm)) throw new Bad('مجاز نیست');
    await q("update members set denied=case when $4 then array_remove(denied,$3) else array_append(array_remove(denied,$3),$3) end where chat_id=$1 and user_id=$2 and role='admin'", [chat, user, perm, !!on]);
    await log(chat, me, (on ? 'allow ' : 'deny ') + perm, user); await notify(chat);
  },
  async adminTitle(me, { chat, user, title }) {
    if ((await role(chat, me)).role !== 'owner') throw new Bad('مجاز نیست');
    const [target] = await q("select role from members where chat_id=$1 and user_id=$2", [chat, user]);
    if (!target || target.role !== 'admin') throw new Bad('فقط برای مدیر گروه قابل تنظیم است');
    const clean = String(title || '').trim().slice(0,30) || null;
    await q('update members set custom_title=$3 where chat_id=$1 and user_id=$2', [chat, user, clean]);
    await log(chat, me, 'admin title', user);
    await notify(chat);
    return { title: clean };
  },
  async audit(me, { chat }) {
    if ((await role(chat, me)).role === 'member') throw new Bad('مجاز نیست');
    return q('select l.id,l.action,l.at,a.username actor,t.username target from audit l join users a on a.id=l.actor left join users t on t.id=l.target where chat_id=$1 order by l.at desc limit 50', [chat]);
  },
  rooms: async me => roomsFor(me),
  room: async (me, { chat }) => (await roomsFor(me, chat))[0] || null,
  me: async me => (await q('select username,display,bio,avatar,hide,verified,banner,birthday,presence_mode from users where id=$1', [me]))[0],
  async profile(me, data) {
    const updates = [], values = [];
    const set = (column, value) => { values.push(value); updates.push(column + '=$' + values.length); };
    if (data.display !== undefined) set('display', String(data.display || '').trim().slice(0,40) || null);
    if (data.bio !== undefined) set('bio', String(data.bio || '').trim().slice(0,140) || null);
    if (data.avatar !== undefined) {
      const avatar = data.avatar;
      if (avatar !== null && (typeof avatar !== 'string' || avatar.length > 150000 || !/^data:image\/(jpeg|gif|webp|png);base64,/.test(avatar))) throw new Bad('عکس نامعتبر است');
      set('avatar', avatar);
      if (avatar) await q('insert into photos(owner,data) select $1::uuid,$2::text where not exists(select 1 from photos where owner=$1::uuid and data=$2::text)', [me,avatar]);
      else await q('delete from photos where owner=$1', [me]);
    }
    if (data.hide !== undefined) set('hide', !!data.hide);
    if (data.banner !== undefined) {
      const banner = data.banner;
      if (banner !== null && (typeof banner !== 'string' || banner.length > 500000 || !banner.startsWith('data:image/jpeg;base64,'))) throw new Bad('بنر نامعتبر است');
      set('banner', banner);
    }
    if (data.birthday !== undefined) {
      const birthday = data.birthday ? String(data.birthday) : null;
      if (birthday && !/^\d{4}-\d{2}-\d{2}$/.test(birthday)) throw new Bad('تاریخ تولد نامعتبر است');
      if (birthday) {
        const d = new Date(birthday + 'T00:00:00Z');
        if (!Number.isFinite(d.getTime()) || d.toISOString().slice(0,10) !== birthday || d > new Date()) throw new Bad('تاریخ تولد نامعتبر است');
      }
      set('birthday', birthday);
    }
    if (data.presence_mode !== undefined) {
      const mode = String(data.presence_mode);
      if (!['online','offline','dnd'].includes(mode)) throw new Bad('وضعیت نامعتبر است');
      set('presence_mode', mode);
    }
    if (updates.length) {
      values.push(me);
      await q('update users set ' + updates.join(',') + ' where id=$' + values.length, values);
    }
    await presence(me);
  },
  devices: async me => (await q('select count(*)::int n from sessions where user_id=$1 and expires>now()', [me]))[0].n,
  pushKey: async () => {
    if (!PUSH_READY) throw new Bad('اعلان فوری هنوز روی سرور پیکربندی نشده است');
    return { publicKey: VAPID_PUBLIC_KEY };
  },
  async pushSubscribe(me, { subscription }) {
    if (!PUSH_READY) throw new Bad('اعلان فوری هنوز روی سرور پیکربندی نشده است');
    const endpoint = String(subscription?.endpoint || '');
    const p256dh = String(subscription?.keys?.p256dh || '');
    const auth = String(subscription?.keys?.auth || '');
    let parsed;
    try { parsed = new URL(endpoint); } catch { throw new Bad('اشتراک اعلان نامعتبر است'); }
    if (parsed.protocol !== 'https:' || endpoint.length > 2000 || !p256dh || !auth || p256dh.length > 300 || auth.length > 200)
      throw new Bad('اشتراک اعلان نامعتبر است');
    await q(`insert into push_subscriptions(user_id,endpoint,p256dh,auth)
      values($1,$2,$3,$4)
      on conflict(endpoint) do update set user_id=excluded.user_id,p256dh=excluded.p256dh,auth=excluded.auth,created_at=now()`,
      [me, endpoint, p256dh, auth]);
    return { enabled: true };
  },
  async pushUnsubscribe(me, { endpoint }) {
    await q('delete from push_subscriptions where user_id=$1 and endpoint=$2', [me, String(endpoint || '')]);
    return { enabled: false };
  },
  storage: async me => ({ quota: QUOTA, ...(await q('select coalesce(sum(size),0)::bigint used, count(*)::int n from files where owner=$1', [me]))[0] }),
  async endOthers(me, a, s) {
    await q('delete from sessions where user_id=$1 and token<>$2', [me, s.data.token]);
    for (const o of await io.in(me).fetchSockets()) if (o.id !== s.id) o.disconnect(true);
    return 1;
  },
  async pin(me, { id }) {
    const [m] = await q('select chat_id from messages where id=$1', [id]);
    if (!m) throw new Bad('پیام پیدا نشد');
    await canPost(m.chat_id, me);
    const r = await role(m.chat_id, me);
    if (r.kind === 'group' || r.kind === 'channel') need(r, 'pin');
    await q('update chats set pinned=case when pinned=$1 then null else $1 end where id=$2', [id, m.chat_id]);
    await notify(m.chat_id);
  },
  async resolve(me, { id }) {
    const name = String(id || '').replace(/^@/, '').trim().toLowerCase();
    const [u] = await q(`select id,username,bot,
        case when exists(select 1 from user_bans b where b.user_id=users.id) then 'اکانت بن‌شده' else coalesce(display,username) end title,
        case when exists(select 1 from user_bans b where b.user_id=users.id) then null else bio end about,
        case when exists(select 1 from user_bans b where b.user_id=users.id) then null else avatar end avatar,
        verified,hide,seen,presence_mode,banner,
        exists(select 1 from user_bans b where b.user_id=users.id) banned,
        exists(select 1 from blocks bl where bl.user_id=$2 and bl.blocked=users.id) as i_blocked,
        exists(select 1 from blocks bl where bl.user_id=users.id and bl.blocked=$2) as blocked_me
      from users where username=$1`, [name,me]);
    if (u) {
      const pair = [me, u.id].sort().join(',');
      const [dm] = await q("select id from chats where kind='dm' and pair=$1", [pair]);
      const online = !u.hide && u.presence_mode !== 'offline' && io.sockets.adapter.rooms.has(u.id);
      return { type:'user', ...u, dm:dm?.id || null, online, seen:u.hide ? null : u.seen };
    }
    const [chat] = await q(`select id,kind,title,about,avatar,
        (select count(*)::int from members where chat_id=chats.id) count,
        exists(select 1 from members where chat_id=chats.id and user_id=$2) as member
      from chats where (public and link=$1) or (kind in ('group','channel') and id::text=$1)`, [name,me]);
    return chat ? { type: 'chat', ...chat } : null;
  },
  async userMedia(me, { userId }) {
    const pair = [me, String(userId || '')].sort().join(',');
    const [dm] = await q("select id from chats where kind='dm' and pair=$1 and exists(select 1 from members where chat_id=chats.id and user_id=$2)", [pair, me]);
    if (!dm) return [];
    return (await q(`select id,body,file_id,file_name from messages
      where chat_id=$1 and created_at>(select gone from members where chat_id=$1 and user_id=$2)
        and not exists(select 1 from hidden where user_id=$2 and message_id=messages.id)
      order by created_at desc limit 200`, [dm.id, me])).reverse();
  },
  async myGifs(me, a, s) {
    const saved = await q('select file_id,file_name from saved_gifs where owner=$1 order by created_at desc', [me]);
    return saved.map(g => ({ ...g, url: linkGif(me, g.file_id, s.data.token) }));
  },
  async saveGif(me, { id }) {
    const [m] = await q('select chat_id,file_id,file_name from messages where id=$1 and file_id is not null', [id]);
    if (!m || !/\.gif$/i.test(m.file_name || '')) throw new Bad('این پیام گیف نیست');
    await role(m.chat_id, me);
    const added = await q('insert into saved_gifs(owner,file_id,file_name) values($1,$2,$3) on conflict(owner,file_id) do nothing returning file_id', [me,m.file_id,m.file_name]);
    return { added: added.length > 0 };
  },
  async gifLink(me, { file_id }, s) {
    if (!(await q('select 1 from saved_gifs where owner=$1 and file_id=$2', [me,file_id])).length) throw new Bad('این گیف در فهرست شما نیست');
    const [stored] = await q('select 1 from file_blobs where file_id=$1', [file_id]);
    if (!stored) throw new Bad('فایل اصلی این گیف در فضای ذخیره‌سازی پیدا نشد');
    return linkGif(me, file_id, s.data.token);
  },
  async deleteSavedGif(me, { file_id }) {
    const removed = await q('delete from saved_gifs where owner=$1 and file_id=$2 returning file_id', [me,file_id]);
    return { removed: removed.length > 0 };
  },
  async sendGif(me, { chat, file_id }) {
    await canPost(chat, me);
    const [g] = await q('select s.file_name,f.size from saved_gifs s join files f on f.id=s.file_id where s.owner=$1 and s.file_id=$2 and f.done', [me,file_id]);
    if (!g) throw new Bad('گیف پیدا نشد');
    const [message] = await q('insert into messages(chat_id,sender,body,file_id,file_name,size) values($1,$2,$3,$4,$3,$5) returning id', [chat,me,g.file_name,file_id,g.size]);
    await q('update members set closed=false where chat_id=$1', [chat]);
    await notify(chat, me, true, 'GIF', message.id);
  },
  async tracks(me, { chat }) {
    await role(chat, me);
    return q("select id,file_name from messages where chat_id=$1 and created_at>(select gone from members where chat_id=messages.chat_id and user_id=$2) and file_id is not null and file_name ~* '\\.(mp3|m4a|ogg|wav|weba|aac|flac)$' and not exists(select 1 from hidden h where h.message_id=messages.id and h.user_id=$2) order by created_at", [chat, me]);
  },
  async photos(me, { owner }) {
    const [u] = await q('select id from users where username=$1', [String(owner)]);
    const id = u?.id ?? owner;
    if (!u && !(await q('select 1 from chats where id=$1 and (public or exists(select 1 from members where chat_id=chats.id and user_id=$2))', [id, me])).length) throw new Bad('دسترسی ندارید');
    return q('select id,data from photos where owner=$1 order by created_at desc limit 20', [id]);
  },
  async delPhoto(me, { id }) {
    const [photo] = await q('select owner from photos where id=$1', [id]);
    if (!photo) throw new Bad('عکس پیدا نشد');
    const [userOwner] = await q('select id from users where id=$1', [photo.owner]);
    if (userOwner) {
      const [ownerUser] = await q('select bot from users where id=$1', [photo.owner]);
      if (photo.owner !== me && !(ownerUser?.bot && await api.isOwner(me))) throw new Bad('مجاز نیست');
      await q('delete from photos where id=$1 and owner=$2', [id, photo.owner]);
      await q('update users set avatar=(select data from photos where owner=$1 order by created_at desc limit 1) where id=$1', [photo.owner]);
      await presence(photo.owner);
      return;
    }
    const [chatOwner] = await q("select c.id from chats c join members m on m.chat_id=c.id where c.id=$1 and m.user_id=$2 and m.role='owner' and c.kind in ('group','channel')", [photo.owner, me]);
    if (!chatOwner) throw new Bad('فقط مالک گروه یا کانال می‌تواند عکس را حذف کند');
    await q('delete from photos where id=$1 and owner=$2', [id, photo.owner]);
    await q('update chats set avatar=(select data from photos where owner=$1 order by created_at desc limit 1) where id=$1', [photo.owner]);
    await notify(photo.owner);
  },
  async archive(me, { ids, on }) {
    for (const id of ids) if (on && await isProtected(q, id)) throw new Bad('این گفتگو قابل حذف، بایگانی یا ترک نیست');
    await q('update members set archived=$1 where user_id=$2 and chat_id=any($3::uuid[]) and chat_id not in (select id from chats where kind=\'saved\')', [!!on, me, ids]);
    io.to(me).emit('changed');
  },
  async chatDelete(me, { ids, all }) {
    if (!Array.isArray(ids)) throw new Bad('ورودی نامعتبر');
    const rows = [];
    for (const id of ids.slice(0, 50)) {
      const r = await role(id, me);
      if (await isProtected(q, id)) throw new Bad('این گفتگو قابل حذف، بایگانی یا ترک نیست');
      if (r.kind === 'saved' || (r.kind !== 'dm' && r.role === 'owner')) throw new Bad('چتی که مالک آن هستید از اینجا پاک نمی‌شود');
      rows.push({ id, ...r });
    }
    for (const r of rows) {
      if (r.kind === 'dm' && all) await wipe(r.id);
      else if (r.kind === 'dm') await q('update members set gone=now(), read_at=now(), closed=true, archived=false where chat_id=$1 and user_id=$2', [r.id, me]);
      else { await q('delete from members where chat_id=$1 and user_id=$2', [r.id, me]); await notify(r.id); }
    }
    io.to(me).emit('changed');
  },
  async destroy(me, { chat }) {
    if (await isProtected(q, chat)) throw new Bad('این گفتگو قابل حذف، بایگانی یا ترک نیست');
    const r = await role(chat, me);
    if (r.role !== 'owner' || (r.kind !== 'group' && r.kind !== 'channel')) throw new Bad('مجاز نیست');
    await wipe(chat);
  },
  async read(me, { chat }) {
    const r = await q('update members set read_at=now() where chat_id=$1 and user_id=$2 and read_at<(select max(created_at) from messages where chat_id=$1 and sender<>$2) returning 1', [chat, me]);
    if (r.length) await notify(chat);
  },
  async typing(me, { chat }) {
    await role(chat, me);
    for (const m of await q('select user_id from members where chat_id=$1 and user_id<>$2', [chat, me])) io.to(m.user_id).emit('typing', { chat, user: me });
  },
  async react(me, { id, emoji }) {
    if (!EMOJI.includes(emoji)) throw new Bad('نامعتبر');
    const [m] = await q('select chat_id from messages where id=$1', [id]);
    if (!m) throw new Bad('پیام پیدا نشد');
    await role(m.chat_id, me);
    await q(`update messages
      set reactions=reactions||jsonb_build_object($2::text,$3::text)
      where id=$1 and not (reactions ? $2::text)`, [id, me, emoji]);
    await notify(m.chat_id, me, false, '', id);
  },
  async forward(me, { id, chat }) {
    const [m] = await q('select m.*,u.username from messages m join users u on u.id=m.sender where m.id=$1', [id]);
    if (!m) throw new Bad('پیام پیدا نشد');
    await role(m.chat_id, me); await canPost(chat, me);
    const parts = m.album ? await q('select * from messages where album=$1 and chat_id=$2 order by created_at', [m.album, m.chat_id]) : [m];
    const album = m.album ? randomUUID() : null;
    for (const x of parts) await q('insert into messages(chat_id,sender,body,file_id,file_name,forwarded,album,size,duration) values($1,$2,$3,$4,$5,$6,$7,$8,$9)', [chat, me, x.body, x.file_id, x.file_name, m.forwarded || m.username, album, x.size, x.duration]);
    await notify(chat, me, true, m.body);
  },
  async invite(me, { chat, name }) {
    const r = await role(chat, me);
    if (r.kind !== 'group' || !can(r, 'invite')) throw new Bad('فقط مدیر گروه');
    if ((await q('select 1 from bans b join users u on u.id=b.user_id where b.chat_id=$1 and u.username=$2', [chat, String(name).toLowerCase()])).length) throw new Bad('این کاربر بن شده است');
    const [u] = await q('select id from users where username=$1', [String(name).toLowerCase()]);
    if (!u) throw new Bad('کاربر پیدا نشد');
    await join(chat, u.id); await notify(chat);
  },
  async moderate(me, { chat, user, action }) {
    const r = await role(chat, me);
    const [t] = await q('select role from members where chat_id=$1 and user_id=$2', [chat, user]);
    if ((r.kind !== 'group' && r.kind !== 'channel') || r.role === 'member' || user === me) throw new Bad('مجاز نیست');
    if (t && (t.role === 'owner' || (t.role === 'admin' && r.role !== 'owner'))) throw new Bad('مجاز نیست');
    if (action !== 'unban' && !t) throw new Bad('کاربر پیدا نشد');
    if (action === 'unadmin' && r.role !== 'owner') throw new Bad('مجاز نیست');
    if (action === 'admin') need(r, 'add_admin');
    const perm = { kick: 'kick', ban: 'ban', unban: 'ban', mute: 'mute', unmute: 'mute' }[action];
    if (perm) need(r, perm);
    const v = [chat, user];
    if (action === 'admin' || action === 'unadmin') await q('update members set role=$3, muted=false, denied=\'{}\', custom_title=case when $3=\'member\' then null else custom_title end where chat_id=$1 and user_id=$2', [...v, action === 'admin' ? 'admin' : 'member']);
    else if (action === 'mute' || action === 'unmute') await q('update members set muted=$3 where chat_id=$1 and user_id=$2', [...v, action === 'mute']);
    else if (action === 'unban') await q('delete from bans where chat_id=$1 and user_id=$2', v);
    else if (action === 'kick' || action === 'ban') {
      if (action === 'ban') await q('insert into bans values($1,$2) on conflict do nothing', v);
      await q('delete from members where chat_id=$1 and user_id=$2', v);
      io.to(user).emit('changed');
    } else throw new Bad('نامعتبر');
    await log(chat, me, action, user);
    await notify(chat);
  },
  async banned(me, { chat }) {
    need(await role(chat, me), 'ban');
    return q('select u.id,u.username from bans b join users u on u.id=b.user_id where b.chat_id=$1', [chat]);
  },
  async lock(me, { chat, locked }) {
    const r = await role(chat, me);
    if (r.kind !== 'group' || !can(r, 'mute')) throw new Bad('فقط مدیر گروه');
    await log(chat, me, locked ? 'lock' : 'unlock');
    await q('update chats set locked=$1 where id=$2', [!!locked, chat]); await notify(chat);
  },
  async leave(me, { chat }) {
    if (await isProtected(q, chat)) throw new Bad('این گفتگو قابل حذف، بایگانی یا ترک نیست');
    const r = await role(chat, me);
    if (r.kind !== 'group' && r.kind !== 'channel') throw new Bad('فقط گروه و کانال');
    if (r.kind === 'channel' && r.role === 'owner') throw new Bad('مدیر کانال نمی‌تواند خارج شود');
    await q('delete from members where chat_id=$1 and user_id=$2', [chat, me]);
    if (r.role === 'owner') await q("update members set role='owner' where chat_id=$1 and user_id=(select user_id from members where chat_id=$1 order by (role='admin') desc limit 1)", [chat]);
    io.to(me).emit('changed'); await notify(chat);
  },
  async password(me, { old, next }, s) {
    const [u] = await q('select pass from users where id=$1', [me]);
    if (typeof next !== 'string' || next.length < 8 || next.length > 72) throw new Bad('رمز تازه باید ۸ تا ۷۲ نویسه باشد');
    if (!(await bcrypt.compare(String(old), u.pass))) throw new Bad('رمز فعلی اشتباه است');
    await q('update users set pass=$1 where id=$2', [await bcrypt.hash(next, 10), me]);
    await q('delete from sessions where user_id=$1 and token<>$2', [me, s.data.token]);
    for (const other of await io.in(me).fetchSockets()) if (other.id !== s.id) other.disconnect(true);
  },
  async msgs(me, a) {
    const access = await role(a.chat, me);
    if (access.kind === 'channel') {
      return (await q(`with visible as (
        select m.* from messages m
        where m.chat_id=$1
          and m.created_at>(select gone from members where chat_id=m.chat_id and user_id=$2)
          and not exists(select 1 from hidden h where h.message_id=m.id and h.user_id=$2)
        order by m.created_at desc limit 200
      ), recorded as (
        insert into message_views(message_id,user_id)
        select id,$2 from visible where sender<>$2
        on conflict(message_id,user_id) do nothing
        returning message_id
      )
      select visible.*,
        ((select count(*)::int from message_views v where v.message_id=visible.id)
          + (select count(*)::int from recorded r where r.message_id=visible.id)) as view_count
      from visible order by visible.created_at desc`, [a.chat, me])).reverse();
    }
    return (await q('select *,0::int as view_count from messages where chat_id=$1 and created_at>(select gone from members where chat_id=messages.chat_id and user_id=$2) and not exists(select 1 from hidden h where h.message_id=messages.id and h.user_id=$2) order by created_at desc limit 200', [a.chat, me])).reverse();
  },
  async start(me, { names, title }) {
    if (!Array.isArray(names)) throw new Bad('ورودی نامعتبر');
    const wanted = [...new Set(names)];
    const ids = (wanted.length ? await q('select id from users where username=any($1)', [wanted]) : []).map(u => u.id);
    if (names.length && ids.length !== wanted.length) throw new Bad('کاربر پیدا نشد');
    title = String(title || '').trim().slice(0, 60) || null;
    if (!title && ids.length > 1) throw new Bad('برای گروه نام بنویسید');
    const other = ids[0] || me;
    const kind = title ? 'group' : other === me ? 'saved' : 'dm';
    const pair = title ? null : [me, other].sort().join();
    const [c] = await q('insert into chats(kind,title,pair) values($1,$2,$3) on conflict(pair) do update set pair=excluded.pair returning id', [kind, title, pair]);
    await join(c.id, me, 'owner');
    for (const id of title ? ids : [other]) await join(c.id, id);
    await notify(c.id); return c.id;
  },
  async channel(me, { name }) {
    const [c] = await q("insert into chats(kind,title) values('channel',$1) returning id", [String(name).slice(0, 60)]);
    await join(c.id, me, 'owner'); return c.id;
  },
  publics: () => q("select id,title,about,avatar from chats where kind='channel' and public order by created_at desc limit 50"),
  async setChat(me, { chat, name, about, avatar }) {
    const r = await role(chat, me);
    if (!can(r, 'info') || (r.kind !== 'group' && r.kind !== 'channel')) throw new Bad('فقط مدیر');
    await log(chat, me, 'info');
    if (avatar && (typeof avatar !== 'string' || avatar.length > 150000 || !avatar.startsWith('data:image/jpeg;base64,'))) throw new Bad('عکس نامعتبر است');
    await q('update chats set title=$1,about=$2,avatar=$3 where id=$4', [String(name || '').trim().slice(0, 60) || 'بی‌نام', String(about || '').slice(0, 200), avatar || null, chat]);
    await q('insert into photos(owner,data) select $1::uuid,$2::text where $2::text is not null and not exists(select 1 from photos where owner=$1::uuid and data=$2::text)', [chat, avatar || null]);
    await notify(chat);
  },
  async setType(me, { chat, pub, link }) {
    const r = await role(chat, me);
    if (r.role !== 'owner' || (r.kind !== 'channel' && r.kind !== 'group')) throw new Bad('فقط مدیر');
    if (pub && RESERVED.includes(link) && !(await q('select 1 from chats where id=$1 and link=$2', [chat, link])).length) throw new Bad('لینک نامعتبر است');
    if (pub && !/^[a-z0-9_]{5,32}$/.test(link)) throw new Bad('لینک نامعتبر است');
    if (pub && (await q('select 1 from chats where link=$1 and id<>$2 union all select 1 from users where username=$1', [link, chat])).length) throw new Bad('این لینک گرفته شده');
    await q('update chats set public=$1,link=$2 where id=$3', [!!pub, pub ? link : null, chat]);
    await notify(chat);
  },
  async join(me, { code }) {
    const [found] = await q("select id from chats where (kind in ('group','channel') and id::text=$1) or (public and link=$1)", [String(code)]);
    if (!found) throw new Bad('آیدی پیدا نشد');
    code = found.id;
    if ((await q('select 1 from bans where chat_id=$1 and user_id=$2', [code, me])).length) throw new Bad('این کاربر بن شده است');
    await join(code, me); await notify(code); return code;
  },
  async send(me, a) {
    const body = String(a.body || '').trim();
    if (!body || body.length > 4000) throw new Bad('متن پیام باید بین ۱ تا ۴۰۰۰ نویسه باشد');
    const message = await add(me, { chat:a.chat, body, reply:a.reply }, null, a.clientNonce || null);
    if (!message) {
      const [existing] = await q('select * from messages where sender=$1 and client_nonce=$2', [me, a.clientNonce]);
      return { duplicate:true, message:existing || null };
    }
    void onText(q, me, a.chat, body, a.reply)
      .then(chats => Promise.all(chats.map(chat => notify(chat, null, true, '', null, false))))
      .catch(error => console.error('Bot text processing failed:', error?.message || error));
    return { sent:true, message };
  },
  async botAction(me, { id, action }) {
    void onButton(q, me, id, String(action))
      .then(chats => Promise.all(chats.map(chat => notify(chat, null, true, '', null, false))))
      .catch(error => console.error('Bot button processing failed:', error?.message || error));
  },
  isOwner: async me => (await q('select 1 from users where id=$1 and username=$2', [me, 'commander04'])).length > 0,
  async adminUser(me, { user, action }) {
    if (!(await api.isOwner(me))) throw new Bad('مجاز نیست');
    const [target] = await q('select id,username,bot from users where username=$1', [String(user || '').toLowerCase()]);
    if (!target || target.id === me || target.bot || target.username === 'commander04') throw new Bad('این حساب قابل مدیریت نیست');
    if (!['verify','unverify','ban','unban'].includes(action)) throw new Bad('عملیات نامعتبر است');
    if (action === 'verify' || action === 'unverify') {
      await q('update users set verified=$2 where id=$1', [target.id, action === 'verify']);
    } else if (action === 'ban') {
      await q('insert into user_bans(user_id,banned_by) values($1,$2) on conflict(user_id) do update set banned_by=excluded.banned_by,banned_at=now()', [target.id, me]);
      await q('delete from sessions where user_id=$1', [target.id]);
      io.in(target.id).disconnectSockets(true);
    } else {
      await q('delete from user_bans where user_id=$1', [target.id]);
    }
    await presence(target.id);
    io.emit('changed');
    return { verified: (await q('select verified from users where id=$1', [target.id]))[0].verified, banned: (await q('select 1 from user_bans where user_id=$1', [target.id])).length > 0 };
  },
  async botEdit(me, { target = BOT, targetId, name, bio, avatar, username }) {
    if (!(await api.isOwner(me))) throw new Bad('مجاز نیست');
    const botName = String(target || BOT).replace(/^@/, '').toLowerCase();
    const [bot] = targetId
      ? await q('select id,username from users where id=$1 and bot', [targetId])
      : await q('select id,username from users where username=$1 and bot', [botName]);
    if (!bot) throw new Bad('حساب ربات پیدا نشد');
    if (name !== undefined) await q('update users set display=$2 where id=$1', [bot.id, String(name).trim().slice(0, 40) || 'DarkKnight Studio']);
    if (bio !== undefined) await q('update users set bio=$2 where id=$1', [bot.id, String(bio).trim().slice(0, 140)]);
    if (username !== undefined) {
      const u = String(username).replace(/^@/, '').trim().toLowerCase();
      if (!/^[a-z0-9_]{3,24}$/.test(u) || (RESERVED.includes(u) && u !== bot.username) || (await q('select 1 from users where username=$1 and id<>$2 union all select 1 from chats where link=$1', [u, bot.id])).length) throw new Bad('این نام کاربری گرفته شده');
      await q('update users set username=$2 where id=$1', [bot.id, u]);
    }
    if (avatar !== undefined) {
      if (avatar !== null && (typeof avatar !== 'string' || avatar.length > 150000 || !/^data:image\/(jpeg|gif|webp|png);base64,/.test(avatar))) throw new Bad('عکس نامعتبر است');
      await q('update users set avatar=$2 where id=$1', [bot.id, avatar]);
      if (avatar === null) await q('delete from photos where owner=$1', [bot.id]);
      else await q('insert into photos(owner,data) select $1,$2 where not exists(select 1 from photos where owner=$1 and data=$2)', [bot.id, avatar]);
    }
    await presence(bot.id);
  },
  async adminProfileEdit(me, { targetId, name, bio, username }) {
    if (!(await api.isOwner(me))) throw new Bad('مجاز نیست');
    const [target] = await q('select id,username,bot from users where id=$1', [targetId]);
    if (!target || target.bot || target.id === me || target.username === 'commander04') throw new Bad('این حساب قابل ویرایش نیست');
    if (name !== undefined) await q('update users set display=$2 where id=$1', [target.id,String(name).trim().slice(0,40) || null]);
    if (bio !== undefined) await q('update users set bio=$2 where id=$1', [target.id,String(bio).trim().slice(0,140) || null]);
    if (username !== undefined) {
      const next = String(username).replace(/^@/, '').trim().toLowerCase();
      if (!/^[a-z0-9_]{3,24}$/.test(next) || RESERVED.includes(next) ||
        (await q('select 1 from users where username=$1 and id<>$2 union all select 1 from chats where link=$1', [next,target.id])).length)
        throw new Bad('این آیدی قابل استفاده نیست');
      await q('update users set username=$2 where id=$1', [target.id,next]);
    }
    await presence(target.id);
    io.emit('changed');
    const [updated] = await q('select id,username,display,bio from users where id=$1', [target.id]);
    return updated;
  },
  async block(me, { user, on }) {
    const [u] = await q('select id,bot from users where username=$1', [String(user)]);
    if (!u || u.bot || u.id === me) throw new Bad('مجاز نیست');
    await q(on ? 'insert into blocks values($1,$2) on conflict do nothing' : 'delete from blocks where user_id=$1 and blocked=$2', [me,u.id]);
    io.to(u.id).emit('changed');
    io.to(me).emit('changed');
    return api.blockStatus(me, { user });
  },
  blockStatus: async (me, { user }) => {
    const [u] = await q('select id from users where username=$1', [String(user)]);
    if (!u) return { iBlocked:false, blockedMe:false };
    const [s] = await q(`select
      exists(select 1 from blocks where user_id=$1 and blocked=$2) as "iBlocked",
      exists(select 1 from blocks where user_id=$2 and blocked=$1) as "blockedMe"`, [me,u.id]);
    return s;
  },
  blocked: async (me, { user }) => (await q('select 1 from blocks b join users u on u.id=b.blocked where b.user_id=$1 and u.username=$2', [me, String(user)])).length > 0,
  async attach(me, a) {
    await canPost(a.chat, me);
    const [f] = await q('select * from files where id::text=$1 and owner=$2 and done and not attached', [a.upload, me]);
    if (!f) throw new Bad('فایل پیدا نشد');
    const [targetBot] = await q(`select u.id,u.username from members m join users u on u.id=m.user_id join chats c on c.id=m.chat_id
      where m.chat_id=$1 and m.user_id<>$2 and c.kind='dm' and u.bot limit 1`, [a.chat, me]);
    if (targetBot?.username === 'gifbot') {
      const [st] = await q('select state from bot_state where user_id=$1', [me]);
      if (st?.state !== 'gifbot:awaiting_media') throw new Bad('اول /start را برای GIF Bot بفرست');
      const input = resolvePath('uploads', String(f.id));
      const outputId = randomUUID();
      const output = resolvePath('uploads', outputId);
      const failReply = async message => {
        await q("insert into messages(chat_id,sender,body) values($1,$2,$3)", [a.chat, targetBot.id, message]);
        await notify(a.chat, targetBot.id, true, message);
      };
      if (!MEDIA_EXT.test(f.name)) {
        await q('delete from files where id=$1', [f.id]);
        await unlink(input).catch(() => {});
        await failReply('این نوع فایل پشتیبانی نمی‌شود. عکس یا ویدیوی رایج مثل JPG، PNG، WEBP، GIF، MP4، MOV یا WEBM بفرست.');
        return;
      }
      if (Number(f.size) > 50 * 1024 * 1024) {
        await q('delete from files where id=$1', [f.id]);
        await unlink(input).catch(() => {});
        await failReply('حجم فایل برای ساخت GIF حداکثر ۵۰ مگابایت است.');
        return;
      }
      try {
        const inputInfo = await stat(input);
        if (!inputInfo.isFile() || inputInfo.size !== Number(f.size)) throw new Error('Uploaded media is missing or incomplete');
        if (/\.gif$/i.test(f.name)) {
          // A GIF uploaded by the user is already a GIF: keep the original bytes and frames.
          const gifBytes = await readFile(input);
          const gifHash = createHash('sha256').update(gifBytes).digest('hex');
          const client = await db.connect();
          try {
            await client.query('begin');
            await client.query('insert into file_blobs(file_id,data,sha256) values($1,$2,$3) on conflict(file_id) do update set data=excluded.data,sha256=excluded.sha256', [f.id, gifBytes, gifHash]);
            await client.query('update files set attached=true,done=true where id=$1', [f.id]);
            await client.query("insert into messages(chat_id,sender,body,file_id,file_name,size) values($1,$2,'GIF',$3,$4,$5)", [a.chat, targetBot.id, f.id, f.name, f.size]);
            await client.query('commit');
          } catch (error) { await client.query('rollback'); throw error; }
          finally { client.release(); }
        } else {
          await makeGif(input, output, f.name);
          const info = await stat(output);
          if (!info.isFile() || !info.size) throw new Error('Converter produced an empty GIF');
          const gifBytes = await readFile(output);
          const gifHash = createHash('sha256').update(gifBytes).digest('hex');
          const client = await db.connect();
          try {
            await client.query('begin');
            await client.query("insert into files(id,owner,size,name,done,attached) values($1,$2,$3,'gif.gif',true,true)", [outputId, targetBot.id, info.size]);
            await client.query('insert into file_blobs(file_id,data,sha256) values($1,$2,$3)', [outputId, gifBytes, gifHash]);
            await client.query("insert into messages(chat_id,sender,body,file_id,file_name,size) values($1,$2,'GIF',$3,'gif.gif',$4)", [a.chat, targetBot.id, outputId, info.size]);
            await client.query('commit');
          } catch (error) { await client.query('rollback'); throw error; }
          finally { client.release(); }
          await q('delete from files where id=$1', [f.id]);
          await unlink(input).catch(() => {});
        }
        await q('delete from bot_state where user_id=$1', [me]);
        await notify(a.chat, targetBot.id, true, 'GIF آماده شد');
      } catch (error) {
        console.error('GIF conversion failed:', { name:f.name, size:f.size, inputExists:await stat(input).then(()=>true,()=>false), error:error?.stack || error?.message || String(error) });
        const [removedInput] = await q('delete from files where id=$1 and not attached returning id', [f.id]).catch(() => []);
        if (removedInput) await unlink(input).catch(() => {});
        const [removedOutput] = await q('delete from files where id=$1 and not attached returning id', [outputId]).catch(() => []);
        if (removedOutput) await unlink(output).catch(() => {});
        await failReply('تبدیل به GIF انجام نشد. فایل احتمالاً خراب است یا کُدک آن پشتیبانی نمی‌شود؛ فایل JPG، PNG، WEBP یا MP4 استاندارد را امتحان کن.');
      }
      return;
    }
    await add(me, { chat:a.chat, reply:a.reply, album:a.album, name:f.name, size:f.size, duration:Math.round(Number(a.duration)) || null, body:String(a.caption || '').trim().slice(0,4000) || f.name }, f.id);
    await q('update files set attached=true where id=$1', [f.id]);
  },
  async link(me, { id }, s) {
    const [m] = await q('select chat_id from messages where id=$1 and file_id is not null', [id]);
    if (!m) throw new Bad('فایل پیدا نشد');
    await role(m.chat_id, me);
    return link(me, id, s.data.token);
  },
  async edit(me, a) {
    if (typeof a.body !== 'string' || !a.body.trim() || a.body.length > 4000) throw new Bad('متن پیام باید بین ۱ تا ۴۰۰۰ نویسه باشد');
    const [m] = await q('select chat_id from messages where id=$1 and sender=$2 and file_id is null and forwarded is null', [a.id, me]);
    if (!m) throw new Bad('مجاز نیست');
    await canPost(m.chat_id, me);
    await q('update messages set body=$1,edited_at=now() where id=$2 and sender=$3', [a.body, a.id, me]);
    await notify(m.chat_id, me, false, '', a.id);
  },
  async remove(me, a) {
    const [m] = await q('select * from messages where id=$1', [a.id]);
    if (!m) return;
    const r = await role(m.chat_id, me);
    if ((await q('select 1 from users where id=$1 and bot', [m.sender])).length) throw new Bad('پیام ربات قابل حذف نیست');
    const parts = m.album ? await q('select * from messages where album=$1 and chat_id=$2 and sender=$3', [m.album, m.chat_id, m.sender]) : [m];
    if (!a.all) {
      for (const x of parts) await q('insert into hidden values($1,$2) on conflict do nothing', [me, x.id]);
      io.to(me).emit('changed'); return;
    }
    if (m.sender !== me) {
      const [t] = await q('select role from members where chat_id=$1 and user_id=$2', [m.chat_id, m.sender]);
      if ((r.kind !== 'group' && r.kind !== 'channel') || !can(r, 'delete') || t?.role === 'owner' || (t?.role === 'admin' && r.role !== 'owner')) throw new Bad('مجاز نیست');
    }
    if (m.sender !== me) await log(m.chat_id, me, 'delete', m.sender);
    for (const x of parts) {
      await q('delete from messages where id=$1', [x.id]);
      }
    await gc(q);
    await notify(m.chat_id, me, true, '', null, false);
  },
  async logout(me, a, s) { await q('delete from sessions where token=$1', [s.data.token]); setTimeout(() => s.disconnect(), 100); },
};

const presence = async (me, online, seen = null) => {
  for (const m of await q('select distinct user_id from members where chat_id in (select chat_id from members where user_id=$1)', [me])) {
    io.to(m.user_id).emit('presence', { userId: me, online, seen });
  }
};
const hits = new Map();
setInterval(() => hits.clear(), 60000);
io.on('connection', s => {
  s.join('s:' + s.data.sid);
  ensureSaved(s.data.me).then(() => official(q, s.data.me)).then(() => {
    s.emit('ready');
    s.emit('me', s.data.me);
  }).catch(e => {
    console.error('Payam account initialization failed:', e.message);
    s.emit('ready');
    s.emit('me', s.data.me);
  });
  s.on('disconnect', async () => {
    try {
      const stillOnline = io.sockets.adapter.rooms.has(s.data.me);
      let seen = null;
      if (!stillOnline) {
        const [updated] = await q('update users set seen=now() where id=$1 returning seen', [s.data.me]);
        seen = updated?.seen || null;
      }
      await presence(s.data.me, stillOnline, seen);
    } catch (e) { console.error(e.message); }
  });
  s.join(s.data.me); presence(s.data.me, true, null).catch(e => console.error(e.message));
  for (const [name, fn] of Object.entries(api)) s.on(name, async (args, ack) => {
    if (typeof ack !== 'function') return;
    try {
      const read = ['rooms', 'room', 'msgs', 'link', 'read', 'typing', 'me', 'blocked', 'blockStatus', 'isOwner', 'resolve', 'userMedia', 'tracks', 'photos', 'myGifs', 'gifLink', 'pushKey'].includes(name);
      const key = s.data.me + (read ? 'r' : ''), n = (hits.get(key) || 0) + 1; hits.set(key, n);
      if (n > (read ? 1500 : 150)) throw new Bad('تلاش زیاد؛ یک دقیقه صبر کنید');
      if (!(await q('update sessions set active=now() where token=$1 and expires>now() returning 1', [s.data.token])).length) return s.disconnect(true);
      ack({ data: await fn(s.data.me, args || {}, s) });
    }
    catch (e) { ack({ error: e instanceof Bad ? e.message : 'خطا در سرور' }); }
  });
});
const PORT = Number(process.env.PORT || 3000);
http.listen(PORT, '0.0.0.0', () => console.log(`Payam Messenger listening on 0.0.0.0:${PORT}`));

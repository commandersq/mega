import { BOT, CHANNEL, OWNER } from './official.js';

export const isProtected = async (q, chat) => (await q(`select 1 from chats c where c.id=$1 and ((c.kind='channel' and c.link=$2)
  or (c.kind='dm' and exists(select 1 from members m join users u on u.id=m.user_id where m.chat_id=c.id and u.bot)))`, [chat, CHANNEL])).length > 0;

const cancel = [[['❌ لغو', 'cancel']]];
const menu = [[['📱 نشست‌های فعال', 'sessions']], [['✏️ تغییر نام', 'name'], ['📝 تغییر بیو', 'bio']], [['💬 پشتیبانی', 'support']]];

const say = async (q, chat, bot, body, buttons = null) => {
  const [m] = await q('insert into messages(chat_id,sender,body,buttons,created_at) values($1,$2,$3,$4,clock_timestamp()) returning id', [chat, bot, body.slice(0, 4000), buttons && JSON.stringify(buttons)]);
  await q('update members set closed=false where chat_id=$1', [chat]);
  return m.id;
};
const botIn = async (q, chat) => (await q(`select u.id from chats c join members m on m.chat_id=c.id join users u on u.id=m.user_id where c.id=$1 and c.kind='dm' and u.bot`, [chat]))[0]?.id;
const user = async (q, id) => (await q('select username,display,bio from users where id=$1', [id]))[0];
const state = (q, me, s) => s ? q('insert into bot_state values($1,$2) on conflict(user_id) do update set state=$2', [me, s]) : q('delete from bot_state where user_id=$1', [me]);

export async function onText(q, me, chat, text, reply) {
  const bot = await botIn(q, chat);
  if (!bot) return [];
  const u = await user(q, me), value = String(text).trim();
  const [botAccount] = await q('select username from users where id=$1', [bot]);
  if (botAccount?.username === 'botfather') return [];
  if (botAccount?.username === 'gifbot') {
    if (value === '/start') {
      await state(q, me, 'gifbot:awaiting_media');
      await say(q, chat, bot, `سلام ${u.display || u.username} عزیز! 👋\nخوش اومدی؛ لطفاً عکس یا ویدیوی موردنظرت رو بفرست تا برات به گیف تبدیلش کنم.`);
    } else {
      await say(q, chat, bot, 'برای ساخت گیف، لطفاً یک عکس یا ویدیو ارسال کن.');
    }
    return [chat];
  }
  if (botAccount?.username === BOT && value === '/owner') {
    if (u.username !== OWNER) {
      await say(q, chat, bot, '⛔ این دستور فقط برای مالک پیام‌رسان فعال است.');
      return [chat];
    }
    const [users, groups, channels, botAccounts] = await Promise.all([
      q('select id,username from users where not bot order by username'),
      q("select id,title from chats where kind='group' order by title nulls last,id"),
      q("select id,title,link from chats where kind='channel' order by title nulls last,id"),
      q('select id,username from users where bot order by username')
    ]);
    const lines = [
      '👤 کاربران (' + users.length + ')',
      ...users.map((x, i) => (i + 1) + '. @' + x.username + ' | ' + x.id),
      '',
      '👥 گروه‌ها (' + groups.length + ')',
      ...groups.map((x, i) => (i + 1) + '. ' + (x.title || 'بدون نام') + ' | ' + x.id),
      '',
      '📢 کانال‌ها (' + channels.length + ')',
      ...channels.map((x, i) => (i + 1) + '. ' + (x.title || 'بدون نام') + (x.link ? ' (@' + x.link + ')' : '') + ' | ' + x.id),
      '',
      '🤖 بات‌ها (' + botAccounts.length + ')',
      ...botAccounts.map((x, i) => (i + 1) + '. @' + x.username + ' | ' + x.id)
    ];
    const chunks = [];
    let chunk = '';
    for (const line of lines) {
      const next = chunk ? chunk + '\n' + line : line;
      if (next.length > 3500 && chunk) {
        chunks.push(chunk);
        chunk = line;
      } else chunk = next;
    }
    if (chunk) chunks.push(chunk);
    for (let i = 0; i < chunks.length; i++) {
      const heading = chunks.length > 1 ? 'فهرست شناسه‌ها (' + (i + 1) + '/' + chunks.length + ')\n\n' : '';
      await say(q, chat, bot, heading + chunks[i]);
    }
    return [chat];
  }
  const cast = value.match(/^همگانی[\s:]+([\s\S]+)/);
  if (cast) {
    if (u.username !== OWNER) return [];
    await state(q, me, 'cast:' + cast[1].slice(0, 4000));
    await say(q, chat, bot, `متن:\n${cast[1].slice(0, 3900)}\n\nتأیید می‌کنی؟`, [[['✅ بله', 'yes'], ['❌ خیر', 'no']]]);
    return [chat];
  }
  if (value === '/start') { await state(q, me); await say(q, chat, bot, `سلام @${u.username} عزیز، خوشحالم که اینجایی! 👋\nچه کمکی از دستم برمیاد؟`, menu); return [chat]; }
  if (u.username === OWNER && reply) {
    const [s] = await q('select user_id from support where message_id=$1', [reply]);
    if (s) {
      const [c] = await q('select id from chats where pair=$1', [[s.user_id, bot].sort().join()]);
      if (c) { await say(q, c.id, bot, '📩 پاسخ پشتیبانی:\n' + value); await say(q, chat, bot, '✅ پاسخ برای کاربر ارسال شد.'); return [chat, c.id]; }
    }
  }
  const [w] = await q('select state from bot_state where user_id=$1', [me]);
  if (!w) { await say(q, chat, bot, 'برای دیدن منو /start را بفرست.'); return [chat]; }
  await state(q, me);
  if (w.state === 'name') { await q('update users set display=$2 where id=$1', [me, value.slice(0, 40)]); await say(q, chat, bot, `✅ اسمت به «${value.slice(0, 40)}» تغییر کرد.`); return [chat]; }
  if (w.state === 'bio') { await q('update users set bio=$2 where id=$1', [me, value.slice(0, 140)]); await say(q, chat, bot, '✅ بیوی تو به‌روز شد.'); return [chat]; }
  const out = [chat];
  const [o] = await q('select id from users where username=$1', [OWNER]);
  if (o) {
    const [c] = await q("insert into chats(kind,pair) values('dm',$1) on conflict(pair) do update set pair=excluded.pair returning id", [[o.id, bot].sort().join()]);
    await q('insert into members(chat_id,user_id) values($1,$2),($1,$3) on conflict do nothing', [c.id, o.id, bot]);
    const id = await say(q, c.id, bot, `🆘 پشتیبانی از @${u.username}:\n${value}\n\nبرای پاسخ، روی همین پیام «پاسخ» بزن.`);
    await q('insert into support values($1,$2)', [id, me]);
    out.push(c.id);
  }
  await say(q, chat, bot, o ? '✅ پیامت برای پشتیبانی ارسال شد. به‌زودی همین‌جا بهت جواب داده می‌شود.' : 'پشتیبانی فعلاً در دسترس نیست.');
  return out;
}

export async function onButton(q, me, id, action) {
  const [m] = await q('select chat_id,buttons from messages where id=$1', [id]);
  const bot = m && await botIn(q, m.chat_id);
  if (!bot || !(await q('select 1 from members where chat_id=$1 and user_id=$2', [m.chat_id, me])).length || !m.buttons?.flat().some(b => b[1] === action)) return [];
  const u = await user(q, me), chat = m.chat_id;
  if (action === 'yes' || action === 'no') {
    if (u.username !== OWNER) return [];
    // حذف و خواندن در یک مرحله، تا دو بار زدن «بله» دو بار ارسال نکند
    const [w] = await q("delete from bot_state where user_id=$1 and state like 'cast:%' returning state", [me]);
    await q('update messages set buttons=null where id=$1', [id]);
    if (!w) return [chat];
    if (action === 'no') { await say(q, chat, bot, 'ارسال همگانی لغو شد.'); return [chat]; }
    const out = [chat];
    for (const t of await q('select id from users where not bot and id<>$1', [me])) {
      const [c] = await q("insert into chats(kind,pair) values('dm',$1) on conflict(pair) do update set pair=excluded.pair returning id", [[t.id, bot].sort().join()]);
      await q('insert into members(chat_id,user_id) values($1,$2),($1,$3) on conflict do nothing', [c.id, t.id, bot]);
      await say(q, c.id, bot, w.state.slice(5));
      out.push(c.id);
    }
    await say(q, chat, bot, `✅ برای ${out.length - 1} کاربر ارسال شد.`);
    return out;
  }
  await state(q, me, ['name', 'bio', 'support'].includes(action) ? action : null);
  if (action === 'sessions') {
    const list = await q('select ua,ip,active from sessions where user_id=$1 and expires>now() order by active desc limit 10', [me]);
    await say(q, chat, bot, '📱 نشست‌های فعال:\n\n' + list.map((s, i) => `${i + 1}. ${s.ua?.match(/\(([^)]*)\)/)?.[1] ?? 'دستگاه نامشخص'}\nIP: ${s.ip ?? '?'}\n${new Date(s.active).toLocaleString('fa-IR', { timeZone: 'Asia/Tehran' })}`).join('\n\n') + '\n\nبرای خارج کردن دستگاه‌ها: تنظیمات ← دستگاه‌ها');
  } else if (action === 'name') await say(q, chat, bot, `اسم فعلی‌ات: ${u.display || u.username}\nاسم جدیدت را همین‌جا بفرست.`, cancel);
  else if (action === 'bio') await say(q, chat, bot, `بیوی فعلی‌ات: ${u.bio || 'خالی'}\nبیوی جدیدت را همین‌جا بفرست.`, cancel);
  else if (action === 'support') await say(q, chat, bot, 'پیامت را بفرست تا به پشتیبانی برسانم.', cancel);
  else await say(q, chat, bot, 'لغو شد.', menu);
  return [chat];
}

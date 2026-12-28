export const BOT = 'darkknight_studiobot', CHANNEL = 'darkknight_studio', OWNER = 'commander04';
export const BOTFATHER = 'botfather', GIFBOT = 'gifbot';
export const RESERVED = [BOT, CHANNEL, BOTFATHER, GIFBOT];
const TITLE = 'DarkKnight Studio';

export async function official(q, me) {
  await q("insert into users(username,pass,display,bio,bot) values($1,'!',$2,$3,true) on conflict(username) do nothing", [BOT, TITLE, 'حساب رسمی DarkKnight Studio']);
  await q("insert into users(username,pass,display,bio,bot) values('botfather','!','BotFather','ربات رسمی مدیریت بات‌ها',true) on conflict(username) do nothing");
  await q("insert into users(username,pass,display,bio,bot) values('gifbot','!','GIF Bot','تبدیل عکس و ویدیو به گیف',true) on conflict(username) do nothing");
  const [bot] = await q('select id from users where username=$1 and bot', [BOT]);
  if (!bot) return console.error(`@${BOT} قبلاً توسط یک حساب عادی گرفته شده است`);
  await q(`update messages msg
    set body = 'سلام ' || u.username || '، به پیام خوش آمدی! 🎉' || E'\\n' ||
      'حساب @' || u.username || ' با موفقیت ساخته شد. تبریک!' || E'\\n' ||
      'اینجا چت خصوصی، گروه، کانال، پیام‌های ذخیره‌شده و ارسال فایل داری.' || E'\\n' ||
      'کانال رسمی ما: @' || $2
    from chats c
    join members recipient on recipient.chat_id=c.id and recipient.user_id<>$1
    join users u on u.id=recipient.user_id and not u.bot
    where msg.chat_id=c.id and msg.sender=$1 and c.kind='dm'
      and msg.body ilike 'سلام %، به DarkGap خوش آمدی! 🎉%'`, [bot.id, CHANNEL]);
  const [owner] = await q('select id from users where username=$1', [OWNER]);
  if (owner) {
    await q(`insert into chats(kind,title,about,public,link) values('channel',$1,'کانال رسمی DarkKnight Studio',true,$2) on conflict(link) do nothing`, [TITLE, CHANNEL]);
    const [c] = await q(`select id from chats c where link=$1 and kind='channel'
      and not exists(select 1 from members where chat_id=c.id and role='owner' and user_id<>$2)`, [CHANNEL, owner.id]);
    if (c) {
      await q("insert into members(chat_id,user_id,role) values($1,$2,'owner') on conflict do nothing", [c.id, owner.id]);
      await q("insert into members(chat_id,user_id,role) values($1,$2,'admin') on conflict do nothing", [c.id, bot.id]);
    } else console.error(`@${CHANNEL} در اختیار گفتگوی دیگری است`);
  }
  await q(`insert into members(chat_id,user_id) select c.id,u.id from chats c, users u where c.kind='channel' and c.link=$2 and u.id=$1
    and exists(select 1 from members x join users b on b.id=x.user_id where x.chat_id=c.id and b.bot) on conflict do nothing`, [me, CHANNEL]);
  await q(`update members set archived=false, closed=false where user_id=$1 and chat_id in (select id from chats where link=$2
    union select m.chat_id from members m join users u on u.id=m.user_id join chats c on c.id=m.chat_id where u.bot and c.kind='dm')`, [me, CHANNEL]);
  // یک تراکنش: یا پیام ثبت می‌شود یا هیچ‌چیز، و در اتصال بعدی دوباره تلاش می‌شود
  await q(`with u as (select id,username from users where id=$1 and id<>$2),
    w as (insert into welcomed(user_id) select id from u on conflict do nothing returning user_id),
    c as (insert into chats(kind,pair) select 'dm', $3 from w on conflict(pair) do update set pair=excluded.pair returning id),
    m as (insert into members(chat_id,user_id) select c.id, x from c, unnest(array[$1,$2]::uuid[]) x on conflict do nothing)
    insert into messages(chat_id,sender,body) select c.id, $2,
      'سلام ' || u.username || '، به پیام خوش آمدی! 🎉' || E'\\n' || 'حساب @' || u.username || ' با موفقیت ساخته شد. تبریک!' || E'\\n' ||
      'اینجا چت خصوصی، گروه، کانال، پیام‌های ذخیره‌شده و ارسال فایل داری.' || E'\\n' || 'کانال رسمی ما: @' || $4 from c, u`,
    [me, bot.id, [me, bot.id].sort().join(), CHANNEL]);
}

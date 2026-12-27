import { useEffect, useState } from 'react';
import { MoreVertical } from 'lucide-react';
import { call } from './api';
import { tr } from './i18n';
import { ask } from './dialog';
import { Channel } from './Make';
import { Badge } from './Badge';
import { presenceTone } from './Pages';

type M = { denied: string[]; user_id: string; role: string; muted: boolean; online: boolean; hide?: boolean; presence_mode?: 'online' | 'offline' | 'dnd'; custom_status?: string | null; profiles: { username: string; verified?: boolean; custom_status?: string | null; presence_mode?: 'online' | 'offline' | 'dnd'; hide?: boolean } };
type Room = { id: string; kind: string; about: string | null; locked: boolean; public: boolean; link: string | null; count: number; members: M[] };
export default function Group({ room, me, edit, profile }: { room: Room; me: string; edit: () => void; profile: (u: string) => void }) {
  const [menu, setMenu] = useState('');
  const [banned, setBanned] = useState<{ id: string; username: string }[] | null>(null);
  const [error, setError] = useState('');
  const role = room.members.find(m => m.user_id === me)?.role;
  const owner = role === 'owner', admin = owner || role === 'admin', group = room.kind === 'group';
  const [logs, setLogs] = useState<{ id: string; action: string; at: string; actor: string; target: string | null }[] | null>(null);
  const perms = [['delete', 'حذف پیام'], ['invite', 'افزودن عضو'], ['kick', 'حذف عضو'], ['ban', 'بن کردن'], ['mute', 'بستن ارسال'], ['info', 'ویرایش اطلاعات'], ['pin', 'سنجاق']];
  const act = (event: string, args: object) => call(event, { chat: room.id, ...args }).then(() => { setError(''); setMenu(''); if (banned) load(); }, e => setError(e.message));
  const load = () => call<{ id: string; username: string }[]>('banned', { chat: room.id }).then(setBanned, e => setError(e.message));
  useEffect(() => { setBanned(null); setMenu(''); }, [room.id]);
  const item = (label: string, action: string, user: string) => <button onClick={() => act('moderate', { user, action })}>{tr(label)}</button>;
  const list = <>{room.members.map(m => <div key={m.user_id}>
    <div className="member">
      <button className="row" onClick={() => profile(m.profiles.username)}><span><b>{m.profiles.username}<Badge user={m.profiles.username} verified={m.profiles.verified} /></b>
        {m.profiles.custom_status && <small className="status-chip">{presenceTone({online:m.online,hide:m.profiles.hide,presence_mode:m.profiles.presence_mode}) !== 'none' && <i className={'chat-status-dot ' + presenceTone({online:m.online,hide:m.profiles.hide,presence_mode:m.profiles.presence_mode})} />}{m.profiles.custom_status}</small>}
        <small>{m.role === 'owner' ? tr('مالک') : m.role === 'admin' ? tr('ادمین') : m.muted ? tr('ارسال بسته') : tr('عضو')}</small></span></button>
      {admin && m.user_id !== me && m.role !== 'owner' && (owner || m.role === 'member') && <button aria-label="more" onClick={() => setMenu(menu === m.user_id ? '' : m.user_id)}><MoreVertical size={20} /></button>}
    </div>
    {menu === m.user_id && <div className="modmenu">
      {owner && (m.role === 'admin' ? item('برداشتن ادمین', 'unadmin', m.user_id) : item('ادمین کردن', 'admin', m.user_id))}
      {group && m.role === 'member' && (m.muted ? item('باز کردن ارسال', 'unmute', m.user_id) : item('بستن ارسال', 'mute', m.user_id))}
      {owner && m.role === 'admin' && perms.map(([k, label]) => <button key={k} onClick={() => act('setPerm', { user: m.user_id, perm: k, on: m.denied.includes(k) })}>{m.denied.includes(k) ? '○' : '●'} {tr(label)}</button>)}
      {item('حذف عضو', 'kick', m.user_id)}{item('بن کردن', 'ban', m.user_id)}
    </div>}
  </div>)}</>;
  return (
    <>
      {room.about && <p className="note">{room.about}</p>}
      {error && <p role="alert">{tr(error)}</p>}
      {owner && <button className="row" onClick={edit}>{tr('ویرایش نام، عکس و توضیحات')}</button>}
      {group ? <>
        {owner && <button className="row" onClick={() => ask(tr('لینک گروه'), room.link ?? '').then(v => v !== null && act('setType', { pub: !!v.trim(), link: v.trim().toLowerCase() }))}>{tr('لینک گروه')}{room.link && ' @' + room.link}</button>}
        {admin && <button className="row" onClick={() => act('lock', { locked: !room.locked })}><span>{tr('ارسال پیام اعضا')}</span><u className={room.locked ? 'sw' : 'sw on'} /></button>}
        {admin && <button className="row" onClick={() => ask(tr('نام کاربری عضو تازه'), '').then(n => n && act('invite', { name: n }))}>{tr('افزودن عضو')}</button>}
        {list}
      </> : <Channel key={room.id} id={room.id} owner={owner} count={room.count} admins={room.members.filter(m => m.role !== 'member').map(m => m.profiles.username)} pub={room.public} link={room.link}>{list}</Channel>}
      {!group && admin && !owner && list}
      {admin && <button className="row" onClick={() => banned ? setBanned(null) : load()}>{tr('لیست بن‌شده‌ها')}</button>}
      {banned?.length === 0 && <p className="note">{tr('کسی بن نشده است')}</p>}
      {banned?.map(b => <div key={b.id}><div className="member"><span className="row">{b.username}</span><button aria-label="more" onClick={() => setMenu(menu === b.id ? '' : b.id)}><MoreVertical size={20} /></button></div>
        {menu === b.id && <div className="modmenu">{item('رفع بن', 'unban', b.id)}</div>}</div>)}
      {admin && <button className="row" onClick={() => logs ? setLogs(null) : call<NonNullable<typeof logs>>('audit', { chat: room.id }).then(setLogs, e => setError(e.message))}>{tr('گزارش مدیریت')}</button>}
      {logs?.map(l => <p className="note" key={l.id} dir="ltr">{l.actor}: {l.action} {l.target} · {new Date(l.at).toLocaleString('en-US', { timeZone: 'Asia/Tehran' })}</p>)}
      {owner && room.link !== 'darkknight_studio' ? <button className="row danger" onClick={() => ask(tr('این گفتگو برای همه‌ی اعضا حذف شود؟')).then(r => r !== null && act('destroy', {}))}>{tr('حذف برای همه‌ی اعضا')}</button>
        : room.link !== 'darkknight_studio' && <button className="row" onClick={() => ask(tr('خارج می‌شوید؟')).then(r => r !== null && act('leave', {}))}>{tr('خروج')}</button>}
    </>
  );
}

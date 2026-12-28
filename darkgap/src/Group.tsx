import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Bell, BellOff, Copy, Link2, MoreVertical, Search, Share2, UserPlus, Users, UserRound, Pencil, UserMinus, Trash2 } from 'lucide-react';
import { call } from './api';
import { tr } from './i18n';
import { ask } from './dialog';
import { Channel } from './Make';
import { Badge } from './Badge';

type M = { denied: string[]; user_id: string; role: string; muted: boolean; custom_title?: string | null; online?: boolean; seen?: string | null; profiles: { username: string; display?: string | null; avatar?: string | null; verified?: boolean; name_color?: string } };
type Room = { id: string; kind: string; title: string | null; avatar: string | null; about: string | null; locked: boolean; public: boolean; link: string | null; count: number; members: M[] };
export default function Group({ room, me, edit, profile, close }: { room: Room; me: string; edit: () => void; profile: (u: string) => void; close: () => void }) {
  const [menu, setMenu] = useState('');
  const [banned, setBanned] = useState<{ id: string; username: string }[] | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState<'members' | 'link'>('members');
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<M | null>(null);
  const [access, setAccess] = useState<M | null>(null);
  const [profileCard, setProfileCard] = useState<M | null>(null);
  const [draftDenied, setDraftDenied] = useState<string[]>([]);
  const [nick, setNick] = useState('');
  const [saving, setSaving] = useState(false);
  const [notifications, setNotifications] = useState(() => !localStorage.getItem('muted')?.split(',').filter(Boolean).includes(room.id));
  const role = room.members.find(m => m.user_id === me)?.role;
  const owner = role === 'owner', admin = owner || role === 'admin', group = room.kind === 'group';
  const canKick = owner || (admin && !room.members.find(m => m.user_id === me)?.denied.includes('kick'));
  const [logs, setLogs] = useState<{ id: string; action: string; at: string; actor: string; target: string | null }[] | null>(null);
  const perms = [['send_message','ارسال پیام'],['send_media','ارسال رسانه'],['send_stickers','ارسال استیکر و گیف'],['send_link','ارسال لینک'],['delete','حذف پیام‌ها'],['invite','افزودن اعضا'],['kick','حذف اعضا'],['add_admin','افزودن مدیر جدید'],['pin','سنجاق پیام'],['info','تغییر اطلاعات گروه'],['story','افزودن استوری'],['call','شروع تماس'],['call_manage','مدیریت تماس']];
  const act = (event: string, args: object) => call(event, { chat: room.id, ...args }).then(() => { setError(''); setMenu(''); if (banned) load(); }, e => setError(e.message));
  const load = () => call<{ id: string; username: string }[]>('banned', { chat: room.id }).then(setBanned, e => setError(e.message));
  useEffect(() => { setBanned(null); setMenu(''); setTab('members'); setSearch(''); setNotifications(!localStorage.getItem('muted')?.split(',').filter(Boolean).includes(room.id)); }, [room.id]);
  const toggleNotifications = () => { const muted = localStorage.getItem('muted')?.split(',').filter(Boolean) || []; const next = muted.includes(room.id) ? muted.filter(id => id !== room.id) : [...muted, room.id]; localStorage.setItem('muted', next.join(',')); setNotifications(!next.includes(room.id)); };
  const item = (label: string, action: string, user: string) => <button onClick={async () => { setSelected(null); await act('moderate', { user, action }); }}>{tr(label)}</button>;
  const saveAccess = async () => { if (!access) return; setSaving(true); try { for (const [key] of perms) { const wasDenied = access.denied.includes(key), nowDenied = draftDenied.includes(key); if (wasDenied !== nowDenied) await call('setPerm', { chat: room.id, user: access.user_id, perm: key, on: !nowDenied }); } await call('adminTitle', { chat: room.id, user: access.user_id, title: nick }); setAccess(null); setSelected(null); setError(''); } catch (e: any) { setError(e.message || 'خطا'); } finally { setSaving(false); } };
  const filtered = useMemo(() => room.members.filter(m => (m.profiles.display || m.profiles.username).toLowerCase().includes(search.toLowerCase())), [room.members, search]);
  const admins = room.members.filter(m => m.role !== 'member');
  const memberRow = (m: M) => <div key={m.user_id} className="group-profile-member-wrap">
    <button className="group-profile-member" onClick={() => setSelected(m)}>
      <span className="group-profile-member-main">
        {m.profiles.avatar ? <img src={m.profiles.avatar} alt="" /> : <i style={{ background:m.profiles.name_color || '#777' }}>{(m.profiles.display || m.profiles.username)[0]?.toUpperCase()}</i>}
        <span><b>{m.profiles.display || m.profiles.username}<Badge user={m.profiles.username} verified={m.profiles.verified} />{m.custom_title && <em className="group-member-nick">{m.custom_title}</em>}</b><small>{m.online ? tr('آنلاین') : m.role === 'bot' ? tr('ربات') : tr('آخرین بازدید')}</small></span>
      </span>
      <span className="group-profile-role">{m.role === 'owner' ? tr('مالک') : m.role === 'admin' ? tr('ادمین') : m.role === 'bot' ? tr('ربات') : ''}</span>
    </button>
  </div>;
  if (access) return <div className="page over group-profile-page">
    <div className="group-profile-top"><button className="round" onClick={() => setAccess(null)}><ArrowRight /></button><span>{tr('دسترسی ادمین')}</span><span /></div>
    <div className="admin-access-user">{access.profiles.avatar ? <img src={access.profiles.avatar} alt="" /> : <i style={{background:access.profiles.name_color || '#777'}}>{access.profiles.username[0]?.toUpperCase()}</i>}<div><b>{access.profiles.display || access.profiles.username}</b><small>{access.role === 'bot' ? tr('ربات') : tr('ادمین')}</small></div></div>
    <section className="admin-access-nick"><label>{tr('عنوان اختصاصی')}</label><input maxLength={30} value={nick} onChange={e => setNick(e.target.value)} placeholder={tr('عنوان دلخواه را وارد کنید...')} /><div><span>{tr('این عنوان کنار نام نمایش داده می‌شود.')}</span><b>{nick.length}/30</b></div></section>
    <section className="admin-access-perms">{perms.map(([key,label]) => <button key={key} onClick={() => setDraftDenied(old => old.includes(key) ? old.filter(x => x !== key) : [...old,key])}><b>{tr(label)}</b><span className={'group-toggle'+(!draftDenied.includes(key)?' on':'')}>{!draftDenied.includes(key) ? '✓' : ''}</span></button>)}</section>
    <div className="admin-access-save"><button className="primary" disabled={saving} onClick={saveAccess}>{saving ? tr('در حال ذخیره...') : tr('ذخیره تغییرات')}</button></div>
  </div>;
  if (selected) return <div className="group-member-actions-backdrop" onClick={() => setSelected(null)}><div className="group-member-actions" onClick={e => e.stopPropagation()}>
    <button onClick={() => { setProfileCard(selected); setSelected(null); }}><UserRound size={20}/>{tr('مشاهده پروفایل')}</button>
    {selected.role === 'admin' && owner && <button onClick={() => { setNick(selected.custom_title || ''); setDraftDenied([...selected.denied]); setAccess(selected); setSelected(null); }}><Pencil size={20}/>{tr('ویرایش دسترسی')}</button>}
    {selected.role === 'member' && owner && <button onClick={() => item('ادمین کردن','admin',selected.user_id)}><UserPlus size={20}/>{tr('افزودن به مدیران')}</button>}
    {selected.role === 'admin' && owner && <button onClick={() => item('حذف از مدیران','unadmin',selected.user_id)}><UserMinus size={20}/>{tr('حذف از مدیران گروه')}</button>}
    {selected.role !== 'owner' && canKick && (owner || selected.role === 'member') && <button className="danger" onClick={() => item('حذف از گروه','kick',selected.user_id)}><Trash2 size={20}/>{tr('حذف از گروه')}</button>}
  </div></div>;
  if (profileCard) return <div className="group-member-actions-backdrop" onClick={() => setProfileCard(null)}><div className="group-member-profile-card" onClick={e => e.stopPropagation()}>
    <button className="group-member-profile-close" onClick={() => setProfileCard(null)}>×</button>
    {profileCard.profiles.avatar ? <img className="group-member-profile-avatar" src={profileCard.profiles.avatar} alt="" /> : <i className="group-member-profile-avatar" style={{background:profileCard.profiles.name_color || '#777'}}>{(profileCard.profiles.display || profileCard.profiles.username)[0]?.toUpperCase()}</i>}
    <h3>{profileCard.profiles.display || profileCard.profiles.username}<Badge user={profileCard.profiles.username} verified={profileCard.profiles.verified}/></h3>
    <p dir="ltr">@{profileCard.profiles.username}</p>
    <small>{profileCard.role === 'owner' ? tr('مالک گروه') : profileCard.role === 'admin' ? tr('مدیر گروه') : tr('عضو گروه')}</small>
  </div></div>;
  const link = room.link ? '@' + room.link : tr('لینک خصوصی');
  return <div className="page over group-profile-page">
    <div className="group-profile-top"><button className="round" aria-label={tr('بازگشت')} onClick={close}><ArrowRight /></button><span>{tr('اطلاعات گروه')}</span><button className="round" aria-label={tr('منو')} onClick={() => setMenu(menu === 'room' ? '' : 'room')}><MoreVertical /></button></div>
    {menu === 'room' && <div className="card pop group-profile-pop">
      {owner && <button className="row" onClick={edit}>{tr('ویرایش نام، عکس و توضیحات')}</button>}
      {admin && <button className="row" onClick={() => act('lock', { locked: !room.locked })}>{tr('ارسال پیام اعضا')} · {room.locked ? tr('بسته') : tr('باز')}</button>}
      {admin && <button className="row" onClick={() => banned ? setBanned(null) : load()}>{tr('لیست بن‌شده‌ها')}</button>}
      {admin && <button className="row" onClick={() => logs ? setLogs(null) : call<NonNullable<typeof logs>>('audit', { chat: room.id }).then(setLogs, e => setError(e.message))}>{tr('گزارش مدیریت')}</button>}
      {owner && <button className="row danger" onClick={() => ask(tr('این گفتگو برای همه‌ی اعضا حذف شود؟')).then(r => r !== null && act('destroy', {}))}>{tr('حذف برای همه‌ی اعضا')}</button>}
      {!owner && <button className="row" onClick={() => ask(tr('خارج می‌شوید؟')).then(r => r !== null && act('leave', {}))}>{tr('خروج')}</button>}
    </div>}
    <section className="group-profile-hero">
      <div className="group-profile-identity">
        {room.avatar ? <img className="group-profile-avatar" src={room.avatar} alt="" /> : <i className="group-profile-avatar">{(room.title || 'گ')[0]}</i>}
        <div><h2>{room.title || tr('گروه')}</h2><small>{room.count} {tr('عضو')}</small></div>
      </div>
      {room.about && <p>{room.about}</p>}
    </section>
    {error && <p role="alert" className="note">{tr(error)}</p>}
    <section className="group-profile-details">
      <div className="group-profile-username"><small>{group ? tr('نام کاربری گروه') : tr('نام کاربری کانال')}</small><b dir="ltr">{link}</b><button aria-label={tr('اشتراک')} onClick={() => { if (room.link) void navigator.clipboard?.writeText(link); }}><Share2 size={20}/></button></div>
      <button className="group-profile-setting" onClick={toggleNotifications}><Bell size={22}/><b>{tr('اعلان‌ها')}</b><span className={'group-toggle' + (notifications ? ' on' : '')}>{notifications ? <Bell size={15}/> : <BellOff size={15}/>}</span></button>
      <button className="group-profile-setting" onClick={() => { setTab('members'); setSearch(''); }}><Users size={22}/><b>{tr('مدیران')}</b><small>{admins.length}</small></button>
    </section>
    <div className="group-profile-tabs"><button className={tab === 'members' ? 'on' : ''} onClick={() => setTab('members')}>{tr('اعضا')}</button><button className={tab === 'link' ? 'on' : ''} onClick={() => setTab('link')}>{tr('لینک')}</button></div>
    {tab === 'members' ? <section className="group-profile-list">
      <label className="group-profile-search"><Search size={20}/><input value={search} onChange={e => setSearch(e.target.value)} placeholder={tr('جستجوی اعضا')}/></label>
      {admin && <button className="group-profile-add" onClick={() => ask(tr('نام کاربری عضو تازه'), '').then(n => n && act('invite', { name:n }))}><UserPlus size={21}/>{tr('افزودن عضو')}</button>}
      {filtered.map(memberRow)}
      {filtered.length === 0 && <p className="note">{tr('عضوی پیدا نشد')}</p>}
      {banned?.map(b => <div className="group-profile-banned" key={b.id}>{b.username}<button onClick={() => act('moderate', { user:b.id, action:'unban' })}>{tr('رفع بن')}</button></div>)}
      {logs?.map(l => <p className="note" key={l.id} dir="ltr">{l.actor}: {l.action} {l.target} · {new Date(l.at).toLocaleString('en-US', { timeZone:'Asia/Tehran' })}</p>)}
    </section> : <section className="group-profile-link"><Link2 size={28}/><b>{link}</b><p>{tr('لینک دعوت گروه')}</p><button className="primary" disabled={!room.link} onClick={() => room.link && navigator.clipboard?.writeText(link)}><Copy size={17}/>{tr('کپی لینک')}</button></section>}
  </div>;
}

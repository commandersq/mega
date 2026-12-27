import { Badge } from './Badge';
import { useEffect, useState } from 'react';
import { call } from './api';
import { tr } from './i18n';
import { UserProfile } from './Pages';

type Result = { type: 'user' | 'chat'; id?: string; username?: string; title: string; about: string | null; avatar: string | null; count?: number; member?: boolean; verified?: boolean; banned?: boolean; bot?: boolean; dm?: string | null; messages?: Msg[]; custom_status?: string | null; presence_mode?: 'online' | 'offline' | 'dnd'; banner?: string | null; online?: boolean; seen?: string | null; hide?: boolean } | null;
type Msg = { id: string; body: string; file_id: string | null; file_name: string | null };
export default function Found(p: { name: string; close: () => void; message: (u: string) => void; enter: (id: string, member: boolean) => void;
  find: (u: string) => { dm?: string; status: string; groups: { id: string; name: string }[] } }) {
  const [r, setR] = useState<Result | undefined>(undefined);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    setR(undefined); setMsgs([]); setError('');
    call<Result>('resolve', { id: p.name }).then(x => {
      if (!live) return;
      setR(x);
      if (x?.type === 'user') setMsgs(x.messages || []);
    }, e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [p.name]);
  const pic = (x: NonNullable<Result>) => x.avatar ? <img className="av" src={x.avatar} alt="" /> : <i className="av letter">{x.title[0].toUpperCase()}</i>;
  if (r?.type === 'user') {
    const u = p.find(r.username!);
    const status = r.banned ? tr('آخرین بازدید خیلی وقت پیش') : r.hide ? tr('بازدید به تازگی') : r.presence_mode === 'dnd' ? tr('مزاحم نشوید') : r.presence_mode === 'offline' ? tr('آفلاین') : r.online ? tr('آنلاین') : r.seen ? tr('بازدید به تازگی') : tr('آفلاین');
    return <div className="maker"><UserProfile id={u.dm ?? r.dm ?? r.id ?? r.username!} targetUserId={r.id} botUserId={r.bot ? r.id : undefined} name={r.title} status={status} online={!!r.online} presenceMode={r.presence_mode} customStatus={r.custom_status} banner={r.banner} bot={r.bot} pic={pic(r)} username={r.username} bio={r.about} verified={r.verified} banned={r.banned} msgs={msgs} groups={u.groups}
      open={id => { p.close(); p.enter(id, true); }} message={() => { p.close(); p.message(r.username!); }} close={p.close} /></div>;
  }
  return (
    <div className="modal" onClick={p.close}><form onClick={e => e.stopPropagation()} onSubmit={e => e.preventDefault()}>
      {error ? <p role="alert">{tr(error)}</p> : r === undefined ? <p>{tr('در حال بارگذاری…')}</p> : r === null ? <b>{tr('وجود ندارد یا منقضی شده است')}</b> : <div className="found">
        {pic(r)}<b>{r.title}<Badge user={p.name} verified={r.verified} /></b><small dir="ltr">@{p.name.toLowerCase()}</small>
        <small>{r.count} {tr('عضو')}</small>
        {r.about && <p dir="auto">{r.about}</p>}
        <button type="button" className="primary" onClick={() => { p.close(); p.enter(r.id!, !!r.member); }}>{r.member ? tr('باز کردن') : tr('عضویت')}</button>
      </div>}
      <button type="button" onClick={p.close}>{tr('بستن')}</button>
    </form></div>
  );
}

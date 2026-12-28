import { Badge } from './Badge';
import { useEffect, useState } from 'react';
import { call } from './api';
import { readSnapshot, writeSnapshot } from './storage';
import { tr } from './i18n';
import { UserProfile, presenceLabel } from './Pages';

type Result = { type: 'user' | 'chat'; id?: string; username?: string; title: string; about: string | null; avatar: string | null; count?: number; member?: boolean; verified?: boolean; banned?: boolean; bot?: boolean; dm?: string | null;  presence_mode?: 'online' | 'offline' | 'dnd'; banner?: string | null; online?: boolean; seen?: string | null; hide?: boolean; i_blocked?: boolean; blocked_me?: boolean } | null;
export default function Found(p: { viewerId: string; name: string; close: () => void; message: (u: string) => void; enter: (id: string, member: boolean) => void;
  find: (u: string) => { dm?: string; status: string; groups: { id: string; name: string }[] } }) {
  const [r, setR] = useState<Result | undefined>(undefined);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    setR(undefined); setError('');
    void (async () => {
      const key = p.name.trim().toLowerCase();
      const cached = await readSnapshot<Result>(p.viewerId, 'resolve', key);
      if (live && cached !== null) setR(cached);
      try {
        const fresh = await call<Result>('resolve', { id: p.name });
        if (!live) return;
        setR(fresh);
        void writeSnapshot(p.viewerId, 'resolve', fresh, key);
      } catch (e) { if (live && cached === null) setError((e as Error).message); }
    })();
    return () => { live = false; };
  }, [p.name, p.viewerId]);
  const pic = (x: NonNullable<Result>) => x.avatar ? <img className="av" src={x.avatar} alt="" /> : <i className="av letter">{x.title[0].toUpperCase()}</i>;
  if (r?.type === 'user') {
    const u = p.find(r.username!);
    const status = presenceLabel({ banned:r.banned || r.i_blocked || r.blocked_me, hide:r.hide, online:r.online, seen:r.seen, presence_mode:r.presence_mode });
    return <div className="maker"><UserProfile id={u.dm ?? r.dm ?? r.id ?? r.username!} targetUserId={r.id} botUserId={r.bot ? r.id : undefined} name={r.title} status={status} online={!!r.online} hide={r.hide || r.i_blocked || r.blocked_me} presenceMode={r.presence_mode} banner={r.banner} bot={r.bot} pic={pic(r)} username={r.username} bio={r.about} verified={r.verified} banned={r.banned} msgs={[]} groups={u.groups}
      open={id => { p.close(); p.enter(id, true); }} message={() => { p.close(); p.message(r.username!); }} close={p.close}
      blocked={r.i_blocked} viewerId={p.viewerId} mediaUserId={r.id} /></div>;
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

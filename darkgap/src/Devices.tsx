import { useEffect, useState } from 'react';
import { call } from './api';
import { tr, lang } from './i18n';

type S = { id: string; ua: string | null; ip: string | null; created: string; active: string; current: boolean };
const device = (u = '') => {
  const os = /Android/.test(u) ? 'Android' : /iPhone|iPad/.test(u) ? 'iOS' : /Windows/.test(u) ? 'Windows' : /Mac OS/.test(u) ? 'macOS' : /Linux/.test(u) ? 'Linux' : '?';
  const b = u.match(/(Edg|OPR|SamsungBrowser|Firefox|Chrome|Version)\/(\d+)/);
  const type = /iPad|Tablet/.test(u) || (/Android/.test(u) && !/Mobile/.test(u)) ? 'Tablet' : /Mobi/.test(u) ? 'Mobile' : 'Desktop';
  return `${b ? ({ Edg: 'Edge', OPR: 'Opera', Version: 'Safari' }[b[1]] ?? b[1]) + ' ' + b[2] : '?'} · ${os} · ${type}`;
};
export default function Devices() {
  const [list, setList] = useState<S[]>([]);
  const [error, setError] = useState('');
  const fail = (e: Error) => setError(e.message);
  const load = () => call<S[]>('sessions').then(setList, fail);
  useEffect(() => { load(); }, []);
  const date = (d: string) => new Date(d).toLocaleString(lang === 'fa' ? 'fa-IR' : 'en-US', { timeZone: 'Asia/Tehran', dateStyle: 'medium', timeStyle: 'short' });
  return (
    <>
      {error && <p role="alert">{tr(error)}</p>}
      {list.map(s => <div className="row" key={s.id}><span><b>{device(s.ua ?? '')}{s.current && ' — ' + tr('این دستگاه')}</b>
        <small>IP: {s.ip ?? '?'}</small><small>{tr('اولین ورود')}: {date(s.created)}</small><small>{tr('آخرین فعالیت')}: {date(s.active)}</small></span>
        {!s.current && <button className="danger" onClick={() => call('endSession', { id: s.id }).then(load, fail)}>{tr('خروج')}</button>}</div>)}
      {list.length > 1 && <button className="row danger" onClick={() => call('endOthers').then(load, fail)}>{tr('خروج از همه‌ی دستگاه‌های دیگر')}</button>}
    </>
  );
}

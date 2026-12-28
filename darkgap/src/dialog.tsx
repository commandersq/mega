import { tr, lang } from './i18n';
import { useState } from 'react';
type Ask = { title: string; value?: string; type?: string; check?: string; off?: boolean; res: (v: string | null) => void };
let show: (a: Ask) => void;
export const ask = (title: string, value?: string, type = 'text') => new Promise<string | null>(res => show({ title, value, type, res }));
export const askDelete = (title: string, check?: string, off?: boolean) => new Promise<string | null>(res => show({ title, check, off, res }));
export const copy = (text: string) => navigator.clipboard ? navigator.clipboard.writeText(text) : ask(tr('متن را کپی کنید'), text);

export function Dialog() {
  const [a, setA] = useState<Ask | null>(null);
  const [v, setV] = useState('');
  const [all, setAll] = useState(true);
  show = n => { setAll(!n.off); setV(n.value ?? ''); setA(n); };
  if (!a) return null;
  const done = (r: string | null) => { setA(null); a.res(r); };
  return (
    <div className="modal"><form onSubmit={e => { e.preventDefault(); done(a.check ? (all ? 'all' : 'me') : v); }}>
      <b>{a.title}</b>
      {a.value !== undefined && <input autoFocus type={a.type} value={v} onChange={e => setV(e.target.value)} dir="auto" />}
      {a.check && <label><input type="checkbox" checked={all} onChange={e => setAll(e.target.checked)} /> {a.check}</label>}
      <div><button type="button" onClick={() => done(null)}>{tr('انصراف')}</button><button className="primary">{tr('تأیید')}</button></div>
    </form></div>
  );
}

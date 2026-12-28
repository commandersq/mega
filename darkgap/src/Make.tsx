import { tr, lang } from './i18n';
import { ReactNode, useState } from 'react';
import { ArrowRight, Check, Camera, Users, Shield, SlidersHorizontal } from 'lucide-react';
import { call } from './api';
import { shrink } from './Pages';
import { copy } from './dialog';

const Bar = ({ title, close, save }: { title: string; close: () => void; save: () => void }) =>
  <div className="bar"><button aria-label={tr('بازگشت')} onClick={close}><ArrowRight /></button><b>{title}</b><button aria-label={tr('ذخیره')} onClick={save}><Check /></button></div>;

type Info = { title?: string | null; about?: string | null; avatar?: string | null };
export function Editor(p: { kind: 'group' | 'channel'; chat?: string; init?: Info; close: () => void; done: (id: string) => void }) {
  const [name, setName] = useState(p.init?.title ?? '');
  const [about, setAbout] = useState(p.init?.about ?? '');
  const [avatar, setAvatar] = useState(p.init?.avatar ?? '');
  const [names, setNames] = useState('');
  const [error, setError] = useState('');
  const what = p.kind === 'group' ? tr('گروه') : tr('کانال');
  async function save() {
    if (!name.trim()) return setError(tr('نام را بنویسید'));
    try {
      const id = p.chat ?? await call<string>(p.kind === 'channel' ? 'channel' : 'start', { name, title: name, names: names.toLowerCase().split(/[\s,،]+/).filter(Boolean) });
      await call('setChat', { chat: id, name, about, avatar });
      p.done(id);
    } catch (e) { setError((e as Error).message); }
  }
  return (
    <div className="maker">
      <Bar title={p.chat ? `${tr('ویرایش')} ${what}` : lang === 'en' ? `New ${what}` : `${what} تازه`} close={p.close} save={save} />
      <div className="fields">
        <div className="withphoto">
          <label className="pick">{avatar ? <img src={avatar} alt="" /> : <Camera />}<input type="file" accept="image/*" hidden onChange={e => { const f = e.target.files?.[0]; if (f) shrink(f).then(setAvatar, () => setError(tr('عکس خوانده نشد'))); }} /></label>
          <input className="line-input" value={name} onChange={e => setName(e.target.value)} placeholder={tr('نام')} maxLength={60} />
        </div>
        <input className="line-input" value={about} onChange={e => setAbout(e.target.value)} placeholder={tr('توضیحات')} maxLength={200} />
        <small>{tr('توضیحات اختیاری است.')}</small>
        {!p.chat && p.kind === 'group' && <input className="line-input" value={names} onChange={e => setNames(e.target.value)} placeholder={tr('نام کاربری اعضا (با فاصله)')} dir="auto" />}
        {error && <p role="alert">{tr(error)}</p>}
      </div>
    </div>
  );
}

export function Channel(p: { id: string; owner: boolean; count: number; admins: string[]; pub: boolean; link: string | null; children?: ReactNode }) {
  const [open, setOpen] = useState('');
  const [pub, setPub] = useState(p.pub);
  const [link, setLink] = useState(p.link ?? '');
  const [error, setError] = useState('');
  const save = () => call('setType', { chat: p.id, pub, link }).then(() => setOpen(''), e => setError(e.message));
  const radio = (v: boolean, title: string, sub: string) =>
    <label className="row"><input type="radio" checked={pub === v} onChange={() => setPub(v)} /><span><b>{title}</b><small className="wrap">{sub}</small></span></label>;
  return (
    <>
      <button className="row" onClick={() => setOpen(open === 's' ? '' : 's')}><Users /><span>{tr('مشترکان')}</span><b>{p.count}</b></button>
      {p.owner && open === 's' && p.children}
      <button className="row" onClick={() => setOpen(open === 'a' ? '' : 'a')}><Shield /><span>{tr('مدیران')}</span><b>{p.admins.length}</b></button>
      {open === 'a' && p.admins.map(a => <p className="note" key={a}>{a}</p>)}
      <button className="row" onClick={() => copy(p.pub && p.link ? p.link : p.id)}><Check /><span>{tr('کپی')} {p.pub && p.link ? tr('لینک') : tr('کد دعوت')}</span></button>
      {p.owner && <button className="row" onClick={() => setOpen('set')}><SlidersHorizontal /><span>{tr('تنظیمات کانال')}</span></button>}
      {open === 'set' && <div className="maker">
        <Bar title={tr('تنظیمات کانال')} close={() => setOpen('')} save={save} />
        <div className="fields">
          {radio(true, tr('کانال عمومی'), tr('همه می‌توانند آن را پیدا کنند و عضو شوند.'))}
          {radio(false, tr('کانال خصوصی'), tr('عضویت فقط با کد دعوت است.'))}
          {pub && <><input className="line-input" dir="ltr" value={link} onChange={e => setLink(e.target.value.toLowerCase())} placeholder="link" /><small>{tr('حروف a تا z، عدد و _، دست‌کم ۵ نویسه.')}</small></>}
          {error && <p role="alert">{tr(error)}</p>}
        </div>
      </div>}
    </>
  );
}

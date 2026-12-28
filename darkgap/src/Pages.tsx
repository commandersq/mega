import { mb } from './Audio';
import Devices from './Devices';
import Photos from './Photos';
import { Badge, bots } from './Badge';
import { tr, lang } from './i18n';
import { FormEvent, useEffect, useState, useRef, ReactNode } from 'react';
import { call } from './api';
import { readSnapshot, writeSnapshot } from './storage';
import Attachment from './File';
import { ask, copy } from './dialog';
import { Pencil, Settings, User, MessageCircle, Lock, Bell, BellOff, Database, Folder, Laptop, Camera, ArrowRight, MoreVertical, Search, Share2, Users, Megaphone, UserPlus, Link, Bookmark, Globe } from 'lucide-react';

export type Me = { username: string; display: string | null; bio: string | null; avatar: string | null; hide: boolean; verified: boolean; banner: string | null; birthday: string | null; presence_mode: 'online' | 'offline' | 'dnd' };
type Props = { userId: string; page: string; go: (p: string) => void; contacts: { id: string; username: string; name: string; pic: ReactNode; blocked: boolean; open: () => void }[];
  light: boolean; toggle: () => void; size: number; setSize: (n: number) => void; password: () => void; logout: () => void; make: (k: string) => void; start: (u: string) => void; join: (id: string) => void };

const decodeVapidKey = (value: string) => {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(normalized + '='.repeat((4 - normalized.length % 4) % 4));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
};


let ownerStatusCache: boolean | undefined;
let ownerStatusRequest: Promise<boolean> | null = null;
const getOwnerStatus = () => {
  if (ownerStatusCache !== undefined) return Promise.resolve(ownerStatusCache);
  if (!ownerStatusRequest) ownerStatusRequest = call<boolean>('isOwner').then(value => {
    ownerStatusCache = value;
    return value;
  }, () => false);
  return ownerStatusRequest;
};

export const pref = (k: string) => localStorage.getItem(k) || '';
const list = (k: string) => pref(k).split(',').filter(Boolean);
const flip = (k: string, v: string) => localStorage.setItem(k, (list(k).includes(v) ? list(k).filter(x => x !== v) : [...list(k), v]).join());

export const shrink = async (file: File) => {
  const img = await createImageBitmap(file), c = document.createElement('canvas');
  c.width = c.height = 480;
  const s = Math.min(img.width, img.height);
  c.getContext('2d')!.drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 480, 480);
  return c.toDataURL('image/jpeg', 0.8);
};
const Row = ({ icon, color, title, sub, on }: { icon: ReactNode; color: string; title: string; sub: string; on: () => void }) =>
  <button className="row" onClick={on}><i className="tile" style={{ background: color }}>{icon}</i><span><b>{title}</b><small>{sub}</small></span></button>;

type PresenceInfo = { online?: boolean; hide?: boolean; seen?: string | null; banned?: boolean; presence_mode?: 'online' | 'offline' | 'dnd' };
export const presenceLabel = (p: PresenceInfo) => {
  if (p.banned) return tr('آخرین بازدید خیلی وقت پیش');
  if (p.hide) return tr('بازدید به تازگی');
  if (!p.seen) return tr('آفلاین');
  const days = Math.floor(Math.max(0, Date.now() - new Date(p.seen).getTime()) / 86400000);
  if (days < 7) return tr('بازدید به تازگی');
  if (days < 14) return tr('آخرین بازدید ۱ هفته پیش');
  if (days < 30) return tr('چند هفته پیش');
  if (days < 60) return tr('ماه‌ها پیش');
  return tr('خیلی وقت پیش');
};
export const presenceTone = (p: PresenceInfo) => {
  if (p.hide || p.banned) return 'none';
  if (p.presence_mode === 'dnd') return 'dnd';
  if (p.presence_mode === 'offline') return 'offline';
  return p.online ? 'online' : 'offline';
};
export const shrinkBanner = async (file: File) => {
  if (!file.type.startsWith('image/')) throw new Error('فقط تصویر قابل انتخاب است');
  const img = await createImageBitmap(file), canvas = document.createElement('canvas');
  canvas.width = 1280; canvas.height = 360;
  const scale = Math.max(canvas.width / img.width, canvas.height / img.height);
  const width = img.width * scale, height = img.height * scale;
  canvas.getContext('2d')!.drawImage(img, (canvas.width - width) / 2, (canvas.height - height) / 2, width, height);
  return canvas.toDataURL('image/jpeg', 0.76);
};
export const profileImage = async (file: File) => {
  if (file.type === 'image/gif') {
    if (file.size > 100 * 1024) throw new Error('حجم GIF پروفایل باید کمتر از ۱۰۰ کیلوبایت باشد');
    return await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => typeof reader.result === 'string' ? resolve(reader.result) : reject(new Error('عکس خوانده نشد'));
      reader.onerror = () => reject(new Error('عکس خوانده نشد'));
      reader.readAsDataURL(file);
    });
  }
  return shrink(file);
};

export function UserProfile(p: { id: string; targetUserId?: string; botUserId?: string; name: string; status: string; pic: ReactNode; username?: string; bio?: string | null;
  msgs: { id: string; body: string; file_id: string | null; file_name: string | null }[]; close: () => void; children?: ReactNode;
  groups?: { id: string; name: string }[]; open?: (id: string) => void; message?: () => void;
  verified?: boolean; banned?: boolean; canManagePhotos?: boolean; bot?: boolean; online?: boolean; hide?: boolean;
  presenceMode?: 'online' | 'offline' | 'dnd'; banner?: string | null; blocked?: boolean;
  mediaUserId?: string; viewerId?: string }) {
  const [tab, setTab] = useState('media');
  const [muted, setMuted] = useState(list('muted').includes(p.id));
  const [menu, setMenu] = useState(false);
  const [isBlocked, setBlocked] = useState(!!p.blocked);
  const [profileMsgs, setProfileMsgs] = useState(p.msgs);
  const [mediaLoading, setMediaLoading] = useState(false);
  useEffect(() => {
    if (p.blocked !== undefined) { setBlocked(p.blocked); return; }
    if (p.username) call<boolean>('blocked', { user: p.username }).then(setBlocked, () => {});
  }, [p.username, p.blocked]);
  useEffect(() => {
    if (!p.mediaUserId) return;
    let live = true;
    setProfileMsgs(p.msgs);
    setMediaLoading(false);
    void (async () => {
      const cached = p.viewerId ? await readSnapshot<typeof p.msgs>(p.viewerId, 'user-media', p.mediaUserId!) : null;
      if (live && cached) setProfileMsgs(cached);
      setMediaLoading(false);
      try {
        const data = await call<typeof p.msgs>('userMedia', { userId: p.mediaUserId });
        if (live) {
          setProfileMsgs(data);
          if (p.viewerId) void writeSnapshot(p.viewerId, 'user-media', data, p.mediaUserId!);
        }
      } catch { /* Keep the last locally cached media when offline. */ }
    })();
    return () => { live = false; };
  }, [p.mediaUserId, p.viewerId]);
  const official = !!p.bot || (!!p.username && bots.has(p.username));
  const [boss, setBoss] = useState(false);
  useEffect(() => { let live = true; getOwnerStatus().then(value => { if (live) setBoss(value); }); return () => { live = false; }; }, []);
  const [verified, setVerified] = useState(!!p.verified);
  const [banned, setBanned] = useState(!!p.banned);
  useEffect(() => { setVerified(!!p.verified); setBanned(!!p.banned); }, [p.verified, p.banned]);
  const adminAction = (action: 'verify' | 'unverify' | 'ban' | 'unban') => call<{verified:boolean;banned:boolean}>('adminUser', { user: p.username, action }).then(result => {
    setVerified(result.verified); setBanned(result.banned); setMenu(false); setBotError('');
  }, e => setBotError(e.message));
  const [botError, setBotError] = useState('');
  const botEdit = (data: object) => call('botEdit', { target: p.username, targetId: p.botUserId || p.targetUserId, ...data }).then(() => { setMenu(false); setBotError(''); }, e => setBotError(e.message));
  const botAsk = (field: string, label: string) => ask(tr(label), '').then(v => v !== null && v.trim() && botEdit({ [field]: v }));
  const userAsk = (field: string, label: string) => ask(tr(label), field === 'username' ? (p.username || '') : '').then(v => {
    if (v === null || !p.targetUserId) return;
    return call('adminProfileEdit', { targetId:p.targetUserId, [field]:v }).then(() => { setMenu(false); setBotError(''); }, e => setBotError(e.message));
  });
  const toggleBlock = () => call('block', { user: p.username, on: !isBlocked }).then(() => { setBlocked(!isBlocked); setMenu(false); }, () => {});
  const [view, setView] = useState(false);
  const media = /\.(png|jpe?g|gif|webp|mp4|webm|mov)$/i, voice = /\.(weba|ogg|mp3|m4a|wav)$/i;
  const sourceMessages = p.mediaUserId ? profileMsgs : p.msgs;
  const items = sourceMessages.filter(m => tab === 'gifs' ? m.file_id && /\.gif$/i.test(m.file_name!) : tab === 'links' ? /https?:\/\//.test(m.body) : m.file_id && (
    tab === 'media' ? media.test(m.file_name!) : tab === 'voice' ? voice.test(m.file_name!) : !media.test(m.file_name!) && !voice.test(m.file_name!)));
  const share = () => copy(p.username ? '@' + p.username : p.name);
  return (
    <div className="page over">
      <div className="top"><button className="round" aria-label={tr('بازگشت')} onClick={p.close}><ArrowRight /></button>
        <button className="round" aria-label={tr('منو')} onClick={() => setMenu(!menu)}><MoreVertical /></button></div>
      {botError && <p role="alert">{tr(botError)}</p>}
      {menu && boss && p.username && !official && <div className="card pop">
        <button className="row" onClick={() => adminAction(verified ? 'unverify' : 'verify')}>{verified ? tr('گرفتن تیک آبی') : tr('دادن تیک آبی')}</button>
        <button className="row danger" onClick={() => adminAction(banned ? 'unban' : 'ban')}>{banned ? tr('آنبن این اکانت') : tr('بن این اکانت')}</button>
        <button className="row danger" onClick={toggleBlock}>{isBlocked ? tr('رفع مسدودی') : tr('مسدود کردن')}</button>
        <button className="row" onClick={() => userAsk('display','تنظیم نام')}>{tr('تنظیم نام')}</button>
        <button className="row" onClick={() => userAsk('username','تنظیم آیدی')}>{tr('تنظیم آیدی')}</button>
        <button className="row" onClick={() => userAsk('bio','تنظیم بیو')}>{tr('تنظیم بیو')}</button>
      </div>}
      {menu && official && boss && <div className="card pop">
        <button className="row" onClick={() => botAsk('name', 'تنظیم نام')}>{tr('تنظیم نام')}</button>
        <button className="row" onClick={() => botAsk('bio', 'تنظیم بیو')}>{tr('تنظیم بیو')}</button>
        <label className="row">{tr('تنظیم پروفایل')}<input type="file" accept="image/*" hidden onChange={e => { const f = e.target.files?.[0]; if (f) profileImage(f).then(avatar => botEdit({ avatar }), error => setBotError((error as Error).message)); }} /></label>
        <button className="row" onClick={() => botAsk('username', 'تنظیم آیدی')}>{tr('تنظیم آیدی')}</button>
        <button className="row danger" onClick={() => botEdit({ avatar: null })}>{tr('حذف عکس پروفایل')}</button>
      </div>}
      {menu && !official && !boss && <div className="card pop">{p.username
        ? <button className="row danger" onClick={toggleBlock}>{isBlocked ? tr('رفع مسدودی') : tr('مسدود کردن')}</button>
        : <button className="row" onClick={share}><Share2 size={18} />{tr('اشتراک نام')}</button>}</div>}
      {view && <Photos owner={p.username ?? p.id} mine={!!p.canManagePhotos || (!!p.bot && boss)} close={() => setView(false)} />}
      <div className="profile-banner profile-banner-user" style={p.banner ? { backgroundImage: 'url(' + p.banner + ')' } : undefined}>
        <div className="profile-banner-identity">
          <div className="profile-avatar">
            <div onClick={() => setView(true)}>{p.pic}</div>
            {presenceTone({online:p.online,hide:p.hide,banned:p.banned,presence_mode:p.presenceMode}) !== 'none'
              && <i className={'presence-dot ' + presenceTone({online:p.online,hide:p.hide,banned:p.banned,presence_mode:p.presenceMode})} />}
          </div>
          <div className="profile-names">
            <div className="profile-name-line">
              <h2>{p.name}<Badge user={p.username} verified={verified} /></h2>
                </div>
            <small>{p.status}</small>
          </div>
        </div>
      </div>
      <div className="trio">
        <button onClick={p.message ?? p.close}><MessageCircle />{tr('پیام')}</button>
        <button onClick={() => { flip('muted', p.id); setMuted(!muted); }}>{muted ? <BellOff /> : <Bell />}{muted ? tr('با صدا') : tr('بی‌صدا')}</button>
        <button onClick={share}><Share2 />{tr('اشتراک')}</button>
      </div>
      {p.username && <div className="card info-card"><b dir="auto">@{p.username}<Badge user={p.username} verified={verified} /></b><small>{tr('نام کاربری')}</small>{p.bio && <><b dir="auto">{p.bio}</b><small>{tr('بیو')}</small></>}</div>}
      {p.children && <div className="card info">{p.children}</div>}
      <div className="seg">{[['media', tr('رسانه')], ['files', tr('فایل')], ['links', tr('لینک')], ['gifs', tr('گیف')], ...(p.groups ? [['groups', tr('گروه‌ها')]] : []), ['voice', tr('صدا')]].map(([k, t]) =>
        <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{t}</button>)}</div>
      {tab === 'groups' ? <div className="card">{p.groups!.map(g => <button className="row" key={g.id} onClick={() => p.open!(g.id)}>{g.name}</button>)}</div> : mediaLoading && items.length === 0 ? <p className="note">{tr('در حال بارگذاری…')}</p> : items.length === 0 ? <p className="note">{tr('هنوز چیزی اینجا نیست')}</p> :
        <div className={tab === 'media' ? 'grid' : 'card info-card'}>{items.map(m => <div key={m.id}>{m.file_id ? <Attachment id={m.id} name={m.file_name!} /> : <p dir="auto">{m.body}</p>}</div>)}</div>}
    </div>
  );
}

export default function Pages(p: Props) {
  const [me, setMe] = useState<Me | null>(null);
  const [sub, setSub] = useState('');
  const [view, setView] = useState(false);
  const [error, setError] = useState('');
  const [find, setFind] = useState<string | null>(null);
  const [devices, setDevices] = useState(0);
  const [files, setFiles] = useState({ used: 0, quota: 5 * 1024 ** 3, n: 0 });
  const [, refresh] = useState(0);
  const [publics, setPublics] = useState<{ id: string; title: string }[]>([]);
  const [contactMenu, setContactMenu] = useState<{ id: string; username: string; blocked: boolean } | null>(null);
  const contactHold = useRef<number | null>(null);
  const contactHeld = useRef(false);
  const [birthdayInput, setBirthdayInput] = useState('');
  useEffect(() => {
    if (sub === 'privacy') {
      if (!me?.birthday) setBirthdayInput('');
      else {
        const d = new Date(me.birthday);
        setBirthdayInput(String(d.getUTCMonth()+1).padStart(2,'0') + '/' + String(d.getUTCDate()).padStart(2,'0') + '/' + String(d.getUTCFullYear()).slice(-2));
      }
    }
  }, [sub, me?.birthday]);

  useEffect(() => { if (p.page === 'contacts') {
    let live = true;
    void readSnapshot<typeof publics>(p.userId, 'publics').then(cached => { if (live && cached) setPublics(cached); });
    call<typeof publics>('publics', {}, 9000).then(data => { if (!live) return; setPublics(data); void writeSnapshot(p.userId, 'publics', data); }, () => {});
    return () => { live = false; };
  } }, [p.page, p.userId]);
  const fail = (e: Error) => setError(e.message);
  const load = async () => {
    const cached = await readSnapshot<Me>(p.userId, 'profile');
    if (cached) setMe(old => old || cached);
    try {
      const fresh = await call<Me>('me', {}, 9000);
      setMe(fresh);
      void writeSnapshot(p.userId, 'profile', fresh);
      setError('');
    } catch (e) { if (!cached) fail(e as Error); }
  };
  useEffect(() => { let live = true; void (async () => {
    const cached = await readSnapshot<Me>(p.userId, 'profile');
    if (live && cached) setMe(cached);
    try {
      const fresh = await call<Me>('me', {}, 9000);
      if (live) { setMe(fresh); void writeSnapshot(p.userId, 'profile', fresh); }
    } catch (e) { if (live && !cached) fail(e as Error); }
  })(); return () => { live = false; }; }, [p.userId]);
  useEffect(() => { setSub(''); }, [p.page]);
  useEffect(() => {
    if (p.page !== 'settings') return;
    let live = true;
    void readSnapshot<number>(p.userId, 'devices').then(value => { if (live && value !== null) setDevices(value); });
    call<number>('devices', {}, 9000).then(value => { if (live) { setDevices(value); void writeSnapshot(p.userId, 'devices', value); } }, () => {});
    return () => { live = false; };
  }, [p.page, p.userId]);
  useEffect(() => {
    if (sub !== 'data') return;
    let live = true;
    void readSnapshot<typeof files>(p.userId, 'storage').then(value => { if (live && value) setFiles(value); });
    call<typeof files>('storage', {}, 9000).then(value => { if (live) { setFiles(value); void writeSnapshot(p.userId, 'storage', value); } }, () => {});
    return () => { live = false; };
  }, [sub, p.userId]);
  const save = (data: Partial<Me>) => {
    const updated = me ? { ...me, ...data } : null;
    if (updated) { setMe(updated); void writeSnapshot(p.userId, 'profile', updated); }
    return call('profile', { ...me, ...data }, 12000).then(() => { setError(''); return load(); }, fail);
  };
  const toggle = (k: string, v = 'off') => { flip(k, v); refresh(n => n + 1); };
  const togglePush = async () => {
    try {
      if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
        throw new Error('این مرورگر از اعلان Push پشتیبانی نمی‌کند');
      }
      if (pref('browserNotify') === 'on') {
        const currentRegistration = await navigator.serviceWorker.ready;
        const currentSubscription = await currentRegistration.pushManager.getSubscription();
        if (currentSubscription) {
          await call('pushUnsubscribe', { endpoint: currentSubscription.endpoint });
          await currentSubscription.unsubscribe();
          localStorage.setItem('browserNotify', 'off');
          refresh(n => n + 1);
          return;
        }
      }
      const permission = Notification.permission === 'granted'
        ? 'granted'
        : await Notification.requestPermission();
      if (permission !== 'granted') throw new Error('اجازهٔ اعلان داده نشد؛ اعلان را از تنظیمات مرورگر فعال کن');
      const { publicKey } = await call<{ publicKey: string }>('pushKey');
      const applicationServerKey = decodeVapidKey(publicKey).buffer as ArrayBuffer;
      const registration = await navigator.serviceWorker.ready;
      const existing = await registration.pushManager.getSubscription();
      const subscription = existing || await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey });
      await call('pushSubscribe', { subscription: subscription.toJSON() });
      localStorage.setItem('browserNotify', 'on');
      refresh(n => n + 1);
    } catch (error) {
      setError((error as Error).message || 'فعال‌سازی اعلان انجام نشد');
    }
  };
  const open = (s: string) => { p.go('settings'); setTimeout(() => setSub(s)); };

  if (p.page === 'contacts') return (
    <div className="page"><h2>{tr('مخاطبین')}</h2>
      <div className="card">
        <Row icon={<Users />} color="#080808" title={tr('گروه تازه')} sub={tr('ساخت گروه')} on={() => p.make('group')} />
        <Row icon={<Megaphone />} color="#080808" title={tr('کانال تازه')} sub={tr('ساخت کانال')} on={() => p.make('channel')} />
        <Row icon={<UserPlus />} color="#080808" title={tr('پیام به نام کاربری')} sub={tr('گفتگوی خصوصی')} on={() => ask(tr('نام کاربری'), '').then(u => u && p.start(u.trim().toLowerCase()))} />
        <Row icon={<Link />} color="#080808" title={tr('پیوستن به کانال')} sub={tr('با کد یا لینک')} on={() => p.make('join')} />
        <Row icon={<Bookmark />} color="#080808" title={tr('پیام‌های ذخیره‌شده')} sub={tr('یادداشت برای خودتان')} on={() => p.make('saved')} />
      </div>
      {publics.length > 0 && <div className="card">{publics.map(c => <Row key={c.id} icon={<Megaphone />} color="#080808" title={c.title} sub={tr('کانال عمومی')} on={() => p.join(c.id)} />)}</div>}
      <div className="card contacts-list">{p.contacts.length === 0 && <p className="note">{tr('با ساختن گفتگوی خصوصی، مخاطب اینجا دیده می‌شود.')}</p>}
        {p.contacts.map(c => <button className="row contact-row" key={c.id}
          onPointerDown={() => { contactHeld.current = false; if (contactHold.current) window.clearTimeout(contactHold.current); contactHold.current = window.setTimeout(() => { contactHeld.current = true; setContactMenu({ id:c.id, username:c.username, blocked:c.blocked }); }, 480); }}
          onPointerUp={() => { if (contactHold.current) window.clearTimeout(contactHold.current); }}
          onPointerLeave={() => { if (contactHold.current) window.clearTimeout(contactHold.current); }}
          onPointerCancel={() => { if (contactHold.current) window.clearTimeout(contactHold.current); }}
          onContextMenu={e => { e.preventDefault(); setContactMenu({ id:c.id, username:c.username, blocked:c.blocked }); }}
          onClick={() => { if (contactHeld.current) { contactHeld.current = false; return; } if (contactMenu) { setContactMenu(null); return; } c.open(); }}>
          {c.pic}<span><b>{c.name}</b></span></button>)}</div>
      {contactMenu && <div className="contact-menu-backdrop" onClick={() => setContactMenu(null)}>
        <div className="card contact-menu" onClick={e => e.stopPropagation()}>
          <button className="row" onClick={() => { const c = contactMenu; setContactMenu(null); void call('block', { user:c.username, on:!c.blocked }).then(() => refresh(n => n + 1), e => setError(e.message)); }}>{contactMenu.blocked ? tr('رفع مسدودی') : tr('مسدود کردن')}</button>
          <button className="row danger" onClick={() => { const c = contactMenu; setContactMenu(null); void ask(tr('این مخاطب از فهرست حذف شود؟')).then(ok => ok !== null && call('chatDelete', { ids:[c.id], all:false }).catch(e => setError(e.message))); }}>{tr('حذف مخاطب')}</button>
        </div>
      </div>}
    </div>
  );
  if (!me) return <div className="page"><p className="note">{tr(error) || tr('در حال بارگذاری…')}</p></div>;

  const photo = (f?: File) => f && profileImage(f).then(avatar => save({ avatar }), error => setError((error as Error).message));
  const setBanner = (f?: File) => f && shrinkBanner(f).then(banner => save({ banner }), error => setError((error as Error).message));
  const picker = <input type="file" accept="image/*" hidden onChange={e => { photo(e.target.files?.[0]); e.target.value = ''; }} />;
  const bannerPicker = <input type="file" accept="image/*" hidden onChange={e => { setBanner(e.target.files?.[0]); e.target.value = ''; }} />;
  const rows: [string, ReactNode, string, string, string][] = [
    ['account', <User />, '#080808', tr('حساب'), tr('نام کاربری، نام و بیو')],
    ['chat', <MessageCircle />, '#080808', tr('تنظیمات گفتگو'), tr('تم و اندازه متن')],
    ['privacy', <Lock />, '#080808', tr('حریم خصوصی و امنیت'), tr('آخرین بازدید و رمز')],
    ['notify', <Bell />, '#080808', tr('اعلان‌ها'), tr('صدای پیام')],
    ['data', <Database />, '#080808', tr('داده و حافظه'), tr('دانلود رسانه')],
    ['folders', <Folder />, '#080808', tr('پوشه‌های گفتگو'), tr('تب‌های لیست')],
    ['devices', <Laptop />, '#080808', tr('دستگاه‌ها'), `${devices} ${tr('نشست فعال')}`]];

  rows.push(['language', <Globe />, '#080808', tr('زبان'), lang === 'en' ? 'English' : 'فارسی']);

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    save({ display: String(f.get('display')), bio: String(f.get('bio')) }).then(() => setSub(''));
  }
  const sw = (title: string, on: boolean, act: () => void) => <button className="row" onClick={act}><span><b>{title}</b></span><u className={on ? 'sw on' : 'sw'} /></button>;
  const form = <form className="card new" onSubmit={submit}>
    <input name="display" defaultValue={me.display ?? ''} placeholder={tr('نام نمایشی')} maxLength={40} />
    <input name="bio" defaultValue={me.bio ?? ''} placeholder={tr('بیو')} maxLength={140} />
    <button className="primary">{tr('ذخیره')}</button></form>;
  const info = <div className="card info-card">
    <b dir="auto">@{me.username}</b><small>{tr('نام کاربری')}</small>
    {me.bio && <><b dir="auto">{me.bio}</b><small>{tr('بیو')}</small></>}
  </div>;

  if (sub) return (
    <div className="page" key={sub}>
      <div className="top"><button className="round" aria-label={tr('بازگشت')} onClick={() => setSub('')}><ArrowRight /></button></div>
      <h2>{rows.find(r => r[0] === sub)?.[3] ?? tr('ویرایش اطلاعات')}</h2>
      {error && <p role="alert">{tr(error)}</p>}
      {sub === 'account' || sub === 'edit' ? <>{form}{info}</> : <div className="card">
        {sub === 'language' && [['en', 'English'], ['fa', 'فارسی']].map(([k, label]) => <div key={k}>{sw(label, lang === k, () => { localStorage.setItem('lang', k); location.reload(); })}</div>)}
        {sub === 'chat' && <>{sw(tr('حالت شب'), !p.light, p.toggle)}<label className="row">{tr('اندازه متن')} <input type="range" min="13" max="19" value={p.size} onChange={e => p.setSize(+e.target.value)} /></label></>}
        {sub === 'privacy' && <>
          {sw(tr('نمایش آخرین بازدید و آنلاین'), !me.hide, () => save({ hide: !me.hide }))}
          <div className="birthday-setting">
            <label htmlFor="birthday">{tr('ماه تولد')} (MM/DD/YY)</label>
            <div className="birthday-row">
              <input id="birthday" value={birthdayInput} onChange={e => setBirthdayInput(e.target.value.slice(0,8))} placeholder="MM/DD/YY" inputMode="numeric" maxLength={8} />
              <button className="primary" onClick={() => {
                const match = birthdayInput.trim().match(/^(\d{2})\/(\d{2})\/(\d{2})$/);
                if (!match) { setError(tr('تاریخ را به شکل MM/DD/YY وارد کن')); return; }
                const month = Number(match[1]), day = Number(match[2]), shortYear = Number(match[3]);
                const year = shortYear <= 29 ? 2000 + shortYear : 1900 + shortYear;
                const d = new Date(Date.UTC(year, month - 1, day));
                if (d.getUTCFullYear() !== year || d.getUTCMonth() !== month - 1 || d.getUTCDate() !== day || d > new Date()) { setError(tr('تاریخ تولد نامعتبر است')); return; }
                const iso = year + '-' + String(month).padStart(2,'0') + '-' + String(day).padStart(2,'0');
                save({ birthday: iso }).then(() => setError(''));
              }}>{tr('ذخیره')}</button>
            </div>
            <small>{tr('تاریخ تولد فقط برای خودت ذخیره می‌شود')}</small>
          </div>
          <div className="presence-options">
            <b>{tr('وضعیت حضور')}</b>
            {([['online','آنلاین','online'],['offline','آفلاین','offline'],['dnd','مزاحم نشوید','dnd']] as const).map(([mode,label,tone]) =>
              <button key={mode} className={me.presence_mode === mode ? 'row selected' : 'row'} onClick={() => save({ presence_mode:mode })}>
                <span className={'presence-dot ' + tone} /><b>{label}</b>{me.presence_mode === mode && <span className="presence-selected">✓</span>}
              </button>)}
          </div>
          <button className="row" onClick={p.password}>{tr('تغییر رمز عبور')}</button>
        </>}
        {sub === 'notify' && <>
          {sw(tr('صدای پیام تازه'), !pref('sound'), () => toggle('sound'))}
          {sw(tr('اعلان فوری حتی با بسته‌بودن برنامه'), pref('browserNotify') === 'on', () => { void togglePush(); })}
          <p className="note">{tr('برای دریافت اعلان، این گزینه را روشن کن و اجازهٔ اعلان سیستم را بده. پشتیبانی به مرورگر و تنظیمات باتری گوشی بستگی دارد.')}</p>
        </>}
        {sub === 'data' && <>{sw(tr('دانلود خودکار رسانه'), !pref('manual'), () => toggle('manual'))}<p className="note">{files.n} {tr('فایل')} · {tr('مصرف‌شده')}: {mb(files.used)} · {tr('باقی‌مانده')}: {mb(files.quota - files.used)}<progress value={files.used} max={files.quota} /></p></>}
        {sub === 'folders' && [['dm', tr('تب خصوصی')], ['group', tr('تب گروه')], ['channel', tr('تب کانال')]].map(([k, t]) => <div key={k}>{sw(t, !list('tabs').includes(k), () => toggle('tabs', k))}</div>)}
        {sub === 'devices' && <Devices />}
      </div>}
    </div>
  );

  const settings = p.page === 'settings';
  return (
    <div className="page" key={p.page}>
      <div className="top">
        <button className="round" aria-label={tr('اشتراک نام کاربری')} onClick={() => copy('@' + me.username)}><Share2 /></button>
        <button className="round" aria-label={settings ? tr('جستجو') : tr('خروج')} onClick={() => settings ? setFind(find === null ? '' : null) : ask(tr('خارج می‌شوید؟')).then(r => r !== null && p.logout())}>{settings ? <Search /> : <MoreVertical />}</button>
      </div>
      {find !== null && settings && <input className="search" autoFocus placeholder={tr('جستجو در تنظیمات')} value={find} onChange={e => setFind(e.target.value)} />}
      <div className="profile-banner" style={me.banner ? { backgroundImage: 'url(' + me.banner + ')' } : undefined}>
        <label className="banner-control"><Camera size={16} />{tr('تنظیم بنر')}{bannerPicker}</label>
      </div>
      <div className="profile-identity own">
        <div className="profile-avatar own-avatar">
          {settings
            ? <label className="photo">{me.avatar ? <img src={me.avatar} alt={tr('عکس پروفایل')} /> : <i>{me.username[0].toUpperCase()}</i>}<em><Camera size={18} /></em>{picker}</label>
            : <div className="photo" onClick={() => setView(true)}>{me.avatar ? <img src={me.avatar} alt="" /> : <i>{me.username[0].toUpperCase()}</i>}</div>}
          <i className={'presence-dot ' + presenceTone({online:me.presence_mode !== 'offline',presence_mode:me.presence_mode})} />
        </div>
        {view && <Photos owner={me.username} mine close={() => { setView(false); load(); }} />}
        <div className="profile-names"><h2>{me.display || me.username}<Badge user={me.username} verified={me.verified} /></h2>
        </div>
      </div>
      {error && <p role="alert">{tr(error)}</p>}
      {settings ? <>
        <div className="card">{rows.filter(r => !find || (r[3] + r[4]).includes(find)).map(([k, icon, color, title, s]) => <Row key={k} icon={icon} color={color} title={title} sub={s} on={() => setSub(k)} />)}</div>
        <div className="card"><button className="row" onClick={() => ask(tr('خارج می‌شوید؟')).then(r => r !== null && p.logout())}>{tr('خروج از حساب')}</button></div>
      </> : <>
        <div className="trio">
          <label><Camera />{tr('عکس تازه')}{picker}</label>
          <button onClick={() => setSub('edit')}><Pencil />{tr('ویرایش')}</button>
          <button onClick={() => open('')}><Settings />{tr('تنظیمات')}</button>
        </div>
        {info}
      </>}
    </div>
  );
}

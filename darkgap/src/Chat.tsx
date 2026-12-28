import { shatter } from './fx';
import { bots } from './Badge';
import { uploadFile } from './upload';
import raw from './emoji.txt?raw';
import { tr, lang } from './i18n';
import { useCallback, useEffect, useRef, useState, FormEvent } from 'react';
import { call, socket } from './api';
import { readSnapshot, writeSnapshot, clearUserSnapshots } from './storage';
import { ask, copy } from './dialog';
import { Editor, Channel } from './Make';
import Rich from './Rich';
import Found from './Found';
import { Badge } from './Badge';
import { Attach, Permissions } from './Media';
import { Player, mb } from './Audio';
import { askDelete } from './dialog';
import Group from './Group';
import Attachment from './File';
import Pages, { UserProfile, pref, presenceLabel } from './Pages';
import { MessageCircle, Users, Settings, CircleUser, Search, Paperclip, Mic, Square, SendHorizontal, Check, ArrowRight, PenLine, ArrowUp, ChevronDown, ChevronUp, Reply, Copy, Forward, Pin, Trash2, Pencil, CheckCheck, X, Eye } from 'lucide-react';

type Room = { id: string; created_at: string; pinned: string | null; pinned_body: string | null; about: string | null; avatar: string | null; public: boolean; link: string | null; count: number; locked: boolean; archived: boolean; closed: boolean; last: { body: string; at: string } | null; unread: number; kind: string; title: string | null; members: { user_id: string; role: string; muted: boolean; custom_title?: string | null; read_at: string; seen: string | null; hide: boolean; i_blocked: boolean; blocked_me: boolean; presence_mode: 'online' | 'offline' | 'dnd'; banner: string | null; online: boolean; bot: boolean; monthly: number | null; denied: string[]; profiles: { username: string; display: string | null; avatar: string | null; name_color: string; bio: string | null; verified: boolean; banned: boolean; hide: boolean; presence_mode: 'online' | 'offline' | 'dnd' } }[] };
type Msg = { id: string; sender: string; body: string; created_at: string; edited_at: string | null; reply_to: string | null; buttons: [string, string][][] | null; file_id: string | null; album: string | null; size: number | null; duration: number | null; file_name: string | null; reactions: Record<string, string>; forwarded: string | null; view_count?: number; client_nonce?: string | null };

const emojis = raw.trim().split(/\s+/);

export default function Chat({ me }: { me: string }) {
  const [rooms, setRooms] = useState<Room[]>([]);
  const [active, setActive] = useState(() => new URLSearchParams(location.search).get('chat') || '');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [editing, setEditing] = useState('');
  const [error, setError] = useState('');
  const [reply, setReply] = useState<Msg | null>(null);
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState(false);
  const sendLock = useRef(false);
  const [sending, setSending] = useState(false);
  const [menu, setMenu] = useState(false);
  const [info, setInfo] = useState(false);
  const [profileTarget, setProfileTarget] = useState<Room['members'][number] | null>(null);
  const [finding, setFinding] = useState(false);
  const [filter, setFilter] = useState('');
  const [sel, setSel] = useState('');
  const [light, setLight] = useState(localStorage.getItem('theme') === 'light');
  useEffect(() => { document.documentElement.dataset.theme = light ? 'light' : ''; localStorage.setItem('theme', light ? 'light' : ''); }, [light]);
  const [tab, setTab] = useState('');
  const [typing, setTyping] = useState('');
  const [fwd, setFwd] = useState<string[]>([]);
  const [pending, setPending] = useState<{ name: string; size: number; sent: number; speed: number } | null>(null);
  const cancel = useRef(false);
  const aborter = useRef<AbortController | null>(null);
  const [attach, setAttach] = useState(false);
  const [gifOpen, setGifOpen] = useState(false);
  const [gifs, setGifs] = useState<{ file_id: string; file_name: string; url: string }[]>([]);
  const [gifLoading, setGifLoading] = useState(false);
  const [gifMenuId, setGifMenuId] = useState('');
  const gifHold = useRef(0), gifHeld = useRef(false);
  const [picked, setPicked] = useState<string[]>([]);
  const swipeStart = useRef<{ x: number; y: number } | null>(null);
  const swiped = useRef(false);
  const hold = useRef(0), held = useRef(false);
  const [size, setSize] = useState(Number(localStorage.getItem('size')) || 15);
  const typed = useRef(0);
  useEffect(() => { document.body.style.fontSize = size + 'px'; localStorage.setItem('size', String(size)); }, [size]);
  useEffect(() => {
    let timer = 0;
    const on = (t: { chat: string }) => { setTyping(t.chat); clearTimeout(timer); timer = window.setTimeout(() => setTyping(''), 2500); };
    socket.on('typing', on);
    return () => { socket.off('typing', on); clearTimeout(timer); };
  }, []);
  const [page, setPage] = useState('chats');
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const unread = useRef(-1);
  useEffect(() => {
    const n = rooms.filter(r => !pref('muted').includes(r.id)).reduce((t, r) => t + r.unread, 0);
    if (unread.current >= 0 && n > unread.current && !pref('sound')) try {
      const a = new AudioContext(), o = a.createOscillator(), g = a.createGain();
      g.gain.value = 0.05; o.frequency.value = 740; o.connect(g).connect(a.destination);
      o.start(); o.stop(a.currentTime + 0.12); o.onended = () => a.close();
    } catch {}
    if (rooms.length) unread.current = n;
  }, [rooms]);
  const [maker, setMaker] = useState<'' | 'group' | 'channel' | 'edit'>('');
  const [all, setAll] = useState(false);
  const [pos, setPos] = useState(0);
  const [mention, setMention] = useState('');
  const [chats, setChats] = useState<string[]>([]);
  const [archive, setArchive] = useState(false);
  const [pulled, setPulled] = useState(false);
  const startY = useRef(0);
  const [kb, setKb] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState<'connecting' | 'connected' | 'offline' | 'hidden'>(() => socket.connected ? 'hidden' : 'connecting');
  const current = useRef('');
  const end = useRef<HTMLDivElement>(null);
  current.current = active;

  const fail = (e: Error) => setError(e.message);
  const loadRooms = useCallback(async () => {
    const cached = await readSnapshot<Room[]>(me, 'rooms');
    if (cached?.length) setRooms(old => old.length ? old : cached);
    try {
      const list = await call<Room[]>('rooms');
      for (const r of list) for (const m of r.members) if (m.bot) bots.add(m.profiles.username);
      setRooms(list);
      void writeSnapshot(me, 'rooms', list);
    } catch (e) { if (!cached?.length) fail(e as Error); }
  }, [me]);
  const loadRoom = useCallback(async (id: string) => {
    if (!id) return;
    const cached = await readSnapshot<Room>(me, 'room', id);
    if (cached) setRooms(old => old.some(r => r.id === id) ? old : [cached, ...old]);
    try {
      const updated = await call<Room | null>('room', { chat: id });
      if (!updated) { setRooms(old => old.filter(r => r.id !== id)); return; }
      for (const member of updated.members) if (member.bot) bots.add(member.profiles.username);
      void writeSnapshot(me, 'room', updated, id);
      setRooms(old => [updated, ...old.filter(r => r.id !== id)].sort((a, b) =>
        Date.parse(b.last?.at || b.created_at) - Date.parse(a.last?.at || a.created_at)));
    } catch (e) { if (!cached) fail(e as Error); }
  }, [me]);
  const loadMsgs = useCallback(async () => {
    const id = current.current;
    if (!id) return;
    const cached = await readSnapshot<Msg[]>(me, 'messages', id);
    if (cached && id === current.current) setMsgs(old => old.length ? old : cached);
    await call<Msg[]>('msgs', { chat: id }).then(d => {
      if (id !== current.current) return;
      setMsgs(old => {
        const keep = new Set(d.map(m => m.id));
        for (const m of old) if (!keep.has(m.id) && (d.length < 200 || m.created_at > d[0].created_at)) shatter(document.querySelector(`[id="m${m.id}"] article`));
        return d;
      });
      setError('');
      void writeSnapshot(me, 'messages', d, id);
    }, e => { if (!cached?.length) fail(e as Error); });
  }, [me]);
  useEffect(() => {
    const token = localStorage.getItem('dg');
    if (token) navigator.serviceWorker?.ready.then(reg => reg.active?.postMessage({ type: 'DG_AUTH', token })).catch(() => {});
    const onWorkerMessage = (event: MessageEvent) => {
      const data = event.data;
      if (data?.type === 'OPEN_CHAT' && typeof data.chatId === 'string') {
        setPage('chats');
        setActive(data.chatId);
      }
    };
    navigator.serviceWorker?.addEventListener('message', onWorkerMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onWorkerMessage);
  }, []);
  useEffect(() => {
    let timer = 0;
    // چند رویداد پشت سر هم فقط یک بار بارگذاری می‌شوند
    const load = () => { clearTimeout(timer); timer = window.setTimeout(() => { loadRooms(); loadMsgs(); }, 45); };
    const onRoomChanged = (event: { chat: string; messages?: boolean }) => {
      if (!event?.chat) return;
      loadRoom(event.chat);
      if (event.messages && event.chat === current.current) loadMsgs();
    };
    const onNewMessage = (event: { chat: string; message: Msg }) => {
      if (!event?.chat || !event.message) return;
      const message = event.message;
      setRooms(old => old.map(r => r.id === event.chat ? { ...r, last: { body: message.body || message.file_name || 'رسانه', at: message.created_at }, unread: event.chat === current.current ? 0 : message.sender === me ? r.unread : r.unread + 1 } : r));
      if (event.chat !== current.current) return;
      setMsgs(old => {
        const nonceIndex = message.client_nonce ? old.findIndex(m => m.client_nonce === message.client_nonce) : -1;
        let next: Msg[];
        if (nonceIndex >= 0) next = old.map((m, i) => i === nonceIndex ? message : m);
        else if (old.some(m => m.id === message.id)) next = old.map(m => m.id === message.id ? message : m);
        else next = [...old, message];
        void writeSnapshot(me, 'messages', next, event.chat);
        return next;
      });
    };
    const onPresence = (event: { userId: string; online: boolean; seen?: string | null }) => {
      if (!event?.userId) return;
      setRooms(old => old.map(r => ({ ...r, members: r.members.map(m => m.user_id !== event.userId ? m : ({
        ...m,
        online: !m.hide && m.presence_mode !== 'offline' && event.online,
        seen: m.hide ? null : event.seen ?? m.seen
      })) })));
    };
    const wake = () => { if (document.hidden) return; if (socket.connected) load(); else socket.connect(); };
    const ready = () => load();
    let connectedTimer = 0;
    const up = () => { setConnectionStatus('connected'); window.clearTimeout(connectedTimer); connectedTimer = window.setTimeout(() => setConnectionStatus('hidden'), 1450); };
    const down = () => { window.clearTimeout(connectedTimer); setConnectionStatus('offline'); };
    const retrying = () => setConnectionStatus('connecting');
    load();
    socket.on('changed', load).on('room-changed', onRoomChanged).on('message:new', onNewMessage).on('presence', onPresence).on('ready', ready).on('connect', up).on('disconnect', down).on('connect_error', retrying);
    socket.io.on('reconnect_attempt', retrying);
    document.addEventListener('visibilitychange', wake);
    window.addEventListener('online', wake);
    return () => {
      clearTimeout(timer);
      socket.off('changed', load).off('room-changed', onRoomChanged).off('message:new', onNewMessage).off('presence', onPresence).off('ready', ready).off('connect', up).off('disconnect', down).off('connect_error', retrying);
      socket.io.off('reconnect_attempt', retrying);
      window.clearTimeout(connectedTimer);
      document.removeEventListener('visibilitychange', wake);
      window.removeEventListener('online', wake);
    };
  }, [loadRooms, loadRoom, loadMsgs]);
  useEffect(() => { setMsgs([]); setEditing(''); setText(''); setReply(null); setQuery(''); setSel(''); setPicked([]); setInfo(false); setFinding(false); loadMsgs(); }, [active, loadMsgs]);
  useEffect(() => { end.current?.scrollIntoView(); }, [msgs.length, !!pending]);

  const name = (r: Room) => r.kind === 'saved' ? tr('پیام‌های ذخیره‌شده')
    : r.title ?? (p => p && (p.display || p.username))(r.members.find(m => m.user_id !== me)?.profiles) ?? tr('گفتگو');
  const room = rooms.find(r => r.id === active);
  const who = (id: string) => room?.members.find(m => m.user_id === id)?.profiles.username;
  const myRole = room?.members.find(m => m.user_id === me);
  const owner = (room?.kind === 'group' || room?.kind === 'channel') && !!myRole && myRole.role !== 'member';

  useEffect(() => { if (active && msgs.length) call('read', { chat: active }).catch(() => {}); }, [msgs, active]);
  const act = (event: string, args: object) => call(event, args).then(() => setError(''), fail);
  function pick(id: string) {
    if (fwd.length) { (async () => { for (const m of fwd) await act('forward', { id: m, chat: id }); })(); setFwd([]); }
    setActive(id);
  }
  async function changePassword() {
    const old = await ask(tr('رمز فعلی'), '', 'password'), next = old && await ask(tr('رمز تازه'), '', 'password');
    if (next) act('password', { old, next });
  }
  async function record() {
    if (rec) return rec.stop();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const r = new MediaRecorder(stream), chunks: Blob[] = [];
      r.ondataavailable = e => chunks.push(e.data);
      r.onstop = () => { stream.getTracks().forEach(t => t.stop()); setRec(null); cancel.current = false; upload(new window.File(chunks, 'voice.weba')); };
      r.start(); setRec(r);
    } catch { setError(tr('دسترسی به میکروفن ممکن نشد (فقط روی localhost یا HTTPS)')); }
  }
  async function go(event: string, args: object) {
    try { const id = await call<string>(event, args); setError(''); await loadRooms(); setActive(id); setMenu(false); }
    catch (e) { fail(e as Error); }
  }
  const open = (names: string[], title: string | null = null) => go('start', { names, title });
  function newChat(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const names = String(f.get('names')).toLowerCase().split(/[\s,،]+/).filter(Boolean);
    if (names.length) open(names, String(f.get('title')).trim() || null);
    e.currentTarget.reset();
  }
  async function send(e: FormEvent) {
    e.preventDefault();
    const body = text.trim(), chatId = active, replyId = reply?.id;
    if (!body || sendLock.current || sending || !chatId) return;
    if (blockState?.iBlocked || blockState?.blockedMe) return;
    sendLock.current = true;
    setSending(true);
    const previousText = text, previousReply = reply, editingId = editing;
    const nonce = crypto.randomUUID();
    let optimisticId = '';
    if (editingId) {
      setMsgs(old => old.map(m => m.id === editingId ? { ...m, body, edited_at: new Date().toISOString() } : m));
    } else {
      optimisticId = 'local-' + nonce;
      const optimistic: Msg = { id: optimisticId, sender: me, body, created_at: new Date().toISOString(), edited_at: null,
        reply_to: replyId || null, buttons: null, file_id: null, album: null, size: null, duration: null,
        file_name: null, reactions: {}, forwarded: null, client_nonce: nonce };
      setMsgs(old => { const next = [...old, optimistic]; void writeSnapshot(me, 'messages', next, chatId); return next; });
    }
    setText(''); setEditing(''); setReply(null); setError('');
    try {
      if (editingId) await call('edit', { id: editingId, body });
      else {
        const result = await call<{ sent?: boolean; duplicate?: boolean; message?: Msg | null }>('send', { chat: chatId, body, reply: replyId, clientNonce: nonce });
        if (result.message && current.current === chatId) setMsgs(old => {
          const next = old.map(m => m.client_nonce === nonce ? result.message! : m);
          if (!next.some(m => m.id === result.message!.id)) next.push(result.message!);
          void writeSnapshot(me, 'messages', next, chatId);
          return next;
        });
      }
    } catch (e) {
      if (current.current === chatId) {
        setMsgs(old => {
          const next = editingId
            ? old.map(m => m.id === editingId ? { ...m, body: previousText, edited_at: null } : m)
            : old.filter(m => m.id !== optimisticId);
          void writeSnapshot(me, 'messages', next, chatId);
          return next;
        });
        setText(previousText); setReply(previousReply);
      }
      fail(e as Error);
    } finally { sendLock.current = false; setSending(false); }
  }
  const remove = (m: Msg, all: boolean) => call('remove', { id: m.id, all }).then(() => loadMsgs(), fail);
  async function openGifPicker() {
    setGifOpen(true); setGifLoading(true);
    try {
      const saved = await call<{ file_id: string; file_name: string; url: string }[]>('myGifs');
      setGifs(saved);
    } catch (e) { fail(e as Error); }
    finally { setGifLoading(false); }
  }
  async function addNewGif() {
    try {
      const id = await call<string>('start', { names: ['gifbot'] });
      await loadRooms(); setActive(id); setKb(true); setGifOpen(false);
    } catch (e) { fail(e as Error); }
  }
  async function sendSavedGif(file_id: string) {
    try { await call('sendGif', { chat: active, file_id }); setGifMenuId(''); setGifOpen(false); await loadMsgs(); }
    catch (e) { fail(e as Error); }
  }
  async function deleteSavedGif(file_id: string) {
    try {
      await call('deleteSavedGif', { file_id });
      setGifs(old => old.filter(g => g.file_id !== file_id));
      setGifMenuId('');
    } catch (e) { fail(e as Error); }
  }
  const gifImageError = async (file_id: string) => {
    try {
      const url = await call<string>('gifLink', { file_id });
      setGifs(old => old.map(g => g.file_id === file_id ? { ...g, url } : g));
    } catch { /* Keep the saved item; a temporary link failure must not delete it. */ }
  };
  async function sendFiles(files: File[], caption: string) {
    const album = files.length > 1 ? '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, c => (+c ^ crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> +c / 4).toString(16)) : null;
    cancel.current = false;
    for (let i = 0; i < files.length && !cancel.current; i++) await upload(files[i], i === 0 ? caption : '', album);
  }
  async function upload(file?: File, caption = '', album: string | null = null) {
    if (!file) return;
    if (file.size > 2 * 1024 ** 3) return setError(tr('حداکثر حجم فایل ۲ گیگابایت است'));
    const chat = active;
    aborter.current = new AbortController();
    setBusy(true); setError('');
    try {
      const duration = file.type.startsWith('audio') ? await new Promise<number>(res => {
        const a = new Audio(), u = URL.createObjectURL(file);
        const end = (d: number) => { URL.revokeObjectURL(u); res(Number.isFinite(d) ? d : 0); };
        a.onloadedmetadata = () => end(a.duration); a.onerror = () => end(0); a.src = u;
      }) : 0;
      setPending({ name: file.name, size: file.size, sent: 0, speed: 0 });
      const up = await uploadFile(file, (sent, speed) => setPending({ name: file.name, size: file.size, sent, speed }), aborter.current.signal);
      await call('attach', { chat, upload: up.id, caption, album, duration, reply: reply?.id });
      localStorage.removeItem(up.key); setReply(null);
    } catch (e) { if (!cancel.current) fail(e as Error); }
    setPending(null); setBusy(false);
  }
  async function channel(join: boolean) {
    const value = (await ask(join ? tr('کد دعوت یا لینک کانال') : tr('نام کانال'), ''))?.trim();
    if (value) go(join ? 'join' : 'channel', join ? { code: value } : { name: value });
  }
  const saved = () => open([]);

  const loc = lang === 'en' ? 'en-US' : 'fa-IR', tz = 'Asia/Tehran';
  const time = (d: string) => new Date(d).toLocaleTimeString(loc, { timeZone: tz, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  const day = (d: string) => new Date(d).toLocaleDateString(loc, { timeZone: tz, month: 'long', day: 'numeric' });
  const avatar = (t: string, src?: string | null) => src ? <img className="av" src={src} alt="" /> : <i className="av" style={{ background: `hsl(${[...t].reduce((n, c) => n + c.charCodeAt(0), 0) % 50 - 15} 45% 42%)` }}>{t[0]?.toUpperCase()}</i>;
  const photo = (r: Room) => r.kind === 'dm' ? r.members.find(m => m.user_id !== me)?.profiles.avatar : r.avatar;
  const contacts = rooms.filter(r => r.kind === 'dm').map(r => {
    const m = r.members.find(x => x.user_id !== me)!;
    return { id:r.id, username:m.profiles.username, name:name(r), pic:avatar(name(r),photo(r)), blocked:!!m.i_blocked,
      open:() => { setPage('chats'); pick(r.id); } };
  }).filter(c => {
    const room = rooms.find(r => r.id === c.id);
    const member = room?.members.find(x => x.user_id !== me);
    return !!member && !member.bot;
  });
  const logout = () => call('logout').finally(() => { void clearUserSnapshots(me); localStorage.removeItem('payam:last-user'); localStorage.removeItem('dg'); location.reload(); });
  const channelReadOnly = !owner && (room?.kind === 'channel' || (room?.kind === 'group' && (room.locked || !!myRole?.muted)));
  const shown = msgs.filter(m => m.body.toLowerCase().includes(query.toLowerCase()));

  const other = room?.kind === 'dm' ? room.members.find(m => m.user_id !== me) : undefined;
  const blockState = other ? { iBlocked:other.i_blocked, blockedMe:other.blocked_me } : { iBlocked:false, blockedMe:false };
  const status = !room ? ''
    : typing === room.id ? tr('در حال تایپ…')
    : room.kind === 'dm'
      ? other?.bot ? `${other.monthly} ${tr('کاربر ماهانه')}`
        : other ? presenceLabel({ hide:other.hide, seen:other.seen, banned:other.profiles.banned || other.i_blocked || other.blocked_me }) : ''
    : room.kind === 'saved' ? '' : `${room.count} ${tr('عضو')}`;

  const shared = (u: string) => rooms.filter(r => r.kind === 'group' && r.members.some(m => m.profiles.username === u)).map(r => ({ id: r.id, name: name(r) }));
  const find = (u: string) => {
    const dm = rooms.find(r => r.kind === 'dm' && r.members.some(m => m.profiles.username === u && m.user_id !== me));
    const m = rooms.flatMap(r => r.members).find(x => x.profiles.username === u);
    return { dm:dm?.id, groups:shared(u), status:'' };
  };
  const chosen = msgs.filter(m => picked.includes(m.id));
  const removeAll = () => askDelete(tr('این پیام‌ها حذف شوند؟'), chosen.every(m => m.sender === me || owner) ? tr('برای بقیه هم حذف شود') : undefined).then(async r => { if (r === null) return; for (const m of chosen) await remove(m, r === 'all'); setPicked([]); });

  const archived = rooms.filter(r => r.archived && !r.closed);
  const locked = rooms.some(r => chats.includes(r.id) && (r.kind === 'saved' || (r.kind !== 'dm' && r.members.some(m => m.user_id === me && m.role === 'owner'))));
  const bulk = (event: string, args: object) => act(event, { ids: chats, ...args }).then(() => { if (chats.includes(active)) setActive(''); setChats([]); });
  const press = (id: string) => ({
    onPointerDown: () => { held.current = false; clearTimeout(hold.current); if (!chats.length) hold.current = window.setTimeout(() => { held.current = true; setChats([id]); }, 450); },
    onPointerUp: () => clearTimeout(hold.current), onPointerLeave: () => clearTimeout(hold.current), onPointerCancel: () => clearTimeout(hold.current),
    onContextMenu: (e: { preventDefault: () => void }) => e.preventDefault(),
    onClick: () => {
      if (held.current) held.current = false;
      else if (chats.length) setChats(chats.includes(id) ? chats.filter(x => x !== id) : [...chats, id]);
      else pick(id);
    }
  });

  return (
    <div className={room ? 'app open' : 'app'}>
      <aside>
        {page !== 'chats' ? <Pages userId={me} page={page} go={setPage} contacts={contacts} light={light} toggle={() => setLight(!light)} size={size} setSize={setSize} password={changePassword} logout={logout} make={k => k === 'join' ? channel(true) : k === 'saved' ? (setPage('chats'), saved()) : setMaker(k as 'group')} start={u => setMention(u)} join={id => { setPage('chats'); go('join', { code: id }); }} /> : <>
        <header>
          <h2>پیام</h2>
          <input className="pill" value={filter} onChange={e => setFilter(e.target.value)} placeholder={tr('جستجوی گفتگو')} />
        </header>
        {error && <p role="alert" onClick={() => setError('')}>{tr(error)}</p>}
        <div className="tabs">{[['', tr('همه')], ['dm', tr('خصوصی')], ['group', tr('گروه')], ['channel', tr('کانال')]].filter(([k]) => !k || !pref('tabs').includes(k)).map(([k, label]) =>
          <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{label}</button>)}</div>
        {fwd.length > 0 && <button className="replybar" onClick={() => setFwd([])}>{tr('مقصد فوروارد را انتخاب کنید ✕')}</button>}
        {chats.length > 0 && <div className="selbar">
          <button aria-label={tr('انصراف')} onClick={() => setChats([])}>✕</button><b>{chats.length} {tr('انتخاب‌شده')}</b>
          <button className="textbtn" onClick={() => bulk('archive', { on: !archive })}>{archive ? tr('خروج از بایگانی') : tr('بایگانی')}</button>
          <button aria-label={tr('حذف')} onClick={() => locked ? setError(tr('چتی که مالک آن هستید از اینجا پاک نمی‌شود')) : askDelete(tr('گفتگوهای انتخاب‌شده حذف شوند؟'), tr('برای بقیه هم حذف شود'), true).then(r => r !== null && bulk('chatDelete', { all: r === 'all' }))}><Trash2 /></button>
        </div>}
        {archive && <button className="replybar" onClick={() => { setArchive(false); setChats([]); }}>{tr('بایگانی')} ✕</button>}
        <nav key={tab + archive} onTouchStart={e => { startY.current = e.currentTarget.scrollTop <= 0 ? e.touches[0].clientY : 1e9; }}
          onTouchMove={e => { const d = e.touches[0].clientY - startY.current; if (d > 60) setPulled(true); else if (d < -60 && startY.current < 1e9) setPulled(false); }}>
          {/^@?[a-z0-9_]{3,32}$/i.test(filter) && <button className="row" onClick={() => setMention(filter.replace('@', ''))}><span><b dir="ltr">@{filter.replace('@', '')}</b><small>{tr('جستجوی سراسری')}</small></span></button>}
          {pulled && !archive && <button className="row archive" onClick={() => setArchive(true)}><i className="av">🗄</i><span><b>{tr('بایگانی')}</b><small>{archived.length}</small></span></button>}
          {rooms.filter(r => !r.closed && r.archived === archive && (!tab || r.kind === tab) && name(r).toLowerCase().includes(filter.toLowerCase())).map(r => (
          <button key={r.id} className={r.id === active || chats.includes(r.id) ? 'row on' : 'row'} {...press(r.id)}>
            {avatar(name(r), photo(r))}
            <span><b className="chat-name-line"><span className="chat-name-text">{name(r)}</span><Badge user={r.kind === 'dm' ? r.members.find(x => x.user_id !== me)?.profiles.username : r.link} verified={r.kind === 'dm' ? r.members.find(x => x.user_id !== me)?.profiles.verified : false} />
            </b><small dir="auto">{r.last?.body ?? tr('هنوز پیامی نیست')}</small></span>
            {r.last && <time>{time(r.last.at)}{r.unread > 0 && <em>{r.unread}</em>}</time>}
          </button>
        ))}</nav>
        <button className="fab" aria-label={tr('گفتگوی تازه')} onClick={() => setPage('contacts')}><PenLine /></button>
        </>}
        <div className="bottom">{([['chats', MessageCircle, tr('گفتگوها')], ['contacts', Users, tr('مخاطبین')], ['settings', Settings, tr('تنظیمات')], ['profile', CircleUser, tr('پروفایل')]] as const).map(([k, Icon, label]) =>
          <button key={k} className={page === k ? 'on' : ''} onClick={() => setPage(k)}><i><Icon size={22} />{k === 'chats' && rooms.some(r => r.unread) && <em>{rooms.filter(r => r.unread).length}</em>}</i>{label}</button>)}</div>
      </aside>
      {maker && <Editor kind={maker === 'edit' ? room!.kind as 'group' : maker} chat={maker === 'edit' ? room!.id : undefined} init={maker === 'edit' ? room : undefined} close={() => setMaker('')}
        done={async id => { setMaker(''); setPage('chats'); await loadRooms(); setActive(id); }} />}
      {mention && <Found viewerId={me} find={find} name={mention} close={() => setMention('')} message={u => { setPage('chats'); open([u]); }}
        enter={(id, member) => { setPage('chats'); if (member) setActive(id); else go('join', { code: id }); }} />}
      <Permissions />
      {attach && <Attach close={() => setAttach(false)} send={sendFiles} />}
      {gifOpen && <div className="veil" onClick={() => setGifOpen(false)}><div className="gif-sheet" onClick={e => e.stopPropagation()}>
        <header><b>{tr('گیف‌های من')}</b><button className="icon" aria-label={tr('بستن')} onClick={() => setGifOpen(false)}><X /></button></header>
        {gifLoading ? <p className="note">{tr('در حال بارگذاری…')}</p> : gifs.length ? <div className="gif-grid">{gifs.map(g => <div className="gif-tile" key={g.file_id}>
          <button className="gif-preview" onClick={() => { if (gifHeld.current) { gifHeld.current = false; return; } void sendSavedGif(g.file_id); }}
            onPointerDown={() => { gifHeld.current = false; clearTimeout(gifHold.current); gifHold.current = window.setTimeout(() => { gifHeld.current = true; setGifMenuId(g.file_id); }, 500); }}
            onPointerUp={() => clearTimeout(gifHold.current)} onPointerLeave={() => clearTimeout(gifHold.current)} onPointerCancel={() => clearTimeout(gifHold.current)}
            onContextMenu={e => { e.preventDefault(); clearTimeout(gifHold.current); setGifMenuId(g.file_id); }}>
            <img src={g.url} alt={g.file_name} onError={() => void gifImageError(g.file_id)} />
          </button>
          {gifMenuId === g.file_id && <div className="gif-context">
            <button onClick={() => void sendSavedGif(g.file_id)}><SendHorizontal size={17} />{tr('ارسال')}</button>
            <button className="danger" onClick={() => void deleteSavedGif(g.file_id)}><Trash2 size={17} />{tr('حذف')}</button>
          </div>}
        </div>)}</div> : <p className="note">{tr('هنوز گیفی ذخیره نکرده‌اید')}</p>}
        <button className="primary gif-add" onClick={addNewGif}>{tr('افزودن گیف جدید')}</button>
      </div></div>}
      {connectionStatus !== 'hidden' && <div className={'connection-status' + (connectionStatus === 'connected' ? ' connected' : '')} role="status"><MessageCircle size={17} />{connectionStatus === 'connected' ? tr('متصل') : connectionStatus === 'offline' ? tr('اتصال برقرار نشد') : tr('در حال اتصال…')}</div>}
      <main>
        {!room ? <p className="empty">{tr('یک گفتگو را انتخاب کنید')}</p> : <>
          <header>
            <button className="icon back" aria-label={tr('بازگشت')} onClick={() => setActive('')}><ArrowRight /></button>
            <button className="title" onClick={() => setInfo(!info)}>
              {avatar(name(room), photo(room))}
              <span><b>{name(room)}<Badge user={other?.profiles.username ?? room.link} verified={other?.profiles.verified} /></b><small>{status}</small></span>
            </button>
            {finding && <input className="pill find" autoFocus value={query} onChange={e => setQuery(e.target.value)} placeholder={tr('جستجو')} />}
            <button className="icon" aria-label={tr('جستجو')} onClick={() => { setFinding(!finding); setQuery(''); }}><Search size={21} /></button>
          </header>
          {profileTarget && <UserProfile groups={shared(profileTarget.profiles.username)} open={setActive} id={room.id}
            targetUserId={profileTarget.user_id} botUserId={profileTarget.bot ? profileTarget.user_id : undefined}
            name={profileTarget.profiles.display || profileTarget.profiles.username}
            status={profileTarget.bot ? tr('ربات') : presenceLabel({ hide:profileTarget.hide || profileTarget.i_blocked || profileTarget.blocked_me, seen:profileTarget.seen, banned:profileTarget.profiles.banned })}
            online={profileTarget.online} hide={profileTarget.hide || profileTarget.i_blocked || profileTarget.blocked_me}
            presenceMode={profileTarget.presence_mode} banner={profileTarget.banner}
            pic={avatar(profileTarget.profiles.display || profileTarget.profiles.username, profileTarget.profiles.avatar)}
            username={profileTarget.profiles.username} bio={profileTarget.profiles.bio}
            verified={profileTarget.profiles.verified} banned={profileTarget.profiles.banned} bot={profileTarget.bot}
            canManagePhotos={false} msgs={[]} blocked={profileTarget.i_blocked} viewerId={me}
            mediaUserId={profileTarget.user_id} close={() => setProfileTarget(null)} />}
          {info && (room.kind === 'group' || room.kind === 'channel' ? <Group room={room} me={me} edit={() => setMaker('edit')} profile={u => { const member = room.members.find(x => x.profiles.username === u); if (member) setProfileTarget(member); }} close={() => setInfo(false)} /> : <UserProfile groups={other ? shared(other.profiles.username) : undefined} open={setActive} id={room.id}
            targetUserId={other?.user_id} botUserId={other?.bot ? other.user_id : undefined} name={name(room)} status={status}
            online={other?.online} hide={other?.hide || other?.i_blocked || other?.blocked_me} presenceMode={other?.presence_mode} banner={other?.banner}
            pic={avatar(name(room), photo(room))} username={other?.profiles.username} bio={other?.profiles.bio}
            verified={other?.profiles.verified} banned={other?.profiles.banned} bot={other?.bot}
            canManagePhotos={false} msgs={msgs} blocked={other?.i_blocked} viewerId={me} mediaUserId={other?.user_id} close={() => setInfo(false)} />)}
          {room.pinned && <div className="pinned">
            <button onClick={() => document.getElementById('m' + room.pinned)?.scrollIntoView({ behavior: 'smooth', block: 'center' })}><Pin size={16} /><span dir="auto">{room.pinned_body}</span></button>
            {!channelReadOnly && <button aria-label={tr('برداشتن سنجاق')} onClick={() => act('pin', { id: room.pinned })}>✕</button>}
          </div>}
          {picked.length > 0 && <div className="selbar">
            <button aria-label={tr('انصراف')} onClick={() => setPicked([])}>✕</button><b>{chosen.length} {tr('انتخاب‌شده')}</b>
            <button aria-label={tr('فوروارد')} disabled={!chosen.length} onClick={() => { setFwd(chosen.map(m => m.id)); setPicked([]); setActive(''); }}><Forward /></button>
            {chosen.length > 0 && <button aria-label={tr('حذف')} onClick={removeAll}><Trash2 /></button>}
          </div>}
          <Player key={'p' + room.id} chat={room.id} />
          <div className="list" key={room.id} onClick={() => setSel('')}>
            {shown.map((m, i) => m.album && shown[i - 1]?.album === m.album ? null : (
              <div className={room.kind === 'group' ? 'line group-line' : 'line'} key={m.id} id={'m' + m.id} onClick={e => { if (e.target === e.currentTarget) { e.stopPropagation(); setPos(e.clientY); setAll(false); setSel(m.id); } }}>
                {(!i || day(shown[i - 1].created_at) !== day(m.created_at)) && <div className="day">{day(m.created_at)}</div>}
                {room.kind === 'group' && m.sender !== me && (() => { const member = room.members.find(x => x.user_id === m.sender); return member ? <button type="button" className="group-avatar-button" aria-label={tr('مشاهده پروفایل') + ' ' + (member.profiles.display || member.profiles.username)} onClick={e => { e.preventDefault(); e.stopPropagation(); setProfileTarget(member); }} onPointerDown={e => e.stopPropagation()}>{member.profiles.avatar ? <img className="group-avatar" src={member.profiles.avatar} alt="" /> : <i className="group-avatar" style={{ background: member.profiles.name_color }}>{member.profiles.username[0]?.toUpperCase()}</i>}</button> : null; })()}
                <article className={m.sender === me ? 'mine' : ''} onClick={e => { if (swiped.current) { swiped.current = false; e.stopPropagation(); return; } e.stopPropagation(); setPos(e.clientY); setAll(false); setSel(m.id); }}
                  onPointerDown={e => { e.currentTarget.setPointerCapture(e.pointerId); swipeStart.current = { x: e.clientX, y: e.clientY }; held.current = false; clearTimeout(hold.current); if (!picked.length) hold.current = window.setTimeout(() => { held.current = true; setPicked([m.id]); }, 450); }}
                  onPointerUp={e => { clearTimeout(hold.current); if (swipeStart.current) { const dx = e.clientX - swipeStart.current.x, dy = e.clientY - swipeStart.current.y; if (Math.abs(dx) > 58 && Math.abs(dx) > Math.abs(dy) * 1.25 && !picked.length) { swiped.current = true; setReply(m); setSel(''); } swipeStart.current = null; } }}
                  onPointerLeave={() => clearTimeout(hold.current)} onPointerCancel={() => { clearTimeout(hold.current); swipeStart.current = null; }}
                  onContextMenu={e => e.preventDefault()} data-picked={picked.includes(m.id) || undefined}
                  onClickCapture={e => {
                    if (!held.current && !picked.length) return;
                    e.preventDefault(); e.stopPropagation();
                    if (held.current) held.current = false;
                    else setPicked(picked.includes(m.id) ? picked.filter(x => x !== m.id) : [...picked, m.id]);
                  }}>
                  {room.kind === 'group' && m.sender !== me && (() => { const member = room.members.find(x => x.user_id === m.sender); return member ? <b className="who" style={{ color: member.profiles.name_color }} onClick={e => { e.stopPropagation(); setProfileTarget(member); }}>
                    {member.profiles.display || member.profiles.username}<Badge user={member.profiles.username} verified={member.profiles.verified} />{member.custom_title && <small className="who-title">{member.custom_title}</small>}
                  </b> : null; })()}
                  {m.forwarded && <b>{tr('فوروارد از')} {m.forwarded}</b>}
                  {m.reply_to && (() => { const replied = msgs.find(x => x.id === m.reply_to); const sender = replied ? room.members.find(x => x.user_id === replied.sender)?.profiles : null; return <blockquote className="message-reply" dir="auto"><b>{sender?.display || sender?.username || tr('پیام قدیمی‌تر')}</b><span>{replied ? (replied.file_name || replied.body).slice(0, 100) : tr('پیام قدیمی‌تر')}</span></blockquote>; })()}
                  {m.file_id && <div className={m.album ? 'album' : ''}>{(m.album ? shown.filter(x => x.album === m.album) : [m]).map(x => <Attachment key={x.id} id={x.id} name={x.file_name ?? 'file'} size={x.size} duration={x.duration} />)}</div>}
                  {(!m.file_id || m.body !== m.file_name) && <p dir="auto"><Rich text={m.body} onMention={setMention} /></p>}
                  {m.buttons && <div className="inline">{m.buttons.map((row, i) => <div key={i}>{row.map(([label, action]) =>
                    <button key={action} onClick={e => { e.stopPropagation(); act('botAction', { id: m.id, action }); }}>{label}</button>)}</div>)}</div>}
                  <small className={room.kind === 'channel' ? 'message-meta channel-meta' : 'message-meta'}>{m.edited_at && tr('ویرایش‌شده') + ' '}{time(m.created_at)}{m.sender === me && room.kind !== 'saved' && (room.members.some(x => x.user_id !== me && new Date(x.read_at) >= new Date(m.created_at)) ? ' ✓✓' : ' ✓')}{room.kind === 'channel' && <span className="channel-views"><Eye size={13} />{m.view_count || 0}</span>}</small>
                  {Object.entries(Object.values(m.reactions).reduce((counts: Record<string, number>, emoji: string) => { counts[emoji] = (counts[emoji] || 0) + 1; return counts; }, {})).map(([emoji, count]) => <span className="re" key={emoji}>{emoji}{count > 1 ? ' ' + count : ''}</span>)}
                </article>
                
              </div>
            ))}
            {pending && <article className="mine"><div className="audiocard" dir="ltr">
              <button className="spin" aria-label="cancel" onClick={() => { cancel.current = true; aborter.current?.abort(); }}>✕</button>
              <div><b>{pending.name}</b><small>{Math.floor(pending.sent / pending.size * 100)}% · {mb(pending.sent)} / {mb(pending.size)} · {mb(pending.speed)}/s</small><progress value={pending.sent} max={pending.size || 1} /></div>
            </div></article>}
            <div ref={end} />
          </div>
          {(m => m && (
            <div className="veil" onClick={() => setSel('')}>
              <div className={m.sender === me ? 'sheet mine' : 'sheet'} style={{ top: Math.max(70, Math.min(pos - 60, window.innerHeight - 430)) }}>
                <div className={all ? 'reacts all' : 'reacts'} onClick={e => e.stopPropagation()}>
                  {(all ? emojis : emojis.slice(0, 5)).map(x => <button key={x} onClick={() => { act('react', { id: m.id, emoji: x }); setSel(''); }}>{x}</button>)}
                  <button aria-label="more" onClick={() => setAll(!all)}>{all ? <ChevronUp /> : <ChevronDown />}</button>
                </div>
                <div className="menu">
                  {m.sender === me && room.kind !== 'saved' && <p><CheckCheck size={18} />{room.members.some(x => x.user_id !== me && new Date(x.read_at) >= new Date(m.created_at)) ? tr('خوانده شد') : tr('ارسال شد')}</p>}
                  {!channelReadOnly && <button onClick={() => { setReply(m); setSel(''); }}><Reply />{tr('پاسخ')}</button>}
                  {m.file_id && /\.gif$/i.test(m.file_name || '') && <button onClick={() => call<{added:boolean}>('saveGif', { id: m.id }).then(r => { setError(tr(r.added ? 'گیف به فهرست اضافه شد' : 'این گیف از قبل ذخیره شده')); setSel(''); }, fail)}><span className="fx-pill">FX</span>{tr('افزودن گیف')}</button>}
                  <button onClick={() => copy(m.body)}><Copy />{tr('کپی')}</button>
                  {m.sender === me && !m.file_id && !m.forwarded && <button onClick={() => { setEditing(m.id); setText(m.body); }}><Pencil />{tr('ویرایش')}</button>}
                  <button onClick={() => { setFwd([m.id]); setActive(''); }}><Forward />{tr('فوروارد')}</button>
                  {!channelReadOnly && (room.kind !== 'group' || owner) && <button onClick={() => act('pin', { id: m.id })}><Pin />{room.pinned === m.id ? tr('برداشتن سنجاق') : tr('سنجاق')}</button>}
                  {!room.members.some(x => x.bot && x.user_id === m.sender) && <button onClick={() => askDelete(tr('این پیام حذف شود؟'), m.sender === me || owner ? tr('برای بقیه هم حذف شود') : undefined).then(r => r !== null && remove(m, r === 'all'))}><Trash2 />{tr('حذف')}</button>}
                </div>
              </div>
            </div>
          ))(msgs.find(x => x.id === sel))}
          {channelReadOnly ? <p className="note">{tr('ارسال پیام برای شما بسته است')}</p>
            : room.kind === 'dm' && blockState?.iBlocked
              ? <div className="blocked-composer"><span>{tr('این کاربر را مسدود کرده‌ای')}</span><button className="primary" onClick={() => call('block', { user:other?.profiles.username, on:false }).then(() => loadRooms(), e => fail(e as Error))}>{tr('رفع مسدودی')}</button></div>
            : room.kind === 'dm' && blockState?.blockedMe
              ? <p className="blocked-composer">{tr('مسدود شده‌اید از طرف کاربر')}</p>
            : room.kind === 'dm' && !blockState
              ? <p className="blocked-composer">{tr('در حال بررسی دسترسی…')}</p>
            : <>
            {(reply || editing) && <button className="replybar" onClick={() => { setReply(null); if (editing) { setEditing(''); setText(''); } }}>
              {editing ? tr('ویرایش پیام') : (tr('پاسخ به:') + ' ' + reply!.body.slice(0, 50))} ✕</button>}
            <form className="send" onSubmit={send}>
              <button type="button" className="icon" aria-label={tr('پیوست')} disabled={busy || sending} onClick={() => setAttach(true)}>{busy ? '…' : <Paperclip size={21} />}</button>
              <button type="button" className="icon gif-picker-button" aria-label={tr('گیف‌های من')} disabled={sending} onClick={openGifPicker}><span className="gif-pill">GIF</span></button>
              {other?.bot && <button type="button" className="icon kbbtn" aria-label="keyboard" onClick={() => setKb(!kb)}><ArrowUp size={18} /></button>}
              <input className="pill" value={text} disabled={sending} onChange={e => { setText(e.target.value); if (Date.now() - typed.current > 1500) { typed.current = Date.now(); call('typing', { chat: active }).catch(() => {}); } }} maxLength={4000} placeholder={tr('پیام')} dir="auto" />
              {text.trim() || editing ? <button className="go ready" disabled={sending} aria-label={tr('ارسال')}>{sending ? '…' : editing ? <Check /> : <SendHorizontal />}</button>
                : <button type="button" className={rec ? 'go ready rec' : 'go ready'} aria-label={tr('پیام صوتی')} onClick={record}>{rec ? <Square /> : <Mic />}</button>}
            </form>
            {other?.bot && kb && <div className="keyboard"><button onClick={() => { act('send', { chat: room.id, body: '/start' }); setKb(false); }}>/start</button></div>}
          </>}
        </>}
      </main>
    </div>
  );
}

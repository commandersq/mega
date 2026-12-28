import '@fontsource/vazirmatn/600.css';
import '@fontsource/vazirmatn/800.css';
import '@fontsource/nunito/600.css';
import '@fontsource/nunito/800.css';
import { tr, lang } from './i18n';
import { useEffect, useState, FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { socket } from './api';
import { rememberUser, rememberedUser } from './storage';
import { Dialog } from './dialog';
import Chat from './Chat';
import './styles.css';

type InstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
};

function InstallApp() {
  const [deferred, setDeferred] = useState<InstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(() =>
    window.matchMedia('(display-mode: standalone)').matches
  );

  useEffect(() => {
    const onPrompt = (event: Event) => {
      event.preventDefault();
      setDeferred(event as InstallPromptEvent);
    };
    const onInstalled = () => {
      setInstalled(true);
      setDeferred(null);
    };
    window.addEventListener('beforeinstallprompt', onPrompt);
    window.addEventListener('appinstalled', onInstalled);
    return () => {
      window.removeEventListener('beforeinstallprompt', onPrompt);
      window.removeEventListener('appinstalled', onInstalled);
    };
  }, []);

  if (installed || !deferred) return null;

  return (
    <button
      type="button"
      onClick={async () => {
        const prompt = deferred;
        setDeferred(null);
        await prompt.prompt();
        await prompt.userChoice;
      }}
      style={{
        position: 'fixed',
        top: 'max(12px, env(safe-area-inset-top))',
        left: 12,
        zIndex: 60,
        padding: '10px 16px',
        borderRadius: 24,
        color: '#111',
        background: '#fff',
        boxShadow: '0 6px 24px #0007',
        fontWeight: 800
      }}
    >
      دانلود و نصب پیام
    </button>
  );
}

function Auth() {
  const [signup, setSignup] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const user = String(f.get('user')).trim().toLowerCase();
    const password = String(f.get('pass'));
    if (!/^[a-z0-9_]{3,24}$/.test(user)) return setError(tr('نام کاربری: ۳ تا ۲۴ حرف انگلیسی، عدد یا _'));
    if (password.length < 8) return setError(tr('رمز عبور دست‌کم ۸ نویسه باشد'));
    if (signup && password !== f.get('again')) return setError(tr('تکرار رمز یکسان نیست'));
    setBusy(true); setError('');
    try {
      const res = await fetch('/api/auth', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: user, password, signup }) });
      const data = await res.json();
      if (data.error) setError(data.error);
      else { localStorage.setItem('dg', data.token); socket.connect(); }
    } catch { setError(tr('سرور در دسترس نیست')); }
    setBusy(false);
  }
  return (
    <form className="auth" onSubmit={submit}>
      <h1>پیام</h1>
      <input name="user" placeholder={tr('نام کاربری')} autoComplete="username" dir="ltr" />
      <input name="pass" type="password" placeholder={tr('رمز عبور')} dir="ltr" />
      {signup && <input name="again" type="password" placeholder={tr('تکرار رمز عبور')} dir="ltr" />}
      {error && <p role="alert">{tr(error)}</p>}
      <button className="primary" disabled={busy}>{busy ? tr('کمی صبر کنید…') : signup ? tr('ساخت حساب') : tr('ورود')}</button>
      <button type="button" onClick={() => { setSignup(!signup); setError(''); }}>
        {signup ? tr('حساب دارم، ورود') : tr('ساخت حساب تازه')}
      </button>
    </form>
  );
}

declare global {
  interface Window { __PAYAM_SPLASH_STARTED__?: number }
}

function App() {
  const [me, setMe] = useState('');
  const [checkingSession, setCheckingSession] = useState(() => !!localStorage.getItem('dg'));
  useEffect(() => {
    socket.on('me', (id: string) => { rememberUser(id); setMe(id); setCheckingSession(false); });
    socket.on('disconnect', reason => { if (reason === 'io server disconnect') socket.connect(); });
    socket.on('connect_error', e => {
      if (e.message === 'unauthorized') { localStorage.removeItem('dg'); localStorage.removeItem('payam:last-user'); setMe(''); }
      else if (localStorage.getItem('dg') && rememberedUser()) setMe(rememberedUser());
      setCheckingSession(false);
    });
    if (localStorage.getItem('dg')) socket.connect();
    return () => { socket.off(); };
  }, []);
  useEffect(() => {
    const splash = document.getElementById('payam-splash');
    if (!splash) return;
    const started = window.__PAYAM_SPLASH_STARTED__ || Date.now();
    const remaining = Math.max(0, 1150 - (Date.now() - started));
    const timer = window.setTimeout(() => {
      splash.classList.add('hide');
      window.setTimeout(() => splash.remove(), 320);
    }, remaining);
    return () => window.clearTimeout(timer);
  }, []);
  if (me) return <Chat key={me} me={me} />;
  if (checkingSession) return <div className="payam-startup"><b>پیام</b><span>در حال آماده‌سازی گفتگوها…</span></div>;
  return <Auth />;
}
navigator.serviceWorker?.register('/sw.js').catch(() => {});\nif (navigator.storage?.persist) navigator.storage.persist().catch(() => false);
createRoot(document.getElementById('root')!).render(<><App /><InstallApp /><Dialog /></>);

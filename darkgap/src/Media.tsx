import { useEffect, useMemo, useState } from 'react';
import { Image, File as FileIcon, Music, Send, X } from 'lucide-react';
import { tr } from './i18n';

export function Attach({ close, send }: { close: () => void; send: (f: File[], caption: string) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [caption, setCaption] = useState('');
  const urls = useMemo(() => files.map(f => f.type.startsWith('image') || f.type.startsWith('video') ? URL.createObjectURL(f) : ''), [files]);
  useEffect(() => () => urls.forEach(u => u && URL.revokeObjectURL(u)), [urls]);
  const pick = (icon: JSX.Element, color: string, label: string, accept?: string) =>
    <label><i style={{ background: color }}>{icon}</i>{label}<input type="file" hidden multiple accept={accept} onChange={e => { setFiles([...files, ...Array.from(e.target.files ?? [])]); e.target.value = ''; }} /></label>;
  return (
    <div className="veil" onClick={close}><div className="attachsheet" onClick={e => e.stopPropagation()}>
      {files.length > 0 && <div className="previews">{files.map((f, i) => <button key={i} onClick={() => setFiles(files.filter((_, x) => x !== i))}>
        {f.type.startsWith('image') ? <img src={urls[i]} alt={f.name} /> : f.type.startsWith('video') ? <video src={urls[i]} /> : <span>{f.name}</span>}<X size={16} /></button>)}</div>}
      <div className="kinds">
        {pick(<Image />, '#e8447a', tr('گالری'), 'image/*,video/*')}
        {pick(<FileIcon />, '#f5a524', tr('فایل'))}
        {pick(<Music />, '#3b9cf2', tr('موسیقی'), 'audio/*')}
      </div>
      {files.length > 0 && <form className="send" onSubmit={e => { e.preventDefault(); send(files, caption.trim()); close(); }}>
        <input className="pill" value={caption} onChange={e => setCaption(e.target.value)} placeholder={tr('توضیح')} maxLength={4000} dir="auto" />
        <button className="go ready" aria-label={tr('ارسال')}><Send /><em>{files.length}</em></button>
      </form>}
    </div></div>
  );
}

export function Permissions() {
  const [show, setShow] = useState(!localStorage.getItem('asked'));
  if (!show) return null;
  const done = () => { localStorage.setItem('asked', '1'); setShow(false); };
  async function allow() {
    try { await Notification.requestPermission(); } catch {}
    try { (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach(t => t.stop()); } catch {}
    done();
  }
  return (
    <div className="modal"><form onSubmit={e => { e.preventDefault(); allow(); }}>
      <b>{tr('اجازه‌ی اعلان و میکروفون')}</b>
      <p>{tr('برای اعلان پیام و ضبط ویس. عکس و فایل فقط وقتی خودتان انتخاب کنید در دسترس برنامه قرار می‌گیرد.')}</p>
      <div><button type="button" onClick={done}>{tr('بعداً')}</button><button className="primary">{tr('اجازه می‌دهم')}</button></div>
    </form></div>
  );
}

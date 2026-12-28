import { AudioCard } from './Audio';
import { tr } from './i18n';
import { useEffect, useState } from 'react';
import { call } from './api';
import { Download, File as FileIcon, X } from 'lucide-react';

type Props = { id: string; name: string; size?: number | null; duration?: number | null };
const mediaLinkCache = new Map<string, { url: string; until: number }>();
const getMediaLink = async (id: string) => {
  const cached = mediaLinkCache.get(id);
  if (cached && cached.until > Date.now()) return cached.url;
  const url = await call<string>('link', { id });
  mediaLinkCache.set(id, { url, until: Date.now() + 5 * 3600_000 });
  return url;
};
const bytes = (n?: number | null) => !n ? '' : n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`;
export default function Attachment(p: Props) {
  return /\.(mp3|m4a|ogg|wav|weba|aac|flac)$/i.test(p.name) ? <AudioCard {...p} /> : <Media {...p} />;
}
function Media({ id, name, size }: Props) {
  const [url, setUrl] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [retried, setRetried] = useState(false);
  const [broken, setBroken] = useState(false);
  const gif = /\.gif$/i.test(name);
  const [go, setGo] = useState(gif || !localStorage.getItem('manual'));
  const image = /\.(png|jpe?g|gif|webp)$/i.test(name);
  const video = /\.(mp4|webm|mov|m4v)$/i.test(name);
  useEffect(() => { if (go) getMediaLink(id).then(setUrl, () => {}); }, [id, go]);
  if (!url || broken) return gif ? <button className="media-loading" aria-label={name} onClick={() => { setBroken(false); setRetried(false); mediaLinkCache.delete(id); getMediaLink(id).then(setUrl).catch(() => setBroken(true)); }}><span className="media-loading-shimmer" />{broken ? 'GIF · برای بارگذاری دوباره بزنید' : null}</button>
    : <button className="media-load" onClick={() => setGo(true)}>{name} · {tr('برای بارگذاری بزنید')}</button>;
  return (
    <div className="media-attachment">
      {image && <div className="media-visual">
        <img src={url} alt={name} loading="lazy" onError={() => {
          if (!retried) { setRetried(true); mediaLinkCache.delete(id); getMediaLink(id).then(setUrl).catch(() => setBroken(true)); }
          else setBroken(true);
        }} onClick={() => setExpanded(true)} />
        {/\.gif$/i.test(name) && <span className="media-kind">GIF</span>}
        <a className="media-download" href={url + '?dl=1'} download={name} aria-label={tr('دانلود')} title={tr('دانلود')}><Download size={18} /></a>
      </div>}
      {video && <div className="media-visual">
        <video src={url} controls preload="metadata" />
        <a className="media-download" href={url + '?dl=1'} download={name} aria-label={tr('دانلود')} title={tr('دانلود')}><Download size={18} /></a>
      </div>}
      {!image && !video && <div className="file-attachment">
        <span className="file-attachment-icon"><FileIcon size={24} /></span>
        <span className="file-attachment-info"><b dir="auto">{name}</b><small>{bytes(size)}</small></span>
        <a className="file-download" href={url + '?dl=1'} download={name} aria-label={tr('دانلود')} title={tr('دانلود')}><Download size={19} /></a>
      </div>}
      {expanded && <div className="viewer" onClick={() => setExpanded(false)}>
        <div><b>{name}</b><button onClick={e => { e.stopPropagation(); setExpanded(false); }}><X /></button></div>
        <section><img src={url} alt={name} /></section>
        <a href={url + '?dl=1'} download={name} onClick={e => e.stopPropagation()}><Download size={18} /> {tr('دانلود')}</a>
      </div>}
    </div>
  );
}

import { AudioCard } from './Audio';
import { tr, lang } from './i18n';
import { useEffect, useState } from 'react';
import { call } from './api';

type Props = { id: string; name: string; size?: number | null; duration?: number | null };
export default function Attachment(p: Props) {
  return /\.(mp3|m4a|ogg|wav|weba|aac|flac)$/i.test(p.name) ? <AudioCard {...p} /> : <Media {...p} />;
}
function Media({ id, name }: Props) {
  const [url, setUrl] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [go, setGo] = useState(!localStorage.getItem('manual'));
  useEffect(() => { if (go) call<string>('link', { id }).then(setUrl, () => {}); }, [id, go]);
  if (!url) return <p onClick={() => setGo(true)}>{go ? name : `${tr('دانلود')} ${name}`}</p>;
  return (
    <div>
      {/\.(png|jpe?g|gif|webp)$/i.test(name) && <img src={url} alt={name} loading="lazy" onClick={e => { if (/\.gif$/i.test(name)) { e.stopPropagation(); setExpanded(true); } }} style={/\.gif$/i.test(name) ? { cursor: 'zoom-in' } : undefined} />}
      {/\.(mp4|webm)$/i.test(name) && <video src={url} controls preload="metadata" />}
      {expanded && <div className="viewer" onClick={() => setExpanded(false)}><div><b>{name}</b><button onClick={() => setExpanded(false)}>✕</button></div><section><img src={url} alt={name} /></section></div>}
      <a href={url + '?dl=1'} download={name}>{tr('دریافت')} {name}</a>
    </div>
  );
}

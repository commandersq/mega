import { useEffect, useRef, useState } from 'react';
import { Play, Pause, SkipBack, SkipForward, Repeat, Shuffle, ListMusic, X, Music, Rewind, FastForward } from 'lucide-react';
import { call } from './api';

export const mb = (n?: number | null) => n == null ? '' : n >= 1073741824 ? (n / 1073741824).toFixed(2) + ' GB' : (n / 1048576).toFixed(1) + ' MB';
export const clock = (s: number) => Number.isFinite(s) ? `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}` : '00:00';
type State = { id: string; on: boolean; t: number; d: number };
let now: State = { id: '', on: false, t: 0, d: 0 };
const emit = (name: string, detail: unknown) => window.dispatchEvent(new CustomEvent(name, { detail }));

export function AudioCard({ id, name, size, duration }: { id: string; name: string; size?: number | null; duration?: number | null }) {
  const [s, setS] = useState(now);
  useEffect(() => { const f = () => setS(now); window.addEventListener('dg-state', f); return () => window.removeEventListener('dg-state', f); }, []);
  const mine = s.id === id;
  return (
    <div className="audiocard" dir="ltr" onClick={e => e.stopPropagation()}>
      <button aria-label="play" onClick={() => emit('dg-play', id)}>{mine && s.on ? <Pause /> : <Play />}</button>
      <div><b>{name.replace(/\.\w+$/, '')}</b>
        {mine ? <><input type="range" min={0} max={s.d || 1} step="0.1" value={s.t} onChange={e => emit('dg-seek', +e.target.value)} /><small>{clock(s.t)} / {clock(s.d)}</small></>
          : <small>{duration ? clock(duration) + ' - ' : ''}{mb(size)}</small>}</div>
    </div>
  );
}

type Track = { id: string; file_name: string };
export function Player({ chat }: { chat: string }) {
  const [list, setList] = useState<Track[]>([]);
  const [s, setS] = useState<State>({ id: '', on: false, t: 0, d: 0 });
  const [url, setUrl] = useState('');
  const [sheet, setSheet] = useState(false);
  const [playlist, setPlaylist] = useState(false);
  const [loop, setLoop] = useState(false);
  const [mix, setMix] = useState(false);
  const [rate, setRate] = useState(1);
  const ref = useRef<HTMLAudioElement>(null);
  const id = s.id, a = () => ref.current!;
  const select = (next: string) => setS({ id: next, on: false, t: 0, d: 0 });
  useEffect(() => { now = s; emit('dg-state', null); }, [s]);
  useEffect(() => () => { now = { id: '', on: false, t: 0, d: 0 }; }, []);
  useEffect(() => {
    const play = (e: Event) => {
      const next = (e as CustomEvent<string>).detail;
      if (next === now.id) { if (a().paused) a().play(); else a().pause(); return; }
      select(next); call<Track[]>('tracks', { chat }).then(setList, () => {});
    };
    const seek = (e: Event) => { a().currentTime = (e as CustomEvent<number>).detail; };
    window.addEventListener('dg-play', play); window.addEventListener('dg-seek', seek);
    return () => { window.removeEventListener('dg-play', play); window.removeEventListener('dg-seek', seek); };
  }, [chat]);
  useEffect(() => {
    if (!id) return;
    let alive = true;
    call<string>('link', { id }).then(u => { if (alive) setUrl(u); }, () => {});
    return () => { alive = false; setUrl(''); };
  }, [id]);
  const i = list.findIndex(t => t.id === id);
  const step = (d: number) => {
    if (!list.length) return;
    const n = mix && list.length > 1 ? (i + 1 + Math.floor(Math.random() * (list.length - 1))) % list.length : (i + d + list.length) % list.length;
    select(list[n].id);
  };
  const title = list[i]?.file_name.replace(/\.\w+$/, '') ?? '…';
  const toggle = () => a().paused ? a().play() : a().pause();
  return (
    <>
      <audio ref={ref} src={url || undefined} autoPlay loop={loop}
        onLoadedMetadata={() => { a().playbackRate = rate; }}
        onPlay={() => setS(x => ({ ...x, on: true }))} onPause={() => setS(x => ({ ...x, on: false }))}
        onTimeUpdate={() => setS(x => ({ ...x, t: a().currentTime, d: a().duration || 0 }))}
        onEnded={() => (mix || i < list.length - 1) && step(1)} />
      {id && <div className="player" dir="ltr">
        <button aria-label="close" onClick={() => { select(''); setSheet(false); }}><X /></button>
        <button className="speed" onClick={() => { const r = rate === 1 ? 1.5 : rate === 1.5 ? 2 : 1; setRate(r); a().playbackRate = r; }}>{rate}X</button>
        <button className="title" onClick={() => setSheet(true)}><span>{title}</span></button>
        <button aria-label="play" onClick={toggle}>{s.on ? <Pause /> : <Play />}</button>
      </div>}
      {id && sheet && <div className="veil" onClick={() => setSheet(false)}><div className="bigplayer" dir="ltr" onClick={e => e.stopPropagation()}>
        <div className="track"><i><Music /></i><b>{title}</b></div>
        <input type="range" min={0} max={s.d || 1} step="0.1" value={s.t} onChange={e => { a().currentTime = +e.target.value; }} />
        <div><small>{clock(s.t)}</small><small>{clock(s.d)}</small></div>
        <div>
          <button aria-label="shuffle" className={mix ? 'active' : ''} onClick={() => setMix(!mix)}><Shuffle /></button>
          <button aria-label="previous" onClick={() => step(-1)}><SkipBack /></button>
          <button aria-label="back 10s" onClick={() => { a().currentTime -= 10; }}><Rewind /></button>
          <button aria-label="play" onClick={toggle}>{s.on ? <Pause size={32} /> : <Play size={32} />}</button>
          <button aria-label="forward 10s" onClick={() => { a().currentTime += 10; }}><FastForward /></button>
          <button aria-label="next" onClick={() => step(1)}><SkipForward /></button>
          <button aria-label="repeat" className={loop ? 'active' : ''} onClick={() => setLoop(!loop)}><Repeat /></button>
        </div>
        <button onClick={() => setPlaylist(!playlist)}><ListMusic size={18} /> Playlist ({list.length})</button>
        {playlist && <ul>{list.map(t => <li key={t.id}><button className={t.id === id ? 'active' : ''} onClick={() => select(t.id)}>{t.file_name}</button></li>)}</ul>}
      </div></div>}
    </>
  );
}

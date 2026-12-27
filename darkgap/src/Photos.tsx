import { useEffect, useState } from 'react';
import { X, Trash2 } from 'lucide-react';
import { call } from './api';

export default function Photos({ owner, mine, close }: { owner: string; mine?: boolean; close: () => void }) {
  const [list, setList] = useState<{ id: string; data: string }[]>([]);
  const [i, setI] = useState(0);
  const load = () => call<{ id: string; data: string }[]>('photos', { owner }).then(x => { setList(x); if (!x.length) close(); }, close);
  useEffect(() => { load(); }, [owner]);
  return (
    <div className="viewer" dir="ltr">
      <div><button aria-label="close" onClick={close}><X /></button><b>{list.length ? i + 1 : 0} / {list.length}</b>
        {mine ? <button aria-label="delete" onClick={() => list[i] && call('delPhoto', { id: list[i].id }).then(() => { setI(0); load(); })}><Trash2 /></button> : <span />}</div>
      <section onScroll={e => setI(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))}>{list.map(p => <img key={p.id} src={p.data} alt="" />)}</section>
    </div>
  );
}

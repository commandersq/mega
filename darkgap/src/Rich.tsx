import { Badge } from './Badge';
const pattern = /((?<![\w@./])@[A-Za-z0-9_]{3,32}|(?<![\w@.])(?:https?:\/\/[^\s<>"']+|www\.[^\s<>"']+|(?:[a-z0-9-]+\.)+(?:com|net|org|ir|io|me|dev|app|co|info|xyz|ai|de|uk|ru|tv|gg|edu|gov)(?![a-z0-9.-]*[a-z0-9])(?:\/[^\s<>"']*)?))/gi;

export default function Rich({ text, onMention }: { text: string; onMention: (id: string) => void }) {
  return <>{text.split(pattern).map((part, i) => {
    if (i % 2 === 0) return part;
    if (part.startsWith('@')) return <span key={i} className="link" role="button" onClick={e => { e.stopPropagation(); onMention(part.slice(1)); }}>{part}<Badge user={part.slice(1)} /></span>;
    const clean = part.replace(/[.,!?;:)\]،؛؟]+$/, '');
    const href = /^https?:\/\//i.test(clean) ? clean : 'https://' + clean;
    return <span key={i}><a className="link" href={href} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()}>{clean}</a>{part.slice(clean.length)}</span>;
  })}</>;
}

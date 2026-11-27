import { Fragment, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import type { AskCard } from '../api/types';

/** **bold** and *italic* inside one line. Everything else stays plain text (React escapes it), so a reply can never
 *  inject markup. */
function inline(line: string): ReactNode[] {
  // **bold**, then *italic* (single stars hugging a word, so "2 * 3" stays as typed).
  return line.split(/(\*\*[^*]+\*\*|\*(?=\S)[^*]+?(?<=\S)\*)/g).filter(Boolean).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <b key={i}>{part.slice(2, -2)}</b>;
    if (/^\*\S(.*\S)?\*$/.test(part)) return <em key={i}>{part.slice(1, -1)}</em>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** Tally's reply with light formatting: paragraphs, "- " bullet lists and **bold**. */
export function RichText({ text }: { text: string }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line) { blocks.push({ list: false, lines: [] }); continue; }
    const bullet = /^([-•*]|\d+[.)])\s+/.exec(line);
    const body = bullet ? line.slice(bullet[0].length) : line.replace(/^#+\s*/, '');
    const last = blocks[blocks.length - 1];
    if (last && last.list === !!bullet && last.lines.length) last.lines.push(body);
    else blocks.push({ list: !!bullet, lines: [body] });
  }
  return (
    <div className="rich">
      {blocks.filter((b) => b.lines.length).map((b, i) => b.list
        ? <ul key={i}>{b.lines.map((l, j) => <li key={j}>{inline(l)}</li>)}</ul>
        : <p key={i}>{b.lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l)}</Fragment>)}</p>)}
    </div>
  );
}

/** Live stat cards under a reply: a big number, bars or a short list. Tap one to open that screen. */
export function AskCards({ cards, onOpen }: { cards: AskCard[]; onOpen?: () => void }) {
  return (
    <div className="ask-cards">
      {cards.map((c, i) => {
        const max = Math.max(...c.rows.map((r) => r.value), 0) || 1;
        const body = (
          <>
            <div className="ask-card-head">
              <span className="tiny muted">{c.title}</span>
              {c.link && <ChevronRight size={14} className="muted" aria-hidden />}
            </div>
            {c.value && <div className="ask-card-value">{c.value}</div>}
            {c.note && <div className="tiny muted">{c.note}</div>}
            {c.rows.length > 0 && (
              <ul className={`ask-card-rows ${c.kind}`}>
                {c.rows.map((r, j) => (
                  <li key={j} className={r.tag ? `tag-${r.tag}` : undefined}>
                    <div className="row" style={{ gap: 8 }}>
                      <span className="grow ellipsis">{r.label}{r.tag === 'protected' && <span className="tiny muted"> · protected</span>}</span>
                      <span className="num">{r.amount}</span>
                    </div>
                    {c.kind === 'bars' && <div className="ask-bar" aria-hidden><i style={{ width: `${Math.max(2, (r.value / max) * 100)}%` }} /></div>}
                  </li>
                ))}
              </ul>
            )}
          </>
        );
        return c.link
          ? <Link key={i} to={c.link} className="ask-card" onClick={onOpen} aria-label={`${c.title}: open`}>{body}</Link>
          : <div key={i} className="ask-card">{body}</div>;
      })}
    </div>
  );
}

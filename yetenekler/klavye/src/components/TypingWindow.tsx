import { useMemo } from 'react';

interface Props {
  text: string;
  cursor: number;
  wrongFlash: boolean;
}

export default function TypingWindow({ text, cursor, wrongFlash }: Props) {
  const { visible, offset } = useMemo(() => {
    const words: { w: string; start: number }[] = [];
    let s = 0;
    for (const w of text.split(' ')) {
      words.push({ w, start: s });
      s += w.length + 1;
    }
    let ci = words.findIndex(({ w, start }) => cursor >= start && cursor <= start + w.length);
    if (ci < 0) ci = words.length - 1;
    const from = Math.max(0, ci - 1);
    const slice = words.slice(from, from + 9);
    const startIdx = slice.length ? slice[0].start : 0;
    const endIdx = slice.length ? slice[slice.length - 1].start + slice[slice.length - 1].w.length : 0;
    return { visible: text.slice(startIdx, endIdx), offset: startIdx };
  }, [text, cursor]);

  return (
    <div className="sketch bg-card paper-lines px-4 py-3 sm:px-6 sm:py-4 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
      <p className="font-body text-lg leading-9 sm:text-2xl sm:leading-10" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
        {visible.split('').map((ch, i) => {
          const idx = offset + i;
          const done = idx < cursor;
          const current = idx === cursor;
          return (
            <span key={idx} className={current ? `typing-current ${wrongFlash ? 'typing-wrong' : ''}` : done ? 'text-ink/85 bg-leaf/25 rounded-sm' : 'text-ink/45'}>{ch}</span>
          );
        })}
        {cursor >= text.length && <span className="typing-current">✓</span>}
      </p>
    </div>
  );
}

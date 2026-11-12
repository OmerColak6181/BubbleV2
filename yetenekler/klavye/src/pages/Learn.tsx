import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { GraduationCap, LoaderCircle, CircleCheck, Hand, ChevronRight, ChevronLeft, RotateCcw, Swords } from 'lucide-react';
import { useApp } from '../context/AppContext';
import VirtualKeyboard from '../components/VirtualKeyboard';
import DesktopNotice from '../components/DesktopNotice';
import { FINGER_COLORS, getCharForCode, getFingerForChar, trLower } from '../lib/keyboardLayouts';
import { fetchLessons, calcAccuracy, calcWpm, type Lesson } from '../lib/api';
import { getLessonDone, setLessonDone } from '../lib/progress';
import { sfx } from '../lib/sound';

export default function Learn() {
  const { layout } = useApp();
  const [lessons, setLessons] = useState<Lesson[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [rowIdx, setRowIdx] = useState(0);
  const [cursor, setCursor] = useState(0);
  const [correct, setCorrect] = useState(0);
  const [wrong, setWrong] = useState(0);
  const [startTs, setStartTs] = useState<number | null>(null);
  const [done, setDone] = useState<Record<string, boolean>>({});
  const [showDone, setShowDone] = useState(false);
  const [lastCode, setLastCode] = useState<string | null>(null);
  const [wrongFlash, setWrongFlash] = useState(false);

  useEffect(() => {
    setLoading(true); setError(null);
    fetchLessons(layout)
      .then((d) => { setLessons(d); setActive(0); setRowIdx(0); setCursor(0); setCorrect(0); setWrong(0); setStartTs(null); setShowDone(false); })
      .catch((e) => setError(e instanceof Error ? e.message : 'Dersler yüklenemedi'))
      .finally(() => setLoading(false));
    setDone(getLessonDone());
  }, [layout]);

  const lesson = lessons[active];
  const rows = useMemo(() => lesson?.rows ?? [], [lesson]);
  const currentRow = rows[rowIdx] ?? '';
  const nextChar = currentRow[cursor] ?? null;
  const lessonKey = (l: Lesson) => `${l.layout}-${l.lesson_order}`;

  useEffect(() => {
    if (!lesson || loading) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (['Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Tab', 'Escape'].includes(e.key)) return;
      e.preventDefault();
      const ch = getCharForCode(e.code, layout, e.shiftKey);
      if (ch === null) return;
      setLastCode(e.code);
      window.setTimeout(() => setLastCode((c) => (c === e.code ? null : c)), 130);
      if (!startTs) setStartTs(Date.now());
      const expected = currentRow[cursor];
      if (expected === undefined) return;
      const match = e.code === 'Space' ? expected === ' ' : trLower(ch) === trLower(expected);
      if (match) {
        sfx.key();
        const nc = cursor + 1;
        setCursor(nc);
        setCorrect((c) => c + 1);
        if (nc >= currentRow.length) {
          if (rowIdx + 1 < rows.length) {
            window.setTimeout(() => { setRowIdx((r) => r + 1); setCursor(0); }, 250);
          } else {
            const key = lessonKey(lesson);
            setLessonDone(key);
            setDone((d) => ({ ...d, [key]: true }));
            setShowDone(true);
            sfx.win();
          }
        }
      } else {
        sfx.error();
        setWrong((w) => w + 1);
        setWrongFlash(true);
        window.setTimeout(() => setWrongFlash(false), 220);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const pickLesson = (i: number) => {
    setActive(i); setRowIdx(0); setCursor(0); setCorrect(0); setWrong(0); setStartTs(null); setShowDone(false); sfx.click();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };
  const restart = () => { setRowIdx(0); setCursor(0); setCorrect(0); setWrong(0); setStartTs(null); setShowDone(false); sfx.click(); };

  const fingerColorForKey = (key: string): string => {
    if (key === 'BOŞLUK' || key === ' ') return FINGER_COLORS.thumb;
    return FINGER_COLORS[getFingerForChar(key, layout)];
  };

  const elapsed = startTs ? Date.now() - startTs : 0;
  const doneCount = Object.keys(done).filter((k) => k.startsWith(`${layout}-`)).length;

  return (
    <div className="mx-auto max-w-6xl px-3 py-4 sm:px-4">
      <DesktopNotice />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="grid h-10 w-10 place-items-center rounded-xl border-2 border-ink bg-leaf text-white"><GraduationCap size={20} /></span>
        <h1 className="font-hand text-4xl font-bold">Öğret: {layout} Klavye Dersleri</h1>
        <span className="rounded-full border-2 border-ink bg-sun px-3 py-0.5 font-hand text-xl font-bold">{doneCount}/{lessons.length} tamamlandı</span>
      </div>

      {loading && (<div className="sketch bg-card flex items-center justify-center gap-2 p-10 font-hand text-3xl font-bold"><LoaderCircle className="animate-spin" /> Dersler yükleniyor...</div>)}
      {error && (<div className="sketch bg-card p-6 text-center font-bold text-accent">{error}</div>)}

      {!loading && !error && lesson && (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <div className="sketch-sm bg-card max-h-[420px] overflow-y-auto p-3 lg:max-h-none">
            <h2 className="font-hand text-2xl font-bold">Ders Listesi</h2>
            <div className="mt-1 space-y-1.5">
              {lessons.map((l, i) => {
                const isDone = !!done[lessonKey(l)];
                const isActive = i === active;
                return (
                  <button key={l.id} onClick={() => pickLesson(i)}
                    className={`w-full rounded-xl border-2 p-2 text-left transition-all ${isActive ? 'border-ink bg-ink text-paper shadow-[2px_2px_0_rgba(43,38,32,0.4)]' : 'border-ink/25 hover:border-ink'}`}>
                    <div className="flex items-center gap-2">
                      <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-full font-hand text-lg font-bold ${isActive ? 'bg-sun text-ink' : 'bg-paper text-ink border border-ink/40'}`}>{l.lesson_order}</span>
                      <span className="flex-1 font-hand text-xl font-bold leading-tight">{l.title}</span>
                      {isDone && <CircleCheck size={18} className={isActive ? 'text-sun' : 'text-leaf'} />}
                    </div>
                    <div className={`mt-0.5 pl-9 text-xs font-bold ${isActive ? 'text-paper/80' : 'text-ink/55'}`}>{l.subtitle}</div>
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <div className="sketch bg-card p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
              <div className="flex flex-wrap items-center gap-2">
                <span className="grid h-10 w-10 place-items-center rounded-full border-2 border-ink bg-sun font-hand text-2xl font-bold">{lesson.lesson_order}</span>
                <div>
                  <h2 className="font-hand text-3xl font-bold leading-none">{lesson.title}</h2>
                  <p className="text-sm font-bold text-ink/60">{lesson.subtitle}</p>
                </div>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {lesson.keys === 'tüm harfler' ? (
                  <span className="rounded-md border-2 border-ink bg-sun px-3 py-0.5 font-hand text-2xl font-bold">tüm harfler + noktalama</span>
                ) : (
                  lesson.keys.split('').map((k, i) => (
                    <span key={i} className="rounded-md border-2 px-2 py-0.5 font-hand text-2xl font-bold"
                      style={{ borderColor: fingerColorForKey(k), backgroundColor: `${fingerColorForKey(k)}22` }}>{k === ' ' ? 'BOŞLUK' : k}</span>
                  ))
                )}
              </div>
              <p className="mt-3 whitespace-pre-line font-bold text-ink/80">{lesson.instruction}</p>
            </div>

            <div className="sketch-sm mt-3 bg-[#eef4ff] p-4">
              <h3 className="flex items-center gap-2 font-hand text-2xl font-bold"><Hand size={20} /> Parmak rehberi</h3>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {lesson.finger_tips.map((ft, i) => (
                  <div key={i} className="rounded-xl border-2 border-ink/70 bg-card p-2 text-sm font-bold">
                    <div className="flex items-center gap-2">
                      <span className="rounded-md border-2 border-ink bg-ink px-2 font-hand text-xl text-paper">{ft.key}</span>
                      <span className="rounded-full px-2 py-0.5 text-xs text-white" style={{ backgroundColor: fingerColorForKey(ft.key) }}>{ft.finger}</span>
                    </div>
                    <p className="mt-1 text-ink/70">{ft.tip}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="sketch mt-3 bg-card paper-lines p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 font-hand text-2xl font-bold">
                <span>Satır {rowIdx + 1} / {rows.length}</span>
                <div className="flex gap-2 text-xl">
                  <span className="sketch-sm bg-paper px-2">{calcWpm(correct, elapsed)} WPM</span>
                  <span className="sketch-sm bg-paper px-2">%{calcAccuracy(correct, wrong)}</span>
                </div>
              </div>
              {!showDone ? (
                <p className="font-body text-xl leading-9 sm:text-2xl sm:leading-10" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                  {currentRow.split('').map((ch, i) => (
                    <span key={i} className={i === cursor ? `typing-current ${wrongFlash ? 'typing-wrong' : ''}` : i < cursor ? 'text-ink/85 bg-leaf/25 rounded-sm' : 'text-ink/40'}>{ch}</span>
                  ))}
                </p>
              ) : (
                <div className="py-4 text-center">
                  <div className="font-hand text-5xl font-bold text-leaf">Ders tamamlandı!</div>
                  <p className="font-bold text-ink/70">Hızın: {calcWpm(correct, elapsed)} WPM, Doğruluk: %{calcAccuracy(correct, wrong)}</p>
                  <div className="mt-3 flex flex-wrap justify-center gap-2">
                    {active + 1 < lessons.length && (<button onClick={() => pickLesson(active + 1)} className="btn-sketch btn-leaf">Sonraki Ders <ChevronRight size={18} /></button>)}
                    <button onClick={restart} className="btn-sketch"><RotateCcw size={18} /> Tekrarla</button>
                    <Link to="/dovus" className="btn-sketch btn-primary"><Swords size={18} /> Oyunda Dene</Link>
                  </div>
                </div>
              )}
              <div className="mt-3 flex items-center justify-between gap-2">
                <button disabled={rowIdx === 0} onClick={() => { setRowIdx((r) => Math.max(0, r - 1)); setCursor(0); }} className="btn-sketch !text-lg !py-1.5"><ChevronLeft size={16} /> Önceki satır</button>
                <span className="font-hand text-xl font-bold text-ink/50">{rows.length - rowIdx - 1} satır kaldı</span>
                <button disabled={rowIdx + 1 >= rows.length} onClick={() => { setRowIdx((r) => Math.min(rows.length - 1, r + 1)); setCursor(0); }} className="btn-sketch !text-lg !py-1.5">Sonraki satır <ChevronRight size={16} /></button>
              </div>
            </div>

            <div className="mx-auto mt-3 max-w-3xl">
              <VirtualKeyboard layout={layout} nextChar={showDone ? null : nextChar} lastCode={lastCode} compact={false} />
            </div>
            <p className="mt-2 text-center text-sm font-bold text-ink/50">İpucu: gözlerin ekrandaki satırda olsun, parmaklarını renklerden takip et. Hız zamanla gelir; önce doğruluğa odaklan.</p>
          </div>
        </div>
      )}
    </div>
  );
}

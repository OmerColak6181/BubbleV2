import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Bike, Play, RotateCcw, LoaderCircle } from 'lucide-react';
import { useApp } from '../context/AppContext';
import VirtualKeyboard from '../components/VirtualKeyboard';
import TypingWindow from '../components/TypingWindow';
import BikeScene from '../components/BikeScene';
import ResultModal from '../components/ResultModal';
import DesktopNotice from '../components/DesktopNotice';
import { getCharForCode, sanitizeText, trLower, FINGER_TR, FINGER_COLORS, getFingerForChar } from '../lib/keyboardLayouts';
import { fetchWords, fetchSentences, saveResult, calcWpm, calcAccuracy, type Difficulty } from '../lib/api';
import { recordLocalResult } from '../lib/progress';
import { sfx } from '../lib/sound';

type Phase = 'setup' | 'countdown' | 'racing' | 'finished';

const BOT_NAMES = ['Rüzgar Efe', 'Pedal Canavarı', 'Yokuş Fatihi', 'Turbo Teyze', 'Vites Ustası'];
const DIFF_LABEL: Record<Difficulty, string> = { kolay: 'Kolay', orta: 'Orta', zor: 'Zor', karisik: 'Karışık' };
const BOT_PACE: Record<Difficulty, { wpm: number; label: string }> = {
  kolay: { wpm: 18, label: 'Sakin tempo: yeni başlayanlar için' },
  orta: { wpm: 30, label: 'Orta tempo: düzenli pratik yapanlara' },
  zor: { wpm: 45, label: 'Hızlı tempo: iddialı yarışçılara' },
  karisik: { wpm: 30, label: 'Bot hızınla eşleşir, başa baş gider' },
};

interface EndStats { won: boolean; wpm: number; acc: number; correct: number; wrong: number; dur: number }

export default function Race() {
  const { layout } = useApp();
  const navigate = useNavigate();
  const [phase, setPhase] = useState<Phase>('setup');
  const [difficulty, setDifficulty] = useState<Difficulty>('orta');
  const [mode, setMode] = useState<'words' | 'sentences'>('words');
  const [manualText, setManualText] = useState('');
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [count, setCount] = useState(3);
  const [botName, setBotName] = useState(BOT_NAMES[0]);

  const [text, setText] = useState('');
  const [cursor, setCursor] = useState(0);
  const [correct, setCorrect] = useState(0);
  const [wrong, setWrong] = useState(0);
  const [startTs, setStartTs] = useState(0);
  const [liveWpm, setLiveWpm] = useState(0);
  const [wrongFlash, setWrongFlash] = useState(false);
  const [lastCode, setLastCode] = useState<string | null>(null);

  const [botProg, setBotProg] = useState(0);
  const [botCps, setBotCps] = useState(2);
  const [playerSpeed, setPlayerSpeed] = useState(0);
  const [end, setEnd] = useState<EndStats | null>(null);

  const finishedRef = useRef(false);
  const stateRef = useRef({ cursor: 0, correct: 0, wrong: 0, startTs: 0, botProg: 0, phase: 'setup' as Phase, text: '', difficulty: 'orta' as Difficulty });
  stateRef.current = { cursor, correct, wrong, startTs, botProg, phase, text, difficulty };
  const recentHits = useRef<number[]>([]);

  const buildText = useCallback(async (): Promise<string> => {
    if (mode === 'words') {
      const words = await fetchWords(difficulty, 60);
      if (!words.length) throw new Error('Kelime havuzu boş.');
      return words.join(' ').slice(0, 700);
    }
    const sentences = await fetchSentences(difficulty, 8);
    if (!sentences.length) throw new Error('Cümle havuzu boş.');
    return sentences.join(' ').slice(0, 700);
  }, [mode, difficulty]);

  const startGame = async (customText?: string) => {
    setLoading(true); setLoadError(null);
    try {
      const t = customText ?? (await buildText());
      if (t.length < 10) throw new Error('Yarış metni çok kısa.');
      setText(t); setCursor(0); setCorrect(0); setWrong(0);
      setBotProg(0); setEnd(null); setPlayerSpeed(0); setLiveWpm(0);
      setWrongFlash(false); setLastCode(null);
      finishedRef.current = false;
      recentHits.current = [];
      setBotName(BOT_NAMES[Math.floor(Math.random() * BOT_NAMES.length)]);
      setBotCps((BOT_PACE[difficulty].wpm * 5) / 60);
      setPhase('countdown'); setCount(3);
    } catch (e) { setLoadError(e instanceof Error ? e.message : 'Metin hazırlanamadı'); }
    finally { setLoading(false); }
  };

  const startManual = () => {
    const { clean } = sanitizeText(manualText, layout);
    if (clean.length < 10) { setLoadError('Kendi metninle yarışmak için en az 10 harf yaz.'); return; }
    startGame(clean.slice(0, 700));
  };

  useEffect(() => {
    if (phase !== 'countdown') return;
    if (count <= 0) { setPhase('racing'); setStartTs(Date.now()); sfx.whistle(); return; }
    const t = window.setTimeout(() => { setCount((c) => c - 1); sfx.click(); }, 750);
    return () => window.clearTimeout(t);
  }, [phase, count]);

  const finish = useCallback((won: boolean) => {
    if (finishedRef.current) return;
    finishedRef.current = true;
    const s = stateRef.current;
    const durMs = Math.max(500, Date.now() - s.startTs);
    const wpm = calcWpm(s.correct, durMs);
    const acc = calcAccuracy(s.correct, s.wrong);
    setEnd({ won, wpm, acc, correct: s.correct, wrong: s.wrong, dur: durMs / 1000 });
    setPhase('finished');
    if (won) sfx.win(); else sfx.lose();
    recordLocalResult(wpm, acc);
    saveResult({
      game_type: 'race', layout, wpm, accuracy: acc,
      correct_chars: s.correct, wrong_chars: s.wrong,
      duration_sec: Math.round(durMs / 100) / 10,
      difficulty: s.difficulty, text_source: mode,
    }).catch(() => {});
  }, [layout, mode]);

  // Adaptif bot döngüsü
  useEffect(() => {
    if (phase !== 'racing') return;
    let last = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const s = stateRef.current;
      if (s.phase !== 'racing' || finishedRef.current) return;
      const elapsed = Math.max(0.5, (Date.now() - s.startTs) / 1000);
      const playerCps = s.correct / elapsed;
      const playerProg = s.correct / Math.max(1, s.text.length);
      const baseBot = (BOT_PACE[s.difficulty].wpm * 5) / 60;
      const adaptive = s.difficulty === 'karisik' ? playerCps * 0.98 : baseBot * 0.75 + playerCps * 0.25;
      let target = Math.max(0.8, adaptive);
      const gap = playerProg - s.botProg;
      if (gap > 0.08) target *= 1.22;
      else if (gap > 0.03) target *= 1.08;
      else if (gap < -0.08) target *= 0.82;
      else if (gap < -0.03) target *= 0.93;
      target = Math.min(target, 9);
      setBotCps(target);
      const nb = s.botProg + (target * dt) / Math.max(1, s.text.length);
      setBotProg(nb);
      const cutoff = Date.now() - 3000;
      recentHits.current = recentHits.current.filter((t) => t > cutoff);
      setPlayerSpeed(recentHits.current.length / 3);
      if (nb >= 1 && playerProg < 1) finish(false);
      else if (playerProg >= 1) finish(true);
      else raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [phase, finish]);

  // Yazı dinleyicisi
  useEffect(() => {
    if (phase !== 'racing') return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (['Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Tab', 'Escape'].includes(e.key)) return;
      e.preventDefault();
      const s = stateRef.current;
      const ch = getCharForCode(e.code, layout, e.shiftKey);
      if (ch === null) return;
      setLastCode(e.code);
      window.setTimeout(() => setLastCode((c) => (c === e.code ? null : c)), 130);
      const expected = s.text[s.cursor];
      if (expected === undefined) return;
      const match = e.code === 'Space' ? expected === ' ' : trLower(ch) === trLower(expected);
      if (match) {
        sfx.key();
        const nc = s.cursor + 1;
        setCursor(nc);
        setCorrect(s.correct + 1);
        recentHits.current.push(Date.now());
        setLiveWpm(calcWpm(s.correct + 1, Date.now() - s.startTs));
        if (nc >= s.text.length) finish(true);
      } else {
        sfx.error();
        setWrong(s.wrong + 1);
        setPlayerSpeed(0);
        setWrongFlash(true);
        window.setTimeout(() => setWrongFlash(false), 220);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const nextChar = cursor < text.length ? text[cursor] : null;
  const finger = nextChar ? getFingerForChar(nextChar, layout) : null;
  const playerProg = text.length ? cursor / text.length : 0;

  return (
    <div className="mx-auto max-w-6xl px-3 py-4 sm:px-4">
      <DesktopNotice />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="grid h-10 w-10 place-items-center rounded-xl border-2 border-ink bg-sky2 text-white"><Bike size={20} /></span>
        <h1 className="font-hand text-4xl font-bold">Bisiklet Yarışı</h1>
        <span className="rounded-full border-2 border-ink bg-sun px-3 py-0.5 font-hand text-xl font-bold">{layout} düzeni</span>
        {phase === 'racing' && (
          <div className="ml-auto flex gap-2 font-hand text-2xl font-bold">
            <span className="sketch-sm bg-card px-3 py-0.5">{liveWpm} WPM</span>
            <span className="sketch-sm bg-card px-3 py-0.5">{wrong} hata</span>
          </div>
        )}
      </div>

      {phase === 'setup' && (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <div className="sketch bg-card p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
            <h2 className="font-hand text-3xl font-bold">Yarış ayarı</h2>
            <div className="mt-2 grid grid-cols-2 gap-2">
              {([['words', 'Kelime Havuzu'], ['sentences', 'Cümleler']] as const).map(([m, label]) => (
                <button key={m} onClick={() => { setMode(m); sfx.click(); }}
                  className={`rounded-xl border-[2.5px] px-2 py-2 font-hand text-xl font-bold transition-all ${mode === m ? 'border-ink bg-ink text-paper' : 'border-ink/30 hover:border-ink'}`}>{label}</button>
              ))}
            </div>
            <h3 className="mt-3 font-hand text-2xl font-bold">Rakip bot hızı</h3>
            <div className="mt-1 grid grid-cols-4 gap-2">
              {(['kolay', 'orta', 'zor', 'karisik'] as Difficulty[]).map((d) => (
                <button key={d} onClick={() => { setDifficulty(d); sfx.click(); }}
                  className={`rounded-xl border-[2.5px] px-2 py-1.5 font-bold transition-all ${difficulty === d ? 'border-ink bg-sun' : 'border-ink/30 hover:border-ink'}`}>{DIFF_LABEL[d]}</button>
              ))}
            </div>
            <p className="mt-2 text-sm font-bold text-ink/60">{BOT_PACE[difficulty].label} (yaklaşık {BOT_PACE[difficulty].wpm} WPM).</p>
            <details className="mt-2 rounded-xl border-2 border-dashed border-ink/40 p-2">
              <summary className="cursor-pointer font-hand text-xl font-bold">Kendi metninle yarış</summary>
              <textarea value={manualText} onChange={(e) => setManualText(e.target.value)} rows={3} placeholder="Yarış metnini buraya yaz..."
                className="mt-2 w-full rounded-xl border-[2.5px] border-ink bg-paper p-3 font-bold outline-none placeholder:text-ink/35" />
              <button onClick={startManual} disabled={loading} className="btn-sketch btn-blue mt-2 w-full !text-xl">Bu Metinle Yarışa Başla</button>
            </details>
            {loadError && <p className="mt-3 rounded-xl border-2 border-accent bg-accent/10 p-2 text-sm font-bold text-accent">{loadError}</p>}
            <button onClick={() => startGame()} disabled={loading} className="btn-sketch btn-blue mt-4 w-full !text-2xl">
              {loading ? <LoaderCircle size={22} className="animate-spin" /> : <Play size={22} />} Yarışa Başla
            </button>
          </div>
          <div className="sketch-sm bg-[#fff4d6] p-4 text-sm font-bold text-ink/75">
            <h3 className="font-hand text-2xl font-bold text-ink">Nasıl kazanılır?</h3>
            <ul className="mt-1 list-disc space-y-1.5 pl-5">
              <li>Doğru her tuş seni ileri taşır; ritmini koru.</li>
              <li>Yanlış tuş seni bir an durdurur (sendelersin).</li>
              <li>Bot gerideyse gaza basar, öndeyse biraz rahatlar: hep başa baş gidersiniz.</li>
              <li>Karışık modda bot tam senin hızına kilitlenir.</li>
              <li>Metni bottan önce bitir, kupayı kap!</li>
            </ul>
          </div>
        </div>
      )}

      {phase === 'countdown' && (
        <div className="sketch bg-card mx-auto max-w-md p-10 text-center shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
          <motion.div key={count} initial={{ scale: 2.2, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="font-hand text-9xl font-bold text-sky2">{count > 0 ? count : 'SÜR!'}</motion.div>
          <p className="font-hand text-2xl font-bold text-ink/60">Rakibin {botName}. Pedallara hazır ol...</p>
        </div>
      )}

      {(phase === 'racing' || phase === 'finished') && (
        <div>
          <BikeScene playerProg={playerProg} botProg={botProg} playerSpeed={playerSpeed} botSpeed={botCps} botName={botName} finished={phase === 'finished'} />
          <div className="mt-3"><TypingWindow text={text} cursor={cursor} wrongFlash={wrongFlash} /></div>
          {nextChar && phase === 'racing' && finger && (
            <div className="mt-2 flex flex-wrap items-center justify-center gap-2 font-hand text-2xl font-bold">
              <span>Şimdi bas:</span>
              <span className="sketch-sm bg-ink px-3 py-0.5 text-3xl text-paper">{nextChar === ' ' ? 'BOŞLUK' : nextChar}</span>
              <span className="flex items-center gap-1.5 rounded-full border-2 border-ink bg-card px-3 py-0.5 text-xl">
                <span className="h-4 w-4 rounded-full border border-ink" style={{ backgroundColor: FINGER_COLORS[finger] }} />
                {FINGER_TR[finger]} parmak
              </span>
            </div>
          )}
          <div className="mx-auto mt-2 max-w-3xl">
            <VirtualKeyboard layout={layout} nextChar={phase === 'racing' ? nextChar : null} lastCode={lastCode} compact />
          </div>
          <div className="mt-3 flex justify-center gap-2">
            <button onClick={() => { setPhase('setup'); setEnd(null); }} className="btn-sketch !text-lg"><RotateCcw size={16} /> Yeni Yarış</button>
            <Link to="/" className="btn-sketch !text-lg">Ana Sayfa</Link>
          </div>
        </div>
      )}

      <ResultModal open={!!end} won={end?.won ?? false}
        title={end?.won ? 'BİTİŞİ GÖRDÜN!' : 'BOT KAZANDI'}
        subtitle={end?.won ? `${botName} arkada kaldı. Harika pedal çevirdin!` : `${botName} az farkla geçti. Bir daha dene!`}
        wpm={end?.wpm ?? 0} accuracy={end?.acc ?? 100} correct={end?.correct ?? 0} wrong={end?.wrong ?? 0} durationSec={end?.dur ?? 0}
        onReplay={() => { setPhase('setup'); setEnd(null); }} onHome={() => navigate('/')} />
    </div>
  );
}

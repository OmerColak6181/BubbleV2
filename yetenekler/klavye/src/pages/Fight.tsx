import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Swords, Play, RotateCcw, LoaderCircle, Save, Trash2, ChevronDown } from 'lucide-react';
import { useApp } from '../context/AppContext';
import VirtualKeyboard from '../components/VirtualKeyboard';
import TypingWindow from '../components/TypingWindow';
import Stickman, { type Pose, type DamagePop } from '../components/Stickman';
import ResultModal from '../components/ResultModal';
import DesktopNotice from '../components/DesktopNotice';
import { getCharForCode, sanitizeText, trLower, FINGER_TR, FINGER_COLORS, getFingerForChar } from '../lib/keyboardLayouts';
import { fetchWords, fetchSentences, fetchUserTexts, saveUserText, deleteUserText, saveResult, calcWpm, calcAccuracy, type Difficulty, type SavedText } from '../lib/api';
import { recordLocalResult } from '../lib/progress';
import { sfx } from '../lib/sound';

type Phase = 'setup' | 'countdown' | 'playing' | 'finished';

const TAUNTS_WIN = ['Al sana!', 'Hop!', 'İşte bu!', 'Yürü be!', 'Nakavt geliyor!', 'Çok hızlısın!'];
const TAUNTS_HURT = ['Ah!', 'Of!', 'Dikkat!', 'Toparla!', 'Yavaşladın!'];
const BOT_NAMES = ['Kara Karga', 'Demir Bilek', 'Gölge Savaşçı', 'Sıska Dev', 'Hızlı Pire'];
const DIFF_LABEL: Record<Difficulty, string> = { kolay: 'Kolay', orta: 'Orta', zor: 'Zor', karisik: 'Karışık' };
const FULL_HP = 100;

interface EndStats { won: boolean; wpm: number; acc: number; correct: number; wrong: number; dur: number }

let dmgId = 1;

export default function Fight() {
  const { layout } = useApp();
  const navigate = useNavigate();
  const [phase, setPhase] = useState<Phase>('setup');
  const [difficulty, setDifficulty] = useState<Difficulty>('karisik');
  const [mode, setMode] = useState<'words' | 'sentences' | 'manual'>('words');
  const [manual, setManual] = useState('');
  const [saved, setSaved] = useState<SavedText[]>([]);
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
  const [liveAcc, setLiveAcc] = useState(100);
  const [wrongFlash, setWrongFlash] = useState(false);
  const [lastCode, setLastCode] = useState<string | null>(null);
  const [combo, setCombo] = useState(0);
  const [bestCombo, setBestCombo] = useState(0);

  const [playerHp, setPlayerHp] = useState(FULL_HP);
  const [enemyHp, setEnemyHp] = useState(FULL_HP);
  const [playerPose, setPlayerPose] = useState<Pose>('idle');
  const [enemyPose, setEnemyPose] = useState<Pose>('idle');
  const [enemySig, setEnemySig] = useState(0);
  const [playerSig, setPlayerSig] = useState(0);
  const [damages, setDamages] = useState<DamagePop[]>([]);
  const [playerTaunt, setPlayerTaunt] = useState<string | null>(null);
  const [enemyTaunt, setEnemyTaunt] = useState<string | null>(null);
  const [end, setEnd] = useState<EndStats | null>(null);

  const finishedRef = useRef(false);
  const poseTimers = useRef<number[]>([]);
  const textSrc = useRef('words');
  const enemyHpRef = useRef(enemyHp);
  enemyHpRef.current = enemyHp;
  const playerHpRef = useRef(playerHp);
  playerHpRef.current = playerHp;

  const later = (fn: () => void, ms: number) => {
    const t = window.setTimeout(fn, ms);
    poseTimers.current.push(t);
  };
  useEffect(() => () => { poseTimers.current.forEach(clearTimeout); }, []);
  useEffect(() => { textSrc.current = mode; }, [mode]);
  useEffect(() => { fetchUserTexts().then(setSaved).catch(() => {}); }, []);

  const buildText = useCallback(async (): Promise<string> => {
    if (mode === 'manual') {
      const { clean, removed } = sanitizeText(manual, layout);
      if (clean.length < 10) throw new Error(`Manuel metin en az 10 harf olmalı.${removed > 0 ? ` (${removed} karakter ${layout} düzeninde yazılamadığı için atılacak)` : ''}`);
      return clean.slice(0, 1200);
    }
    if (mode === 'words') {
      const words = await fetchWords(difficulty, 70);
      if (!words.length) throw new Error('Kelime havuzu boş.');
      return words.join(' ').slice(0, 1100);
    }
    const sentences = await fetchSentences(difficulty, 14);
    if (!sentences.length) throw new Error('Cümle havuzu boş.');
    return sentences.join(' ').slice(0, 1200);
  }, [mode, manual, difficulty, layout]);

  const startCountdown = (t: string) => {
    setText(t); setCursor(0); setCorrect(0); setWrong(0);
    setPlayerHp(FULL_HP); setEnemyHp(FULL_HP);
    setPlayerPose('idle'); setEnemyPose('idle');
    setDamages([]); setCombo(0); setBestCombo(0); setEnd(null);
    setLiveWpm(0); setLiveAcc(100); setWrongFlash(false); setLastCode(null);
    finishedRef.current = false;
    setBotName(BOT_NAMES[Math.floor(Math.random() * BOT_NAMES.length)]);
    setPhase('countdown');
    setCount(3);
  };

  const startGame = async () => {
    setLoading(true); setLoadError(null);
    try {
      const t = await buildText();
      startCountdown(t);
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : 'Metin hazırlanamadı');
    } finally { setLoading(false); }
  };

  useEffect(() => {
    if (phase !== 'countdown') return;
    if (count <= 0) {
      setPhase('playing');
      setStartTs(Date.now());
      sfx.whistle();
      return;
    }
    const t = window.setTimeout(() => { setCount((c) => c - 1); sfx.click(); }, 750);
    return () => window.clearTimeout(t);
  }, [phase, count]);

  const popDamage = (txt: string) => {
    const id = dmgId++;
    setDamages((d) => [...d.slice(-3), { id, text: txt }]);
    window.setTimeout(() => setDamages((d) => d.filter((x) => x.id !== id)), 750);
  };
  const taunt = (who: 'p' | 'e', list: string[]) => {
    const txt = list[Math.floor(Math.random() * list.length)];
    if (who === 'p') { setPlayerTaunt(txt); later(() => setPlayerTaunt(null), 1400); }
    else { setEnemyTaunt(txt); later(() => setEnemyTaunt(null), 1400); }
  };

  const finish = useCallback((won: boolean, c: number, w: number, start: number, src: string) => {
    if (finishedRef.current) return;
    finishedRef.current = true;
    const durMs = Math.max(500, Date.now() - start);
    const wpm = calcWpm(c, durMs);
    const acc = calcAccuracy(c, w);
    setEnd({ won, wpm, acc, correct: c, wrong: w, dur: durMs / 1000 });
    setPhase('finished');
    if (won) { setEnemyPose('ko'); setPlayerPose('win'); sfx.win(); }
    else { setPlayerPose('ko'); setEnemyPose('win'); sfx.lose(); }
    recordLocalResult(wpm, acc);
    saveResult({
      game_type: 'fight', layout, wpm, accuracy: acc,
      correct_chars: c, wrong_chars: w,
      duration_sec: Math.round(durMs / 100) / 10,
      difficulty, text_source: src,
    }).catch(() => {});
  }, [layout, difficulty]);

  // Canı sıfırlanan rakip -> kazanma
  useEffect(() => {
    if (phase === 'playing' && enemyHp <= 0) {
      finish(true, correct, wrong, startTs, textSrc.current);
    }
  }, [enemyHp, phase, correct, wrong, startTs, finish]);

  // Ana yazı dinleyicisi (her render'da tazelenir, closure her zaman günceldir)
  useEffect(() => {
    if (phase !== 'playing') return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (['Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Tab', 'Escape'].includes(e.key)) return;
      e.preventDefault();
      const ch = getCharForCode(e.code, layout, e.shiftKey);
      if (ch === null) return;
      setLastCode(e.code);
      window.setTimeout(() => setLastCode((c) => (c === e.code ? null : c)), 130);
      const expected = text[cursor];
      if (expected === undefined) return;
      const match = e.code === 'Space' ? expected === ' ' : trLower(ch) === trLower(expected);
      if (match) {
        sfx.key();
        const nc = cursor + 1;
        setCursor(nc);
        const ncorrect = correct + 1;
        setCorrect(ncorrect);
        const ncombo = combo + 1;
        setCombo(ncombo);
        setBestCombo((b) => Math.max(b, ncombo));
        const elapsed = Date.now() - startTs;
        setLiveWpm(calcWpm(ncorrect, elapsed));
        setLiveAcc(calcAccuracy(ncorrect, wrong));
        const wordDone = expected === ' ';
        const heavy = ncombo > 0 && ncombo % 25 === 0;
        if (heavy) {
          sfx.heavyHit();
          setPlayerPose('kick');
          setEnemyPose('hit'); setEnemySig((s) => s + 1);
          popDamage('-8');
          setEnemyHp((h) => Math.max(0, h - 8));
          taunt('p', TAUNTS_WIN);
          later(() => { setPlayerPose('idle'); setEnemyPose('idle'); }, 450);
        } else if (wordDone) {
          sfx.punch();
          setPlayerPose(Math.random() > 0.5 ? 'punch' : 'kick');
          setEnemyPose('hit'); setEnemySig((s) => s + 1);
          popDamage('-3');
          setEnemyHp((h) => Math.max(0, h - 3));
          if (Math.random() > 0.6) taunt('p', TAUNTS_WIN);
          later(() => { setPlayerPose('idle'); setEnemyPose('idle'); }, 380);
        } else if (ncombo % 5 === 0) {
          setPlayerPose('punch');
          setEnemyHp((h) => Math.max(0, h - 1));
          later(() => setPlayerPose('idle'), 300);
        }
        if (nc >= text.length) {
          finish(true, ncorrect, wrong, startTs, textSrc.current);
        }
      } else {
        sfx.error();
        const nwrong = wrong + 1;
        setWrong(nwrong);
        setCombo(0);
        setWrongFlash(true);
        window.setTimeout(() => setWrongFlash(false), 220);
        setLiveAcc(calcAccuracy(correct, nwrong));
        setPlayerPose('block');
        setPlayerSig((s) => s + 1);
        setEnemyHp((h) => Math.min(FULL_HP, h + 1));
        const newHp = playerHpRef.current - 2;
        setPlayerHp(Math.max(0, newHp));
        if (Math.random() > 0.55) taunt('e', TAUNTS_HURT);
        later(() => setPlayerPose('idle'), 350);
        if (newHp <= 0) {
          finish(false, correct, nwrong, startTs, textSrc.current);
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const nextChar = cursor < text.length ? text[cursor] : null;
  const finger = nextChar ? getFingerForChar(nextChar, layout) : null;
  const progress = text.length ? Math.round((cursor / text.length) * 100) : 0;

  const handleSaveText = async () => {
    if (!manual.trim()) return;
    try {
      const row = await saveUserText(manual.trim().slice(0, 40) || 'Kayıtlı metin', manual.trim(), layout);
      setSaved((s) => [row, ...s]);
      sfx.click();
    } catch { /* yoksay */ }
  };
  const handleDeleteText = async (id: number) => {
    try { await deleteUserText(id); setSaved((s) => s.filter((x) => x.id !== id)); } catch { /* yoksay */ }
  };

  return (
    <div className="mx-auto max-w-6xl px-3 py-4 sm:px-4">
      <DesktopNotice />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="grid h-10 w-10 place-items-center rounded-xl border-2 border-ink bg-accent text-white"><Swords size={20} /></span>
        <h1 className="font-hand text-4xl font-bold">Çöp Adam Dövüşü</h1>
        <span className="rounded-full border-2 border-ink bg-sun px-3 py-0.5 font-hand text-xl font-bold">{layout} düzeni</span>
        {phase === 'playing' && (
          <div className="ml-auto flex gap-2 font-hand text-2xl font-bold">
            <span className="sketch-sm bg-card px-3 py-0.5">{liveWpm} WPM</span>
            <span className="sketch-sm bg-card px-3 py-0.5">%{liveAcc}</span>
            <span className="sketch-sm bg-card px-3 py-0.5">x{combo} kombo</span>
          </div>
        )}
      </div>

      {phase === 'setup' && (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <div className="sketch bg-card p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
            <h2 className="font-hand text-3xl font-bold">Metin kaynağını seç</h2>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {([['words', 'Kelime Havuzu'], ['sentences', 'Cümleler'], ['manual', 'Kendi Metnim']] as const).map(([m, label]) => (
                <button key={m} onClick={() => { setMode(m); sfx.click(); }}
                  className={`rounded-xl border-[2.5px] px-2 py-2 font-hand text-xl font-bold transition-all ${mode === m ? 'border-ink bg-ink text-paper' : 'border-ink/30 hover:border-ink'}`}>{label}</button>
              ))}
            </div>
            {mode !== 'manual' ? (
              <div className="mt-3">
                <h3 className="font-hand text-2xl font-bold">Zorluk</h3>
                <div className="mt-1 grid grid-cols-4 gap-2">
                  {(['kolay', 'orta', 'zor', 'karisik'] as Difficulty[]).map((d) => (
                    <button key={d} onClick={() => { setDifficulty(d); sfx.click(); }}
                      className={`rounded-xl border-[2.5px] px-2 py-1.5 font-bold transition-all ${difficulty === d ? 'border-ink bg-sun' : 'border-ink/30 hover:border-ink'}`}>{DIFF_LABEL[d]}</button>
                  ))}
                </div>
                <p className="mt-2 text-sm font-bold text-ink/60">Kolay: kısa kelimeler, Orta: günlük kelimeler, Zor: uzun ve Türkçe karakter yoğun kelimeler.</p>
              </div>
            ) : (
              <div className="mt-3">
                <textarea value={manual} onChange={(e) => setManual(e.target.value)} rows={4} placeholder="Pratik yapmak istediğin metni buraya yapıştır..."
                  className="w-full rounded-xl border-[2.5px] border-ink bg-paper p-3 font-bold outline-none placeholder:text-ink/35 focus:shadow-[2px_2px_0_rgba(43,38,32,0.9)]" />
                <div className="mt-1 flex items-center gap-2">
                  <button onClick={handleSaveText} className="btn-sketch !text-lg !py-1.5"><Save size={16} /> Kaydet</button>
                  <span className="text-xs font-bold text-ink/50">{manual.length} karakter (en fazla 1200)</span>
                </div>
                {saved.length > 0 && (
                  <details className="mt-2 rounded-xl border-2 border-dashed border-ink/40 p-2">
                    <summary className="flex cursor-pointer items-center gap-1 font-hand text-xl font-bold">Kayıtlı metinler ({saved.length}) <ChevronDown size={16} /></summary>
                    <div className="mt-2 max-h-40 space-y-1 overflow-y-auto">
                      {saved.map((s) => (
                        <div key={s.id} className="flex items-center gap-2 rounded-lg bg-paper px-2 py-1 text-sm font-bold">
                          <button className="flex-1 truncate text-left hover:underline" onClick={() => setManual(s.content)}>{s.title}</button>
                          <button onClick={() => handleDeleteText(s.id)} className="text-accent hover:scale-110"><Trash2 size={15} /></button>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            )}
            {loadError && <p className="mt-3 rounded-xl border-2 border-accent bg-accent/10 p-2 text-sm font-bold text-accent">{loadError}</p>}
            <button onClick={startGame} disabled={loading} className="btn-sketch btn-primary mt-4 w-full !text-2xl">
              {loading ? <LoaderCircle size={22} className="animate-spin" /> : <Play size={22} />} Dövüşe Başla
            </button>
          </div>
          <div className="sketch-sm bg-[#fff4d6] p-4 text-sm font-bold text-ink/75">
            <h3 className="font-hand text-2xl font-bold text-ink">Kurallar</h3>
            <ul className="mt-1 list-disc space-y-1.5 pl-5">
              <li>Her kelime bitiminde rakibe vurursun (-3 can).</li>
              <li>25 komboya ulaşırsan özel tekme atarsın (-8 can).</li>
              <li>Yanlış tuş: saldırı bozulur, rakip +1 can kazanır, sen 2 can kaybedersin.</li>
              <li>Metni bitir ya da rakibin canını sıfırla: kazanırsın. Canın biterse kaybedersin.</li>
              <li>Harflere bakmana gerek yok: sanal klavyedeki parlak tuş ve parmak rengini takip et.</li>
            </ul>
          </div>
        </div>
      )}

      {phase === 'countdown' && (
        <div className="sketch bg-card mx-auto max-w-md p-10 text-center shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
          <motion.div key={count} initial={{ scale: 2.2, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="font-hand text-9xl font-bold text-accent">{count > 0 ? count : 'YAZ!'}</motion.div>
          <p className="font-hand text-2xl font-bold text-ink/60">Parmakların ev tuşlarında mı? {botName} seni bekliyor...</p>
        </div>
      )}

      {(phase === 'playing' || phase === 'finished') && (
        <div>
          <div className="sketch relative overflow-hidden bg-[#e8f4e5] p-2 sm:p-4 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
            <svg viewBox="0 0 800 90" className="pointer-events-none absolute inset-x-0 top-0 h-20 w-full" preserveAspectRatio="none">
              <circle cx="90" cy="26" r="18" fill="#ffd43b" stroke="#2b2620" strokeWidth="3" />
              <ellipse cx="400" cy="20" rx="60" ry="14" fill="#fff" stroke="#2b2620" strokeWidth="2.5" />
              <ellipse cx="640" cy="34" rx="44" ry="11" fill="#fff" stroke="#2b2620" strokeWidth="2.5" />
            </svg>
            <div className="relative grid grid-cols-2 gap-2 sm:gap-6">
              <div>
                <div className="mb-1 flex items-center gap-2">
                  <span className="rounded-full bg-sky2 px-2 py-0.5 text-xs font-bold text-white">SEN</span>
                  <div className="h-4 flex-1 overflow-hidden rounded-full border-2 border-ink bg-white"><div className="hp-bar h-full rounded-full bg-gradient-to-r from-leaf to-[#69b36c]" style={{ width: `${playerHp}%` }} /></div>
                  <span className="font-hand text-xl font-bold">{playerHp}</span>
                </div>
                <div className="flex justify-center"><Stickman pose={playerPose} color="#2b2620" accent="#2f6fed" hitSignal={playerSig} taunt={playerTaunt} /></div>
              </div>
              <div>
                <div className="mb-1 flex items-center gap-2">
                  <span className="font-hand text-xl font-bold">{enemyHp}</span>
                  <div className="h-4 flex-1 overflow-hidden rounded-full border-2 border-ink bg-white"><div className="hp-bar ml-auto h-full rounded-full bg-gradient-to-l from-accent to-[#f08080]" style={{ width: `${enemyHp}%` }} /></div>
                  <span className="rounded-full bg-accent px-2 py-0.5 text-xs font-bold text-white">{botName.toLocaleUpperCase('tr-TR')}</span>
                </div>
                <div className="flex justify-center"><Stickman pose={enemyPose} flip color="#5c1a1a" accent="#d64545" hitSignal={enemySig} damages={damages} taunt={enemyTaunt} /></div>
              </div>
            </div>
            {phase === 'playing' && bestCombo >= 10 && (
              <div className="absolute left-1/2 top-2 -translate-x-1/2 rounded-full border-2 border-ink bg-sun px-3 py-0.5 font-hand text-xl font-bold">En iyi kombo: x{bestCombo}</div>
            )}
          </div>

          <div className="mt-3"><TypingWindow text={text} cursor={cursor} wrongFlash={wrongFlash} /></div>
          <div className="mt-2 h-3 overflow-hidden rounded-full border-2 border-ink bg-white">
            <div className="hp-bar h-full bg-accent" style={{ width: `${progress}%` }} />
          </div>

          {nextChar && phase === 'playing' && finger && (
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
            <VirtualKeyboard layout={layout} nextChar={phase === 'playing' ? nextChar : null} lastCode={lastCode} compact />
          </div>

          <div className="mt-3 flex justify-center gap-2">
            <button onClick={() => { poseTimers.current.forEach(clearTimeout); setPhase('setup'); }} className="btn-sketch !text-lg"><RotateCcw size={16} /> Yeni Oyun</button>
            <Link to="/" className="btn-sketch !text-lg">Ana Sayfa</Link>
          </div>
        </div>
      )}

      <ResultModal open={!!end} won={end?.won ?? false}
        title={end?.won ? 'KAZANDIN!' : 'KAYBETTİN'}
        subtitle={end?.won ? `${botName} nakavt oldu! Muhteşem yazdın.` : `${botName} bu tur daha iyiydi. Tekrar dene!`}
        wpm={end?.wpm ?? 0} accuracy={end?.acc ?? 100} correct={end?.correct ?? 0} wrong={end?.wrong ?? 0} durationSec={end?.dur ?? 0}
        onReplay={() => { setPhase('setup'); setEnd(null); }} onHome={() => navigate('/')} />
    </div>
  );
}

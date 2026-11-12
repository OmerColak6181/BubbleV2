import { motion, AnimatePresence } from 'framer-motion';
import { RotateCcw, Home, Timer, Target, Zap, Keyboard } from 'lucide-react';

interface Props {
  open: boolean;
  won: boolean;
  title: string;
  subtitle: string;
  wpm: number;
  accuracy: number;
  correct: number;
  wrong: number;
  durationSec: number;
  onReplay: () => void;
  onHome: () => void;
}

function TrophyDoodle({ won }: { won: boolean }) {
  if (!won) {
    return (
      <svg viewBox="0 0 80 80" className="h-20 w-20">
        <circle cx="40" cy="34" r="20" fill="#cfd3d6" stroke="#2b2620" strokeWidth="3.5" />
        <circle cx="40" cy="34" r="12" fill="none" stroke="#2b2620" strokeWidth="2.5" strokeDasharray="4 3" />
        <text x="40" y="41" textAnchor="middle" fontSize="18" fontWeight="900" fill="#2b2620" fontFamily="Caveat, cursive">2.</text>
        <line x1="28" y1="52" x2="22" y2="68" stroke="#d64545" strokeWidth="5" strokeLinecap="round" />
        <line x1="52" y1="52" x2="58" y2="68" stroke="#d64545" strokeWidth="5" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 80 80" className="h-20 w-20">
      <path d="M26,10 L54,10 L50,38 Q50,50 40,50 Q30,50 30,38 Z" fill="#ffd43b" stroke="#2b2620" strokeWidth="3.5" strokeLinejoin="round" />
      <path d="M26,14 Q12,14 14,28 Q16,40 30,38" fill="none" stroke="#2b2620" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M54,14 Q68,14 66,28 Q64,40 50,38" fill="none" stroke="#2b2620" strokeWidth="3.5" strokeLinecap="round" />
      <line x1="40" y1="50" x2="40" y2="60" stroke="#2b2620" strokeWidth="4" strokeLinecap="round" />
      <line x1="28" y1="64" x2="52" y2="64" stroke="#2b2620" strokeWidth="5" strokeLinecap="round" />
      <g stroke="#e5a000" strokeWidth="2.5" strokeLinecap="round">
        <line x1="14" y1="8" x2="14" y2="16" />
        <line x1="10" y1="12" x2="18" y2="12" />
        <line x1="66" y1="54" x2="66" y2="62" />
        <line x1="62" y1="58" x2="70" y2="58" />
      </g>
    </svg>
  );
}

export default function ResultModal({ open, won, title, subtitle, wpm, accuracy, correct, wrong, durationSec, onReplay, onHome }: Props) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          className="fixed inset-0 z-[60] grid place-items-center bg-ink/50 p-4 backdrop-blur-[2px]">
          <motion.div initial={{ scale: 0.7, rotate: -4, opacity: 0 }} animate={{ scale: 1, rotate: 0, opacity: 1 }} exit={{ scale: 0.8, opacity: 0 }}
            transition={{ type: 'spring', stiffness: 260, damping: 20 }}
            className="sketch w-full max-w-md bg-paper p-6 text-center shadow-[5px_6px_0_rgba(43,38,32,0.9)]">
            <div className="flex justify-center"><TrophyDoodle won={won} /></div>
            <h2 className={`font-hand text-4xl font-bold ${won ? 'text-leaf' : 'text-accent'}`}>{title}</h2>
            <p className="mt-1 font-bold text-ink/70">{subtitle}</p>
            <div className="mt-4 grid grid-cols-2 gap-2">
              <div className="sketch-sm bg-card p-3">
                <div className="flex items-center justify-center gap-1 text-xs font-bold text-ink/60"><Zap size={14} /> HIZ (WPM)</div>
                <div className="font-hand text-5xl font-bold text-ink">{wpm}</div>
              </div>
              <div className="sketch-sm bg-card p-3">
                <div className="flex items-center justify-center gap-1 text-xs font-bold text-ink/60"><Target size={14} /> DOĞRULUK</div>
                <div className="font-hand text-5xl font-bold text-ink">%{accuracy}</div>
              </div>
            </div>
            <div className="mt-2 grid grid-cols-3 gap-2 text-sm font-bold">
              <div className="rounded-xl border-2 border-dashed border-ink/40 p-2"><Keyboard size={14} className="mx-auto text-leaf" />{correct} doğru</div>
              <div className="rounded-xl border-2 border-dashed border-ink/40 p-2"><span className="text-accent">✕</span> {wrong} yanlış</div>
              <div className="rounded-xl border-2 border-dashed border-ink/40 p-2"><Timer size={14} className="mx-auto inline" /> {Math.round(durationSec)} sn</div>
            </div>
            <div className="mt-4 flex gap-2">
              <button onClick={onReplay} className="btn-sketch btn-primary flex-1"><RotateCcw size={18} /> Tekrar Oyna</button>
              <button onClick={onHome} className="btn-sketch flex-1"><Home size={18} /> Ana Sayfa</button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

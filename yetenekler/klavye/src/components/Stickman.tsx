import { useEffect, useRef, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';

export type Pose = 'idle' | 'punch' | 'kick' | 'hit' | 'ko' | 'win' | 'block';
export interface DamagePop { id: number; text: string }

interface Props {
  pose: Pose;
  flip?: boolean;
  color?: string;
  accent?: string;
  hitSignal?: number;
  damages?: DamagePop[];
  taunt?: string | null;
  dizzy?: boolean;
}

const ARM_F: Record<Pose, { rotate: number; x: number }> = {
  idle: { rotate: 0, x: 0 }, punch: { rotate: -78, x: 10 }, kick: { rotate: 25, x: 0 },
  hit: { rotate: 40, x: -8 }, ko: { rotate: 75, x: 0 }, win: { rotate: -155, x: 0 }, block: { rotate: -50, x: 4 },
};
const LEG_F: Record<Pose, { rotate: number }> = {
  idle: { rotate: 0 }, punch: { rotate: 0 }, kick: { rotate: -82 }, hit: { rotate: 8 },
  ko: { rotate: 55 }, win: { rotate: -18 }, block: { rotate: 0 },
};
const BODY_X: Record<Pose, number> = { idle: 0, punch: 10, kick: 6, hit: -10, ko: -6, win: 0, block: -3 };

export default function Stickman({ pose, flip = false, color = '#2b2620', accent = '#2f6fed', hitSignal = 0, damages = [], taunt = null, dizzy = false }: Props) {
  const [burst, setBurst] = useState(false);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    setBurst(true);
    const t = window.setTimeout(() => setBurst(false), 480);
    return () => window.clearTimeout(t);
  }, [hitSignal]);

  const armF = ARM_F[pose];
  const legF = LEG_F[pose];
  const fallen = pose === 'ko';
  const stringy = { stroke: color, strokeWidth: 5.5, strokeLinecap: 'round' as const, fill: 'none' };
  const BANG = 'G\u00DCM!';

  return (
    <div className="relative select-none" style={{ transform: flip ? 'scaleX(-1)' : undefined }}>
      <AnimatePresence>
        {taunt && (
          <motion.div key={taunt} initial={{ opacity: 0, y: 8, scale: 0.8 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0 }}
            className="absolute -top-12 left-1/2 z-20 -translate-x-1/2 whitespace-nowrap rounded-2xl border-2 border-ink bg-card px-3 py-1 font-hand text-xl font-bold"
            style={{ transform: flip ? 'scaleX(-1) translateX(50%)' : undefined }}>{taunt}</motion.div>
        )}
      </AnimatePresence>
      <div className="pointer-events-none absolute inset-x-0 top-6 z-20 flex justify-center">
        <AnimatePresence>
          {damages.map((d) => (
            <motion.span key={d.id} initial={{ opacity: 0, y: 10, scale: 0.6 }} animate={{ opacity: 1, y: -46, scale: 1.25 }} exit={{ opacity: 0 }} transition={{ duration: 0.7 }}
              className="absolute font-hand text-4xl font-bold text-accent" style={{ transform: flip ? 'scaleX(-1)' : undefined, textShadow: '2px 2px 0 #fff' }}>{d.text}</motion.span>
          ))}
        </AnimatePresence>
      </div>
      <motion.div
        animate={fallen ? { rotate: -72, y: 34 } : { rotate: 0, y: [0, -4, 0] }}
        transition={fallen ? { type: 'spring', stiffness: 200, damping: 16 } : { duration: 1.1, repeat: Infinity, ease: 'easeInOut' }}>
        <motion.svg viewBox="0 0 170 175" className="h-40 w-40 sm:h-52 sm:w-52" animate={{ x: BODY_X[pose] }} transition={{ type: 'spring', stiffness: 500, damping: 22 }}>
          <ellipse cx="82" cy="164" rx="34" ry="6" fill={color} opacity="0.15" />
          <motion.g style={{ x: 78, y: 102 }} animate={{ rotate: pose === 'kick' ? 12 : 0 }}>
            <line x1="0" y1="0" x2="-16" y2="54" {...stringy} opacity="0.55" />
          </motion.g>
          <motion.g style={{ x: 84, y: 102 }} animate={{ rotate: legF.rotate }} transition={{ type: 'spring', stiffness: 550, damping: 20 }}>
            <line x1="0" y1="0" x2="18" y2="54" {...stringy} />
          </motion.g>
          <line x1="81" y1="50" x2="81" y2="102" {...stringy} />
          <line x1="72" y1="98" x2="90" y2="96" stroke={accent} strokeWidth="6" strokeLinecap="round" />
          <motion.g style={{ x: 80, y: 62 }} animate={{ rotate: pose === 'punch' ? 20 : 0 }}>
            <line x1="0" y1="0" x2="-22" y2="24" {...stringy} opacity="0.55" />
          </motion.g>
          <motion.g style={{ x: 80, y: 62 }} animate={{ rotate: armF.rotate, x: 80 + armF.x }} transition={{ type: 'spring', stiffness: 600, damping: 19 }}>
            <line x1="0" y1="0" x2="26" y2="20" {...stringy} />
            <circle cx="28" cy="21" r="6" fill={color} />
          </motion.g>
          <circle cx="81" cy="32" r="17" {...stringy} />
          <line x1="64" y1="24" x2="98" y2="22" stroke={accent} strokeWidth="6" strokeLinecap="round" />
          <line x1="65" y1="24" x2="54" y2="34" stroke={accent} strokeWidth="3.5" strokeLinecap="round" />
          <line x1="65" y1="26" x2="57" y2="16" stroke={accent} strokeWidth="3.5" strokeLinecap="round" />
          {pose === 'hit' || pose === 'ko' || dizzy ? (
            <g stroke={color} strokeWidth="2.5" strokeLinecap="round">
              <line x1="82" y1="33" x2="88" y2="39" />
              <line x1="88" y1="33" x2="82" y2="39" />
            </g>
          ) : (
            <g>
              <circle cx="86" cy="35" r="2.4" fill={color} />
              <line x1="76" y1="20" x2="90" y2="18" stroke={color} strokeWidth="2.5" strokeLinecap="round" />
            </g>
          )}
          {pose === 'win' && (
            <g stroke="#e5a000" strokeWidth="3" strokeLinecap="round">
              <line x1="40" y1="30" x2="40" y2="42" />
              <line x1="34" y1="36" x2="46" y2="36" />
              <line x1="120" y1="18" x2="120" y2="30" />
              <line x1="114" y1="24" x2="126" y2="24" />
            </g>
          )}
        </motion.svg>
      </motion.div>
      <AnimatePresence>
        {burst && (
          <motion.svg key={`b${hitSignal}`} viewBox="0 0 100 100" className="absolute left-1/2 top-1/3 z-10 h-24 w-24 -translate-x-1/2 -translate-y-1/2"
            initial={{ scale: 0.3, rotate: -20, opacity: 0 }} animate={{ scale: 1.4, rotate: 8, opacity: 1 }} exit={{ scale: 1.8, opacity: 0 }} transition={{ duration: 0.28 }}>
            <polygon points="50,2 60,32 92,22 68,44 96,58 62,58 66,92 50,62 34,92 38,58 4,58 32,44 8,22 40,32" fill="#ffd43b" stroke="#2b2620" strokeWidth="3" strokeLinejoin="round" />
            <text x="50" y="58" textAnchor="middle" fontSize="20" fontWeight="900" fill="#d64545" fontFamily="Caveat, cursive">{BANG}</text>
          </motion.svg>
        )}
      </AnimatePresence>
    </div>
  );
}

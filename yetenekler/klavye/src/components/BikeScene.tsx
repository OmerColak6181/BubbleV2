import { motion } from 'framer-motion';

interface Props {
  playerProg: number;
  botProg: number;
  playerSpeed: number;
  botSpeed: number;
  botName: string;
  finished: boolean;
}

function Cyclist({ color, shirt, speed, name }: { color: string; shirt: string; speed: number; name: string }) {
  const spin = `${Math.max(0.22, 1.1 - speed * 0.14)}s`;
  const s = { stroke: color, strokeWidth: 4, strokeLinecap: 'round' as const, fill: 'none' };
  return (
    <div className="relative">
      <span className="absolute -top-6 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full border-2 border-ink bg-card px-2 font-hand text-lg font-bold leading-tight">{name}</span>
      <motion.div animate={{ y: [0, -2.5, 0] }} transition={{ duration: 0.45, repeat: Infinity, ease: 'easeInOut' }}>
        <svg viewBox="0 0 130 100" className="h-24 w-32 sm:h-28 sm:w-36">
          {speed > 2.5 && (
            <g stroke={color} strokeWidth="3" strokeLinecap="round" opacity="0.5">
              <line x1="2" y1="55" x2="18" y2="55" />
              <line x1="0" y1="66" x2="14" y2="66" />
              <line x1="4" y1="77" x2="16" y2="77" />
            </g>
          )}
          {[30, 92].map((cx) => (
            <g key={cx}>
              <circle cx={cx} cy={72} r={18} {...s} />
              <g className="wheel-spin" style={{ transformOrigin: `${cx}px 72px`, animationDuration: spin }}>
                <line x1={cx - 15} y1={72} x2={cx + 15} y2={72} {...s} strokeWidth={2.5} />
                <line x1={cx} y1={57} x2={cx} y2={87} {...s} strokeWidth={2.5} />
                <line x1={cx - 11} y1={61} x2={cx + 11} y2={83} {...s} strokeWidth={2.5} />
                <line x1={cx - 11} y1={83} x2={cx + 11} y2={61} {...s} strokeWidth={2.5} />
              </g>
              <circle cx={cx} cy={72} r={3} fill={color} />
            </g>
          ))}
          <line x1="30" y1="72" x2="62" y2="48" {...s} />
          <line x1="92" y1="72" x2="62" y2="48" {...s} />
          <line x1="62" y1="48" x2="92" y2="44" {...s} />
          <line x1="92" y1="44" x2="100" y2="34" {...s} />
          <line x1="56" y1="44" x2="68" y2="44" {...s} />
          <line x1="62" y1="44" x2="76" y2="24" stroke={shirt} strokeWidth={7} strokeLinecap="round" />
          <line x1="76" y1="26" x2="99" y2="36" {...s} />
          <line x1="62" y1="46" x2="48" y2="60" {...s} />
          <line x1="48" y1="60" x2="56" y2="74" {...s} />
          <line x1="62" y1="46" x2="76" y2="58" {...s} />
          <line x1="76" y1="58" x2="70" y2="74" {...s} />
          <circle cx="80" cy="14" r={9} {...s} />
          <line x1="71" y1="10" x2="89" y2="8" stroke={shirt} strokeWidth={4} strokeLinecap="round" />
        </svg>
      </motion.div>
    </div>
  );
}

const TREES = [4, 22, 41, 58, 76, 93];
function lanePos(base: number, prog: number): number {
  const v = ((base - prog * 260) % 120 + 120) % 120;
  return v - 10;
}

const FINISH_TXT = 'B\u0130T\u0130\u015E';
const YOU_PCT = 'Sen';

export default function BikeScene({ playerProg, botProg, playerSpeed, botSpeed, botName, finished }: Props) {
  const pc = Math.min(1, Math.max(0, playerProg));
  const bc = Math.min(1, Math.max(0, botProg));
  return (
    <div className="sketch relative overflow-hidden bg-[#fdf6e3] shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
      <svg viewBox="0 0 800 120" className="absolute inset-x-0 top-0 h-28 w-full" preserveAspectRatio="none">
        <circle cx="700" cy="34" r="24" fill="#ffd43b" stroke="#2b2620" strokeWidth="3" />
        {[[120, 30], [340, 52], [540, 26]].map(([x, y], i) => (
          <g key={i} stroke="#2b2620" strokeWidth="2.5" fill="#fff" opacity="0.9">
            <ellipse cx={x} cy={y} rx="30" ry="12" />
            <ellipse cx={x + 22} cy={y + 3} rx="22" ry="10" />
          </g>
        ))}
        <path d="M0,110 L120,50 L230,110 L360,40 L500,110 L640,60 L800,110 L800,120 L0,120 Z" fill="none" stroke="#2b2620" strokeWidth="3" strokeLinejoin="round" opacity="0.55" />
      </svg>
      <div className="absolute inset-x-0 top-16 h-16">
        {TREES.map((t, i) => (
          <svg key={i} viewBox="0 0 40 60" className="absolute h-14 w-10 transition-[left] duration-150" style={{ left: `${lanePos(t, pc)}%` }}>
            <line x1="20" y1="34" x2="20" y2="58" stroke="#2b2620" strokeWidth="4" strokeLinecap="round" />
            <circle cx="20" cy="22" r="16" fill="#69b36c" stroke="#2b2620" strokeWidth="3" />
            <circle cx="13" cy="17" r="5" fill="#8fce91" />
          </svg>
        ))}
      </div>
      <div className="absolute right-2 top-24 z-10 flex flex-col items-center">
        <svg viewBox="0 0 30 70" className="h-24 w-8">
          <line x1="6" y1="2" x2="6" y2="68" stroke="#2b2620" strokeWidth="3.5" strokeLinecap="round" />
          <rect x="6" y="4" width="22" height="16" fill="#fff" stroke="#2b2620" strokeWidth="2.5" />
          <rect x="6" y="4" width="7" height="5" fill="#2b2620" />
          <rect x="20" y="4" width="8" height="5" fill="#2b2620" />
          <rect x="13" y="9" width="7" height="5" fill="#2b2620" />
          <rect x="6" y="14" width="7" height="6" fill="#2b2620" />
          <rect x="20" y="14" width="8" height="6" fill="#2b2620" />
        </svg>
        <span className="font-hand text-lg font-bold">{FINISH_TXT}</span>
      </div>
      <div className="relative mt-28 space-y-1 px-2 pb-3 sm:mt-32">
        <div className="relative h-28 sm:h-32 rounded-2xl border-[2.5px] border-dashed border-ink/50 bg-[#f3e9d2]">
          <span className="absolute left-2 top-1 rounded-full bg-ink px-2 py-0.5 text-[11px] font-bold text-paper">SEN</span>
          <div className="absolute bottom-0 transition-[left] duration-150 ease-linear" style={{ left: `calc(${pc * 78}% + 8px)` }}>
            <Cyclist color="#2b2620" shirt="#2f6fed" speed={finished ? 0 : playerSpeed} name={YOU_PCT} />
          </div>
        </div>
        <div className="relative h-28 sm:h-32 rounded-2xl border-[2.5px] border-dashed border-ink/50 bg-[#eee2c8]">
          <span className="absolute left-2 top-1 rounded-full bg-accent px-2 py-0.5 text-[11px] font-bold text-white">RAKİP</span>
          <div className="absolute bottom-0 transition-[left] duration-150 ease-linear" style={{ left: `calc(${bc * 78}% + 8px)` }}>
            <Cyclist color="#5c1a1a" shirt="#d64545" speed={finished ? 0 : botSpeed} name={botName} />
          </div>
        </div>
        <div className="flex items-center justify-between px-1 pt-1 font-hand text-xl font-bold">
          <span className="text-[#2f6fed]">Sen: %{Math.round(pc * 100)}</span>
          <span className="text-accent">{botName}: %{Math.round(bc * 100)}</span>
        </div>
      </div>
    </div>
  );
}

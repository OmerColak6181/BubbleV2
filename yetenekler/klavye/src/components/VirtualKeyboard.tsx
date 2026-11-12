import { useMemo } from 'react';
import { CODE_ROWS, SPACE_CODE, BUMP_CODES, LAYOUT_MAPS, FINGER_TR, FINGER_COLORS, getCodeForChar, getFingerForCode, type FingerId, type LayoutId } from '../lib/keyboardLayouts';

interface Props { layout: LayoutId; nextChar?: string | null; lastCode?: string | null; showLegend?: boolean; compact?: boolean; }
const LEGEND_ORDER: FingerId[] = ['lpinky', 'lring', 'lmiddle', 'lindex', 'thumb', 'rindex', 'rmiddle', 'rring', 'rpinky'];
const ROW_OFFSETS = ['pl-0', 'pl-3 sm:pl-6', 'pl-5 sm:pl-10', 'pl-8 sm:pl-16'];

export default function VirtualKeyboard({ layout, nextChar = null, lastCode = null, showLegend = true, compact = false }: Props) {
  const nextCode = useMemo(() => (nextChar ? getCodeForChar(nextChar, layout) : null), [nextChar, layout]);
  const chars = LAYOUT_MAPS[layout];
  return (
    <div className="w-full">
      <div className={`sketch-sm bg-card/80 p-2 sm:p-3 ${compact ? 'p-1.5 sm:p-2' : ''}`}>
        {CODE_ROWS.map((row, ri) => (
          <div key={ri} className={`flex gap-1 sm:gap-1.5 ${ROW_OFFSETS[ri] ?? ''} ${ri > 0 ? 'mt-1 sm:mt-1.5' : ''}`}>
            {row.map((code) => {
              const ch = chars[code] ?? '';
              const finger = getFingerForCode(code);
              const color = FINGER_COLORS[finger];
              const isNext = nextCode === code;
              const isLast = lastCode === code;
              return (
                <div key={code}
                  className={`relative flex flex-1 items-center justify-center rounded-md border-2 font-bold transition-all duration-75 ${compact ? 'h-7 text-xs sm:h-8 sm:text-sm' : 'h-8 text-sm sm:h-11 sm:text-lg'} ${isNext ? 'z-10 -translate-y-1 scale-110 shadow-[0_0_0_3px_rgba(43,38,32,0.85)]' : ''} ${isLast ? 'scale-95' : ''}`}
                  style={{ borderColor: color, backgroundColor: isNext ? color : `${color}1f`, color: isNext ? '#fff' : '#2b2620' }}>
                  {ch}
                  {BUMP_CODES.includes(code) && (<span className="absolute bottom-0.5 h-1 w-3 rounded-full" style={{ backgroundColor: isNext ? '#fff' : color }} />)}
                </div>
              );
            })}
          </div>
        ))}
        <div className="mt-1 flex gap-1 px-6 sm:mt-1.5 sm:gap-1.5 sm:px-16">
          <div className={`flex flex-1 items-center justify-center rounded-md border-2 text-xs sm:text-sm font-bold transition-all ${compact ? 'h-7' : 'h-8 sm:h-10'} ${nextCode === SPACE_CODE ? 'scale-105 text-white shadow-[0_0_0_3px_rgba(43,38,32,0.85)]' : ''} ${lastCode === SPACE_CODE ? 'scale-95' : ''}`}
            style={{ borderColor: FINGER_COLORS.thumb, backgroundColor: nextCode === SPACE_CODE ? FINGER_COLORS.thumb : `${FINGER_COLORS.thumb}1f` }}>BOŞLUK</div>
        </div>
      </div>
      {showLegend && (
        <div className="mt-2 flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
          {LEGEND_ORDER.map((f) => (
            <span key={f} className="flex items-center gap-1 text-[11px] sm:text-xs font-bold text-ink/70">
              <span className="inline-block h-3 w-3 rounded-sm border border-ink/50" style={{ backgroundColor: FINGER_COLORS[f] }} />{FINGER_TR[f]}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export interface DayStat { date: string; games: number; bestWpm: number; wpmSum: number; accSum: number; }
const KEY = 'opa_history_v1';
const LKEY = 'opa_lessons_v1';
function today(): string { return new Date().toISOString().slice(0, 10); }
export function recordLocalResult(wpm: number, acc: number): void {
  try {
    const raw = localStorage.getItem(KEY);
    const hist: Record<string, DayStat> = raw ? JSON.parse(raw) : {};
    const d = today();
    const cur = hist[d] ?? { date: d, games: 0, bestWpm: 0, wpmSum: 0, accSum: 0 };
    cur.games += 1;
    cur.bestWpm = Math.max(cur.bestWpm, Math.round(wpm));
    cur.wpmSum += wpm; cur.accSum += acc;
    hist[d] = cur;
    const keys = Object.keys(hist).sort().slice(-60);
    const trimmed: Record<string, DayStat> = {};
    for (const k of keys) trimmed[k] = hist[k];
    localStorage.setItem(KEY, JSON.stringify(trimmed));
  } catch { /* ignore */ }
}
export function getHistory(days = 14): DayStat[] {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return [];
    const hist: Record<string, DayStat> = JSON.parse(raw);
    return Object.values(hist).sort((a, b) => a.date.localeCompare(b.date)).slice(-days);
  } catch { return []; }
}
export function getTotals(): { games: number; bestWpm: number; avgAcc: number; todayGames: number } {
  const hist = getHistory(365);
  let games = 0, best = 0, accSum = 0, todayGames = 0;
  const d = today();
  for (const h of hist) { games += h.games; best = Math.max(best, h.bestWpm); accSum += h.accSum; if (h.date === d) todayGames = h.games; }
  return { games, bestWpm: best, avgAcc: games ? accSum / games : 0, todayGames };
}
export function getLessonDone(): Record<string, boolean> {
  try { const raw = localStorage.getItem(LKEY); return raw ? JSON.parse(raw) : {}; } catch { return {}; }
}
export function setLessonDone(key: string): void {
  try { const cur = getLessonDone(); cur[key] = true; localStorage.setItem(LKEY, JSON.stringify(cur)); } catch { /* ignore */ }
}
export function clearHistory(): void { try { localStorage.removeItem(KEY); } catch { /* ignore */ } }

import { useEffect, useState } from 'react';
import { Trophy, Trash2, LoaderCircle, Flame, Target, Zap, Gamepad2 } from 'lucide-react';
import { getHistory, getTotals, clearHistory } from '../lib/progress';
import { fetchResults, type GameResult } from '../lib/api';
import { sfx } from '../lib/sound';

export default function Progress() {
  const [hist, setHist] = useState(getHistory(14));
  const [totals, setTotals] = useState(getTotals());
  const [remote, setRemote] = useState<GameResult[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchResults(20)
      .then(setRemote)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const maxWpm = Math.max(10, ...hist.map((h) => h.bestWpm));

  const reset = () => {
    if (!window.confirm('Günlük geçmiş silinsin mi?')) return;
    clearHistory();
    setHist(getHistory(14));
    setTotals(getTotals());
    sfx.click();
  };

  return (
    <div className="mx-auto max-w-6xl px-3 py-4 sm:px-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="grid h-10 w-10 place-items-center rounded-xl border-2 border-ink bg-sun"><Trophy size={20} /></span>
        <h1 className="font-hand text-4xl font-bold">İlerleme Kaydı</h1>
        <button onClick={reset} className="btn-sketch ml-auto !text-lg !py-1.5"><Trash2 size={16} /> Geçmişi Temizle</button>
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        {[
          { icon: Gamepad2, label: 'TOPLAM OYUN', value: String(totals.games), bg: 'bg-sky2' },
          { icon: Zap, label: 'EN İYİ WPM', value: String(totals.bestWpm), bg: 'bg-accent' },
          { icon: Target, label: 'ORT. DOĞRULUK', value: `%${Math.round(totals.avgAcc)}`, bg: 'bg-leaf' },
          { icon: Flame, label: 'BUGÜN', value: `${totals.todayGames} oyun`, bg: 'bg-sun' },
        ].map(({ icon: Icon, label, value, bg }) => (
          <div key={label} className="sketch-sm bg-card flex items-center gap-3 p-3">
            <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl border-2 border-ink text-white ${bg}`}><Icon size={22} /></span>
            <span><span className="block text-[11px] font-bold text-ink/60">{label}</span><span className="font-hand text-3xl font-bold leading-none">{value}</span></span>
          </div>
        ))}
      </div>

      <div className="sketch bg-card mt-4 p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
        <h2 className="font-hand text-3xl font-bold">Son 14 gün: en iyi WPM</h2>
        {hist.length === 0 ? (
          <p className="py-6 text-center font-bold text-ink/50">Henüz kayıt yok. Bir oyun oyna, grafiğin burada canlansın!</p>
        ) : (
          <div className="mt-3 flex h-44 items-end gap-1.5 sm:gap-2.5">
            {hist.map((h) => (
              <div key={h.date} className="flex flex-1 flex-col items-center gap-1">
                <span className="font-hand text-lg font-bold leading-none">{h.bestWpm}</span>
                <div className="flex w-full items-end justify-center rounded-t-lg border-2 border-b-0 border-ink bg-gradient-to-t from-sun to-accent" style={{ height: `${Math.max(8, (h.bestWpm / maxWpm) * 120)}px` }} />
                <span className="text-[10px] font-bold text-ink/60">{h.date.slice(5)}</span>
              </div>
            ))}
          </div>
        )}
        <p className="mt-2 text-xs font-bold text-ink/50">Bu grafik bu cihazdaki tarayıcıda saklanır (localStorage). Aşağıdaki tablo ise sunucuya kaydedilen son oyunlardır.</p>
      </div>

      <div className="sketch bg-card mt-4 p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
        <h2 className="font-hand text-3xl font-bold">Sunucudaki son oyunlar</h2>
        {loading ? (
          <div className="flex items-center gap-2 py-6 font-hand text-2xl font-bold text-ink/60"><LoaderCircle className="animate-spin" /> Yükleniyor...</div>
        ) : remote.length === 0 ? (
          <p className="py-4 font-bold text-ink/50">Henüz kaydedilmiş oyun yok.</p>
        ) : (
          <div className="mt-2 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm font-bold">
              <thead>
                <tr className="border-b-[2.5px] border-ink font-hand text-xl">
                  <th className="py-1">Oyun</th><th>Düzen</th><th>WPM</th><th>Doğruluk</th><th>Doğru/Yanlış</th><th>Süre</th><th>Zorluk</th>
                </tr>
              </thead>
              <tbody>
                {remote.map((r) => (
                  <tr key={r.id} className="border-b border-dashed border-ink/25">
                    <td className="py-1.5">{r.game_type === 'fight' ? 'Dövüş' : r.game_type === 'race' ? 'Yarış' : r.game_type}</td>
                    <td><span className="rounded bg-sun px-1.5">{r.layout}</span></td>
                    <td className="font-hand text-2xl">{r.wpm}</td>
                    <td>%{r.accuracy}</td>
                    <td>{r.correct_chars}/{r.wrong_chars}</td>
                    <td>{Math.round(r.duration_sec)} sn</td>
                    <td>{r.difficulty}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

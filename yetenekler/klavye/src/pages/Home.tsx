import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { Swords, Bike, GraduationCap, Trophy, Keyboard, Zap, Target, Info } from 'lucide-react';
import { motion } from 'framer-motion';
import { useApp } from '../context/AppContext';
import { getTotals } from '../lib/progress';
import DesktopNotice from '../components/DesktopNotice';
import { sfx } from '../lib/sound';

export default function Home() {
  const { layout } = useApp();
  const totals = useMemo(() => getTotals(), []);
  return (
    <div className="mx-auto max-w-6xl px-3 py-6 sm:px-4">
      <DesktopNotice />
      <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, x: 0, y: 0 }} className="sketch note-tape bg-card p-5 text-center sm:p-8 shadow-[4px_5px_0_rgba(43,38,32,0.9)]">
        <p className="font-hand text-2xl text-accent font-bold">Q ve F klavyeyle on parmak yazmayı oyunla öğren!</p>
        <h1 className="font-hand text-5xl sm:text-7xl font-bold leading-tight">Yazarak Dövüş, Yazarak Yarış!</h1>
        <p className="mx-auto mt-2 max-w-2xl font-bold text-ink/70">
          Şu an <span className="rounded bg-sun px-2 py-0.5 border border-ink">{layout} düzeni</span> ile çalışıyorsun.
          Fiziksel klavyen Q olsa bile F seçeneğinde site F gibi davranır: tuş konumların otomatik eşlenir,
          işletim sisteminde ayar değiştirmene gerek yok.
        </p>
        <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
          <Link to="/dovus" onClick={() => sfx.click()} className="btn-sketch btn-primary"><Swords size={20} /> Hemen Dövüşe Başla</Link>
          <Link to="/ogret" onClick={() => sfx.click()} className="btn-sketch"><GraduationCap size={20} /> Önce Öğret</Link>
        </div>
      </motion.div>

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <motion.div initial={{ opacity: 0, x: -16 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.1 }} className="sketch bg-card p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
          <div className="flex items-center gap-2">
            <span className="grid h-11 w-11 place-items-center rounded-xl border-2 border-ink bg-accent text-white"><Swords size={22} /></span>
            <h2 className="font-hand text-3xl font-bold">Çöp Adam Dövüşü</h2>
          </div>
          <p className="mt-2 font-bold text-ink/70">Doğru yazdıkça rakibe yumruk ve tekme at, canını bitir. Yanlış tuş saldırıyı bozar ve rakibe küçük can kazandırır. Hızlı ve dikkatli ol!</p>
          <ul className="mt-2 space-y-1 text-sm font-bold text-ink/70">
            <li className="flex gap-2"><Zap size={16} className="text-accent" /> Kelime havuzu veya kendi metninle oyna</li>
            <li className="flex gap-2"><Target size={16} className="text-accent" /> Oyun sonu WPM + doğruluk raporu</li>
          </ul>
          <Link to="/dovus" onClick={() => sfx.click()} className="btn-sketch btn-primary mt-3 w-full">Oyuna Git</Link>
        </motion.div>
        <motion.div initial={{ opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.15 }} className="sketch bg-card p-5 shadow-[3px_4px_0_rgba(43,38,32,0.9)]">
          <div className="flex items-center gap-2">
            <span className="grid h-11 w-11 place-items-center rounded-xl border-2 border-ink bg-sky2 text-white"><Bike size={22} /></span>
            <h2 className="font-hand text-3xl font-bold">Bisiklet Yarışı</h2>
          </div>
          <p className="mt-2 font-bold text-ink/70">Rakip bot senin hızına göre ayarlanır: ne çok kolay ne imkânsız. Doğru tuşlarla hızlan, yanlış tuşta yavaşla. Bitiş çizgisine önce ulaş!</p>
          <ul className="mt-2 space-y-1 text-sm font-bold text-ink/70">
            <li className="flex gap-2"><Zap size={16} className="text-sky2" /> Adaptif bot: başa baş yarış hissi</li>
            <li className="flex gap-2"><Keyboard size={16} className="text-sky2" /> Kayan kelime penceresiyle akıcı yarış</li>
          </ul>
          <Link to="/yaris" onClick={() => sfx.click()} className="btn-sketch btn-blue mt-3 w-full">Yarışa Git</Link>
        </motion.div>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-3">
        <div className="sketch-sm bg-card p-4">
          <div className="flex items-center gap-2 font-hand text-2xl font-bold"><GraduationCap size={22} className="text-leaf" /> Öğret Modu</div>
          <p className="text-sm font-bold text-ink/70">Satır satır dersler, parmak pozisyonu anlatımı ve renkli sanal klavye. Q ve F için ayrı müfredat.</p>
          <Link to="/ogret" onClick={() => sfx.click()} className="btn-sketch btn-leaf mt-2 w-full !text-lg">Derslere Bak</Link>
        </div>
        <div className="sketch-sm bg-card p-4">
          <div className="flex items-center gap-2 font-hand text-2xl font-bold"><Trophy size={22} className="text-sun" /> İlerlemen</div>
          <div className="mt-2 grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg border-2 border-dashed border-ink/40 p-1"><div className="font-hand text-3xl font-bold">{totals.games}</div><div className="text-[11px] font-bold text-ink/60">OYUN</div></div>
            <div className="rounded-lg border-2 border-dashed border-ink/40 p-1"><div className="font-hand text-3xl font-bold">{totals.bestWpm}</div><div className="text-[11px] font-bold text-ink/60">EN İYİ WPM</div></div>
            <div className="rounded-lg border-2 border-dashed border-ink/40 p-1"><div className="font-hand text-3xl font-bold">%{Math.round(totals.avgAcc)}</div><div className="text-[11px] font-bold text-ink/60">ORT. DOĞRULUK</div></div>
          </div>
          <Link to="/ilerleme" onClick={() => sfx.click()} className="btn-sketch mt-2 w-full !text-lg">Detaylı İstatistik</Link>
        </div>
        <div className="sketch-sm bg-[#fff4d6] p-4">
          <div className="flex items-center gap-2 font-hand text-2xl font-bold"><Info size={22} className="text-accent" /> Nasıl Oynanır?</div>
          <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm font-bold text-ink/70">
            <li>Sağ üstten Q veya F seç.</li>
            <li>Oyunu seç, zorluğu ayarla.</li>
            <li>Ekrandaki metni fiziksel klavyenle yaz.</li>
            <li>Sanal klavyedeki renk parmağını gösterir.</li>
          </ol>
        </div>
      </div>
    </div>
  );
}

import { Link, NavLink } from 'react-router-dom';
import { Volume2, VolumeX, Swords, Bike, GraduationCap, Trophy, Gamepad2, Keyboard } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { sfx } from '../lib/sound';

const LINKS = [
  { to: '/', label: 'Oyunlar', icon: Gamepad2, end: true },
  { to: '/dovus', label: 'Çöp Adam Dövüşü', icon: Swords, end: false },
  { to: '/yaris', label: 'Bisiklet Yarışı', icon: Bike, end: false },
  { to: '/ogret', label: 'Öğret', icon: GraduationCap, end: false },
  { to: '/ilerleme', label: 'İlerleme', icon: Trophy, end: false },
];

export default function Navbar() {
  const { layout, setLayout, soundOn, toggleSound } = useApp();
  return (
    <header className="sticky top-0 z-50 border-b-[3px] border-ink/80 bg-paper/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-3 py-2 sm:px-4">
        <Link to="/" className="flex items-center gap-2" onClick={() => sfx.click()}>
          <span className="grid h-10 w-10 place-items-center rounded-xl border-[2.5px] border-ink bg-card font-hand text-2xl font-bold text-accent shadow-[2px_2px_0_rgba(43,38,32,0.9)]">10</span>
          <span className="font-hand text-2xl font-bold leading-none sm:text-3xl">On Parmak <span className="text-accent">Arenası</span></span>
        </Link>
        <nav className="order-3 flex w-full items-center gap-1 overflow-x-auto pb-1 lg:order-2 lg:w-auto lg:flex-1 lg:justify-center lg:pb-0">
          {LINKS.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} onClick={() => sfx.click()}
              className={({ isActive }) => `flex shrink-0 items-center gap-1.5 rounded-full border-2 px-3 py-1 text-sm font-bold transition-all ${isActive ? 'border-ink bg-ink text-paper shadow-[2px_2px_0_rgba(43,38,32,0.35)]' : 'border-transparent hover:border-ink/40 hover:bg-card'}`}>
              <Icon size={16} />{label}
            </NavLink>
          ))}
        </nav>
        <div className="order-2 ml-auto flex items-center gap-2 lg:order-3 lg:ml-0">
          <div className="flex items-center gap-1 rounded-full border-[2.5px] border-ink bg-card p-1 shadow-[2px_2px_0_rgba(43,38,32,0.9)]">
            <Keyboard size={16} className="ml-1 text-ink/60" />
            {(['Q', 'F'] as const).map((l) => (
              <button key={l} onClick={() => { setLayout(l); sfx.click(); }}
                className={`h-8 w-10 rounded-full font-hand text-xl font-bold transition-all ${layout === l ? 'bg-accent text-white shadow' : 'text-ink/50 hover:text-ink'}`}
                title={l === 'Q' ? 'Türkçe Q düzeni' : 'Türkçe F düzeni'}>{l}</button>
            ))}
          </div>
          <button onClick={toggleSound} className="grid h-10 w-10 place-items-center rounded-full border-[2.5px] border-ink bg-card shadow-[2px_2px_0_rgba(43,38,32,0.9)] transition-transform hover:-translate-y-0.5" title={soundOn ? 'Sesi kapat' : 'Sesi aç'}>
            {soundOn ? <Volume2 size={18} /> : <VolumeX size={18} />}
          </button>
        </div>
      </div>
    </header>
  );
}

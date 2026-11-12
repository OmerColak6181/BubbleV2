import { BrowserRouter, Routes, Route, Link } from 'react-router-dom';
import { AppProvider } from './context/AppContext';
import Navbar from './components/Navbar';
import Home from './pages/Home';
import Fight from './pages/Fight';
import Race from './pages/Race';
import Learn from './pages/Learn';
import Progress from './pages/Progress';

function Footer() {
  return (
    <footer className="mt-8 border-t-[3px] border-ink/80 bg-card/60 py-4">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-center gap-x-4 gap-y-1 px-3 text-sm font-bold text-ink/60">
        <span className="font-hand text-xl text-ink">On Parmak Arenası</span>
        <Link to="/dovus" className="hover:text-accent">Dövüş</Link>
        <Link to="/yaris" className="hover:text-accent">Yarış</Link>
        <Link to="/ogret" className="hover:text-accent">Öğret</Link>
        <Link to="/ilerleme" className="hover:text-accent">İlerleme</Link>
        <span>Masaüstü + fiziksel klavye önerilir.</span>
      </div>
    </footer>
  );
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <div className="flex min-h-screen flex-col">
          <Navbar />
          <main className="flex-1">
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/dovus" element={<Fight />} />
              <Route path="/yaris" element={<Race />} />
              <Route path="/ogret" element={<Learn />} />
              <Route path="/ilerleme" element={<Progress />} />
              <Route path="*" element={<Home />} />
            </Routes>
          </main>
          <Footer />
        </div>
      </BrowserRouter>
    </AppProvider>
  );
}

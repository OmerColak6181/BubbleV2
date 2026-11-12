import { createContext, useContext, useState, type ReactNode } from 'react';
import type { LayoutId } from '../lib/keyboardLayouts';
import { isSoundEnabled, setSoundEnabled } from '../lib/sound';
interface AppState { layout: LayoutId; setLayout: (l: LayoutId) => void; soundOn: boolean; toggleSound: () => void; }
const Ctx = createContext<AppState | null>(null);
export function AppProvider({ children }: { children: ReactNode }) {
  const [layout, setLayoutState] = useState<LayoutId>(() => {
    try { return (localStorage.getItem('opa_layout') as LayoutId) === 'F' ? 'F' : 'Q'; } catch { return 'Q'; }
  });
  const [soundOn, setSoundOn] = useState<boolean>(() => isSoundEnabled());
  const setLayout = (l: LayoutId) => { setLayoutState(l); try { localStorage.setItem('opa_layout', l); } catch { /* ignore */ } };
  const toggleSound = () => { const v = !soundOn; setSoundOn(v); setSoundEnabled(v); };
  return <Ctx.Provider value={{ layout, setLayout, soundOn, toggleSound }}>{children}</Ctx.Provider>;
}
export function useApp(): AppState {
  const c = useContext(Ctx);
  if (!c) throw new Error('useApp must be used within AppProvider');
  return c;
}

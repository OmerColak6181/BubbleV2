let ctx: AudioContext | null = null;
let enabled = true;
try { enabled = localStorage.getItem('opa_sound') !== 'off'; } catch { enabled = true; }

export const isSoundEnabled = () => enabled;
export function setSoundEnabled(v: boolean) {
  enabled = v;
  try { localStorage.setItem('opa_sound', v ? 'on' : 'off'); } catch { /* ignore */ }
}

function ac(): AudioContext | null {
  try {
    if (!ctx) {
      const AC = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      ctx = new AC();
    }
    if (ctx.state === 'suspended') void ctx.resume();
    return ctx;
  } catch { return null; }
}

function tone(freq: number, dur: number, type: OscillatorType = 'triangle', vol = 0.12, when = 0) {
  if (!enabled) return;
  const c = ac();
  if (!c) return;
  try {
    const o = c.createOscillator();
    const g = c.createGain();
    o.type = type;
    o.frequency.value = freq;
    const t = c.currentTime + when;
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.0008, t + dur);
    o.connect(g); g.connect(c.destination);
    o.start(t); o.stop(t + dur + 0.03);
  } catch { /* ignore */ }
}

function noise(dur = 0.12, vol = 0.25, when = 0) {
  if (!enabled) return;
  const c = ac();
  if (!c) return;
  try {
    const len = Math.floor(c.sampleRate * dur);
    const buf = c.createBuffer(1, len, c.sampleRate);
    const d = buf.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / len);
    const src = c.createBufferSource();
    src.buffer = buf;
    const g = c.createGain();
    g.gain.value = vol;
    src.connect(g); g.connect(c.destination);
    src.start(c.currentTime + when);
  } catch { /* ignore */ }
}

export const sfx = {
  key() { tone(560 + Math.random() * 220, 0.045, 'triangle', 0.07); },
  error() { tone(150, 0.16, 'sawtooth', 0.1); tone(110, 0.18, 'square', 0.06, 0.02); },
  punch() { noise(0.1, 0.3); tone(130, 0.1, 'square', 0.14); },
  heavyHit() { noise(0.18, 0.32); tone(85, 0.22, 'square', 0.16); },
  block() { tone(320, 0.07, 'square', 0.09); },
  win() { [523, 659, 784, 1047, 1319].forEach((f, i) => tone(f, 0.22, 'triangle', 0.13, i * 0.11)); },
  lose() { [392, 330, 262, 196].forEach((f, i) => tone(f, 0.26, 'sawtooth', 0.08, i * 0.16)); },
  click() { tone(440, 0.05, 'triangle', 0.08); },
  whistle() { tone(2100, 0.22, 'sine', 0.1); tone(2600, 0.35, 'sine', 0.1, 0.2); },
};

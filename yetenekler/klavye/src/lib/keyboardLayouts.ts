export type LayoutId = 'Q' | 'F';
export type FingerId =
  | 'lpinky' | 'lring' | 'lmiddle' | 'lindex'
  | 'rindex' | 'rmiddle' | 'rring' | 'rpinky' | 'thumb';

export const FINGER_TR: Record<FingerId, string> = {
  lpinky: 'Sol Serçe',
  lring: 'Sol Yüzük',
  lmiddle: 'Sol Orta',
  lindex: 'Sol İşaret',
  rindex: 'Sağ İşaret',
  rmiddle: 'Sağ Orta',
  rring: 'Sağ Yüzük',
  rpinky: 'Sağ Serçe',
  thumb: 'Başparmak',
};

export const FINGER_COLORS: Record<FingerId, string> = {
  lpinky: '#e5484d',
  lring: '#f76b15',
  lmiddle: '#e5a000',
  lindex: '#46a758',
  rindex: '#0090ff',
  rmiddle: '#6e56cf',
  rring: '#d6409f',
  rpinky: '#12a594',
  thumb: '#8b8d98',
};

// Fiziksel tuş konumları (event.code), satır satır. Q donanım dizilimi referanstır.
export const CODE_ROWS: string[][] = [
  ['Digit1', 'Digit2', 'Digit3', 'Digit4', 'Digit5', 'Digit6', 'Digit7', 'Digit8', 'Digit9', 'Digit0', 'Minus', 'Equal'],
  ['KeyQ', 'KeyW', 'KeyE', 'KeyR', 'KeyT', 'KeyY', 'KeyU', 'KeyI', 'KeyO', 'KeyP', 'BracketLeft', 'BracketRight'],
  ['KeyA', 'KeyS', 'KeyD', 'KeyF', 'KeyG', 'KeyH', 'KeyJ', 'KeyK', 'KeyL', 'Semicolon', 'Quote', 'Backslash'],
  ['KeyZ', 'KeyX', 'KeyC', 'KeyV', 'KeyB', 'KeyN', 'KeyM', 'Comma', 'Period', 'Slash'],
];

export const SPACE_CODE = 'Space';

// Türkçe Q düzeni: fiziksel konum -> karakter
const Q_MAP: Record<string, string> = {
  Digit1: '1', Digit2: '2', Digit3: '3', Digit4: '4', Digit5: '5',
  Digit6: '6', Digit7: '7', Digit8: '8', Digit9: '9', Digit0: '0',
  Minus: '-', Equal: '=',
  KeyQ: 'q', KeyW: 'w', KeyE: 'e', KeyR: 'r', KeyT: 't', KeyY: 'y',
  KeyU: 'u', KeyI: 'ı', KeyO: 'o', KeyP: 'p', BracketLeft: 'ğ', BracketRight: 'ü',
  KeyA: 'a', KeyS: 's', KeyD: 'd', KeyF: 'f', KeyG: 'g', KeyH: 'h',
  KeyJ: 'j', KeyK: 'k', KeyL: 'l', Semicolon: 'ş', Quote: 'i', Backslash: ',',
  KeyZ: 'z', KeyX: 'x', KeyC: 'c', KeyV: 'v', KeyB: 'b', KeyN: 'n',
  KeyM: 'm', Comma: 'ö', Period: 'ç', Slash: '.',
  Space: ' ',
};

// Türkçe F düzeni: fiziksel konum -> karakter (Q donanımda F mantığı)
const F_MAP: Record<string, string> = {
  Digit1: '1', Digit2: '2', Digit3: '3', Digit4: '4', Digit5: '5',
  Digit6: '6', Digit7: '7', Digit8: '8', Digit9: '9', Digit0: '0',
  Minus: '-', Equal: '=',
  KeyQ: 'f', KeyW: 'g', KeyE: 'ğ', KeyR: 'ı', KeyT: 'o', KeyY: 'd',
  KeyU: 'r', KeyI: 'n', KeyO: 'h', KeyP: 'p', BracketLeft: 'q', BracketRight: 'w',
  KeyA: 'u', KeyS: 'i', KeyD: 'e', KeyF: 'a', KeyG: 'ü', KeyH: 't',
  KeyJ: 'k', KeyK: 'm', KeyL: 'l', Semicolon: 'y', Quote: 'ş', Backslash: 'x',
  KeyZ: 'j', KeyX: 'ö', KeyC: 'v', KeyV: 'c', KeyB: 'ç', KeyN: 'z',
  KeyM: 's', Comma: 'b', Period: '.', Slash: ',',
  Space: ' ',
};

export const LAYOUT_MAPS: Record<LayoutId, Record<string, string>> = { Q: Q_MAP, F: F_MAP };

const REV_Q: Record<string, string> = {};
const REV_F: Record<string, string> = {};
for (const [code, ch] of Object.entries(Q_MAP)) REV_Q[ch] = code;
for (const [code, ch] of Object.entries(F_MAP)) REV_F[ch] = code;
export const LAYOUT_REV: Record<LayoutId, Record<string, string>> = { Q: REV_Q, F: REV_F };

// Fiziksel konuma göre parmak eşlemesi (her iki düzende de aynı el ergonomisi)
export const CODE_FINGER: Record<string, FingerId> = {
  Digit1: 'lpinky', Digit2: 'lring', Digit3: 'lmiddle', Digit4: 'lindex', Digit5: 'lindex',
  Digit6: 'rindex', Digit7: 'rindex', Digit8: 'rmiddle', Digit9: 'rring', Digit0: 'rpinky',
  Minus: 'rpinky', Equal: 'rpinky',
  KeyQ: 'lpinky', KeyW: 'lring', KeyE: 'lmiddle', KeyR: 'lindex', KeyT: 'lindex',
  KeyY: 'rindex', KeyU: 'rindex', KeyI: 'rmiddle', KeyO: 'rring', KeyP: 'rpinky',
  BracketLeft: 'rpinky', BracketRight: 'rpinky',
  KeyA: 'lpinky', KeyS: 'lring', KeyD: 'lmiddle', KeyF: 'lindex', KeyG: 'lindex',
  KeyH: 'rindex', KeyJ: 'rindex', KeyK: 'rmiddle', KeyL: 'rring',
  Semicolon: 'rpinky', Quote: 'rpinky', Backslash: 'rpinky',
  KeyZ: 'lpinky', KeyX: 'lring', KeyC: 'lmiddle', KeyV: 'lindex', KeyB: 'lindex',
  KeyN: 'rindex', KeyM: 'rindex', Comma: 'rmiddle', Period: 'rring', Slash: 'rpinky',
  Space: 'thumb',
};

export const BUMP_CODES = ['KeyF', 'KeyJ'];

export function trLower(s: string): string { return s.toLocaleLowerCase('tr-TR'); }
export function trUpper(s: string): string { return s.toLocaleUpperCase('tr-TR'); }

function isLetter(ch: string): boolean { return trLower(ch) !== trUpper(ch); }

/** Fiziksel tuş konumu (event.code) -> seçili düzendeki karakter.
 *  İşletim sistemi düzeni ne olursa olsun çalışır. */
export function getCharForCode(code: string, layout: LayoutId, shift = false): string | null {
  const base = LAYOUT_MAPS[layout][code];
  if (!base) return null;
  if (shift && isLetter(base)) return trUpper(base);
  return base;
}

/** Karakter -> fiziksel tuş konumu (sanal klavyede vurgulamak için) */
export function getCodeForChar(ch: string, layout: LayoutId): string | null {
  if (ch === ' ') return SPACE_CODE;
  return LAYOUT_REV[layout][trLower(ch)] ?? null;
}

export function getFingerForCode(code: string): FingerId {
  return CODE_FINGER[code] ?? 'thumb';
}

export function getFingerForChar(ch: string, layout: LayoutId): FingerId {
  const code = getCodeForChar(ch, layout);
  return code ? getFingerForCode(code) : 'thumb';
}

export function isTypeable(ch: string, layout: LayoutId): boolean {
  if (ch === ' ' || ch === '\n') return true;
  return trLower(ch) in LAYOUT_REV[layout];
}

/** Elle girilen metni seçili düzende yazılabilir karakterlere indirger. */
export function sanitizeText(text: string, layout: LayoutId): { clean: string; removed: number } {
  let removed = 0;
  const chars: string[] = [];
  for (const ch of text.replace(/\s+/g, ' ')) {
    if (ch === ' ' || isTypeable(ch, layout)) chars.push(ch);
    else removed++;
  }
  return { clean: chars.join('').trim().replace(/ {2,}/g, ' '), removed };
}

export interface WordRow { id: number; word: string; difficulty: number; category: string }
export interface SentenceRow { id: number; sentence: string; difficulty: number }
export interface FingerTip { key: string; finger: string; tip: string }
export interface Lesson {
  id: number;
  layout: string;
  lesson_order: number;
  title: string;
  subtitle: string;
  keys: string;
  instruction: string;
  rows: string[];
  finger_tips: FingerTip[];
}
export interface GameResult {
  id: number;
  game_type: string;
  layout: string;
  wpm: number;
  accuracy: number;
  correct_chars: number;
  wrong_chars: number;
  duration_sec: number;
  difficulty: string;
  text_source: string;
  created_at: string;
}
export interface SavedText { id: number; title: string; content: string; layout: string; created_at: string }

export type Difficulty = 'kolay' | 'orta' | 'zor' | 'karisik';
const DIFF_NUM: Record<string, number> = { kolay: 1, orta: 2, zor: 3 };

export async function fetchWords(difficulty: Difficulty, limit = 80): Promise<string[]> {
  const q = difficulty === 'karisik' ? `limit=${limit}` : `difficulty=${DIFF_NUM[difficulty]}&limit=${limit}`;
  const res = await fetch(`/api/words?${q}`);
  if (!res.ok) throw new Error('Kelimeler alınamadı');
  const data: WordRow[] = await res.json();
  return data.map((d) => d.word);
}

export async function fetchSentences(difficulty: Difficulty, limit = 30): Promise<string[]> {
  const q = difficulty === 'karisik' ? `limit=${limit}` : `difficulty=${DIFF_NUM[difficulty]}&limit=${limit}`;
  const res = await fetch(`/api/sentences?${q}`);
  if (!res.ok) throw new Error('Cümleler alınamadı');
  const data: SentenceRow[] = await res.json();
  return data.map((d) => d.sentence);
}

export async function fetchLessons(layout: string): Promise<Lesson[]> {
  const res = await fetch(`/api/lessons?layout=${layout}`);
  if (!res.ok) throw new Error('Dersler alınamadı');
  return res.json();
}

export interface SaveResultPayload {
  game_type: string;
  layout: string;
  wpm: number;
  accuracy: number;
  correct_chars: number;
  wrong_chars: number;
  duration_sec: number;
  difficulty: string;
  text_source: string;
}

export async function saveResult(payload: SaveResultPayload): Promise<void> {
  const res = await fetch('/api/results', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Sonuç kaydedilemedi');
}

export async function fetchResults(limit = 30): Promise<GameResult[]> {
  const res = await fetch(`/api/results?limit=${limit}`);
  if (!res.ok) throw new Error('Sonuçlar alınamadı');
  return res.json();
}

export async function fetchUserTexts(): Promise<SavedText[]> {
  const res = await fetch('/api/user-texts');
  if (!res.ok) throw new Error('Kayıtlı metinler alınamadı');
  return res.json();
}

export async function saveUserText(title: string, content: string, layout: string): Promise<SavedText> {
  const res = await fetch('/api/user-texts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, content, layout }),
  });
  if (!res.ok) throw new Error('Metin kaydedilemedi');
  return res.json();
}

export async function deleteUserText(id: number): Promise<void> {
  const res = await fetch(`/api/user-texts?id=${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Metin silinemedi');
}

export function calcWpm(correctChars: number, elapsedMs: number): number {
  if (elapsedMs <= 0) return 0;
  const minutes = elapsedMs / 60000;
  return Math.round((correctChars / 5 / minutes) * 10) / 10;
}

export function calcAccuracy(correct: number, wrong: number): number {
  const total = correct + wrong;
  if (total === 0) return 100;
  return Math.round((correct / total) * 1000) / 10;
}

// Yerel sunucu — Vercel'in yerini alır.
// api/*.js dosyalarındaki handler'lar Vercel serverless fonksiyonu formatında
// yazılmış (req, res) => {...} ve Express ile birebir uyumlu, o yüzden hiç
// değiştirmeden burada mount ediyoruz.
import 'dotenv/config';
import express from 'express';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import lessonsHandler from './api/lessons.js';
import resultsHandler from './api/results.js';
import sentencesHandler from './api/sentences.js';
import userTextsHandler from './api/user-texts.js';
import wordsHandler from './api/words.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = process.env.PORT || 4488;

const app = express();
app.use(express.json());

app.all('/api/lessons', lessonsHandler);
app.all('/api/results', resultsHandler);
app.all('/api/sentences', sentencesHandler);
app.all('/api/user-texts', userTextsHandler);
app.all('/api/words', wordsHandler);

// Derlenmiş (npm run build sonrası oluşan) statik frontend
const distDir = path.join(__dirname, 'dist');
app.use(express.static(distDir));
app.get(/^(?!\/api).*/, (_req, res) => {
  res.sendFile(path.join(distDir, 'index.html'));
});

// Sadece bu bilgisayardan erişim — dışarıya açılmıyor.
app.listen(PORT, '127.0.0.1', () => {
  console.log(`On Parmak Arenası -> http://127.0.0.1:${PORT}`);
});

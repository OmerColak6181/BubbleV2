# On Parmak Arenası — Bubble entegrasyonu (yerel sürüm)

## Ne değişti

- **Vercel ve Design Arena tamamen kaldırıldı.** `vercel.json` silindi,
  `index.html`'deki Design Arena'nın sayfa görüntülenme takip scripti
  kaldırıldı, `.vite-source-tags.js` (Design Arena'nın editör aracı) silindi.
- **`api/*.js` dosyalarına hiç dokunulmadı.** İstediğin gibi. Bunlar zaten
  `(req, res) => {...}` formatında yazılmış olduğu için Express ile birebir
  uyumlular — hiçbir kod değişikliği gerekmedi.
- **Yeni: `server.js`.** Vercel'in yaptığı işi yerelde yapan küçük bir Express
  sunucusu. Hem derlenmiş React uygulamasını (`dist/`) hem de `/api/*`
  uçlarını aynı porttan (`127.0.0.1:4488`) sunuyor. Sadece bu bilgisayardan
  erişilebilir, dışarıya açık değil.
- **Supabase aynen duruyor** — mevcut derslerin, kelimelerin, cümlelerin ve
  geçmiş sonuçların (`game_results`, `user_texts`) hepsi olduğu gibi kalıyor,
  hiçbir veri kaybı yok. `vercel.json`'daki anahtarlar artık `.env`
  dosyasında.
- **`bubble/klavye_penceresi.py`**: Uygulamayı tarayıcıda değil, kendi PyQt6
  penceresinde açan launcher (Bubble'ın `kilit_ekrani.py`'de kullandığı
  `QWebEngineView` yaklaşımının aynısı). Pencere kapanınca arkadaki `node
  server.js` süreci de otomatik kapanıyor — müzik sunucusu gibi sürekli
  arkada çalışan bir servis değil, sadece ihtiyaç anında açılıyor.

## Kurulum (bir kere yapılacak)

```bash
# 1) Bu klasörü Bubble'ın içine taşı
mv yaziseti ~/bubble/yetenekler/klavye
cd ~/bubble/yetenekler/klavye

# 2) Bağımlılıkları kur ve derle
npm install
npm run build
```

Node.js'in `~/bubble` ortamında zaten kurulu olması lazım (whatsapp-servis
için zaten kullanıyorsun).

## Eksik kalan tek parça

Bubble'ın yetenek sistemini (`TemelYetenek`, `yetenek_kayit`, planlayıcının
niyet eşleştirmesi) gerçek koddan görmeden `yetenekler/klavye/yetenek.py`'yi
yazarsam tahminle uydurmuş olurum ve muhtemelen planlayıcıya yanlış
kaydolur. Elindeki yeteneklerden birini (`dosya` ya da `sistem` gibi kısa
bir tanesi olur) yollarsan, `klavye_penceresini_ac()` fonksiyonunu çağıran
`yetenek.py`'yi tam o kalıba göre yazıp tamamlarım — geri kalan her şey
(pencere açma, sunucu başlatma, Supabase bağlantısı) yukarıda hazır ve test
edildi.

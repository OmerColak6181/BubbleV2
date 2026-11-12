# Bubble - Masaüstü AI Pet

## Yeni özellikler

**DeepSeek'e geçiş (opsiyonel):** OpenRouter'ın ücretsiz katmanı günde 50
mesajla sınırlı. `masaustu-pet.env` dosyandaki DeepSeek satırlarının başındaki
`#` işaretini kaldırıp kendi DeepSeek key'ini yazarsan (platform.deepseek.com'dan
alınır), günlük sınır olmadan, çok düşük bir ücretle (yaklaşık $0.14 / milyon
token) kullanmaya devam edersin. Kod tarafında hiçbir değişiklik gerekmez.

**"araştır <konu>" komutu:** Bubble'a cevap kutusundan `araştır Tailscale
nedir` gibi bir şey yazarsan; DuckDuckGo'da arama yapar (YouTube sonuçlarını
otomatik eler, çünkü sayfa metni olarak işe yaramaz), ilk birkaç kaynağı
okur, Türkçe bir yazı yazar ve `bubble-klasoru` içine dosya olarak kaydeder.
Bu işlem arama + birkaç sayfa indirme + AI isteği içerdiği için birkaç saniye
sürebilir ve o sırada pencere kısa süreliğine tepkisiz görünebilir.

**Ağır işleri ayrı bir sağlayıcıya (Groq) yönlendirme:** "araştır" komutu ve
link özetleme genel sohbetten daha uzun/pahalı istekler. `masaustu-pet.env`
dosyandaki `RESEARCH_API_URL` / `RESEARCH_API_KEY` / `RESEARCH_MODEL`
satırlarını Groq ile doldurursan, bu iki özellik genel sohbet kotandan (ister
OpenRouter ister DeepSeek olsun) bağımsız, Groq'un kendi ücretsiz katmanını
kullanır — Groq günde 14.400 isteğe kadar kredi kartı istemeden ücretsiz ve
oldukça hızlı.

## Güvenlik notu

Bu zip'in içinde **API key yok**. Key'i `masaustu-pet.env.example` şablonundan
kendi `masaustu-pet.env` dosyanı oluşturup oraya yazacaksın — bu dosya asla
zip'e, git'e veya sohbete eklenmemeli.

## Windows kurulumu

1. Python kurulu değilse [python.org](https://www.python.org/downloads/)'dan
   kur, kurulumda **"Add python.exe to PATH"** kutusunu işaretle.
2. Bu klasördeki `kur_windows_autostart.ps1` dosyasına sağ tık ->
   **"PowerShell ile çalıştır"**.
   - Gerekli paketleri kurar (PyQt6, requests, psutil)
   - `masaustu-pet.env` dosyasını oluşturur (key'i sen ekleyeceksin)
   - Başlangıç klasörüne kısayol koyar (bir sonraki girişte otomatik açılır)
3. Script bittikten sonra ekrandaki `notepad ...` komutunu çalıştırıp key'ini
   `masaustu-pet.env` dosyasına yaz.
4. Hemen denemek için (Windows'u yeniden başlatmadan):
   ```
   pythonw masaustu_pet.py
   ```

PowerShell script çalışmıyorsa (imzasız script engeli), önce şunu çalıştır:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

## Linux kurulumu (Debian/Ubuntu dahil her dağıtım)

```bash
bash kur_linux_autostart.sh
```
Bu script:
- Debian tabanlıysa (`apt` varsa) `python3-pip`'i gerekirse kurar
- PyQt6, requests, psutil paketlerini kurar
- `~/.config/masaustu-pet.env` dosyasını oluşturur (key'i sen ekleyeceksin)
- `~/.config/autostart/masaustu-pet.desktop` girişi ekler — bu, GNOME/KDE/XFCE
  gibi masaüstü ortamlarından bağımsız çalışan, girişte otomatik başlatan
  standart bir yöntemdir (systemd user servisinden farklı olarak DISPLAY/
  oturum sorunlarına takılmaz).

Autostart'ı kapatmak istersen: `rm ~/.config/autostart/masaustu-pet.desktop`

## Sunucu kontrolü hakkında

`masaustu_pet.py` içindeki `SERVERS` sözlüğü `~/muzik-sunucu` ve
`~/meyve-oyunu` klasörlerine bakıyor. Bu yeni bilgisayarda o projeler yoksa,
"müzik durum" gibi komutlar sadece "klasör bulunamadı" der — zararı yok,
dokunmana gerek yok. Varsa, `masaustu_pet.py` içindeki `SERVERS` sözlüğünü o
bilgisayardaki gerçek klasör yollarına göre güncelle.

## Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `masaustu_pet.py` | Ana program |
| `requirements.txt` | Gerekli Python paketleri |
| `masaustu-pet.env.example` | Key şablonu (gerçek key yok) |
| `kur_windows_autostart.ps1` | Windows kurulum + otomatik başlatma |
| `kur_linux_autostart.sh` | Linux kurulum + systemd otomatik başlatma |

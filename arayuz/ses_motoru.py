"""
arayuz/ses_motoru.py

Sesli komutların Qt'den bağımsız çekirdeği: mikrofondan kayıt, konuşmayı
sessizlikten ayırma, MFCC özelliği çıkarma, DTW ile "kayıtlı örneklerden
hangisine benziyor?" karşılaştırması ve komutların diskte saklanması.

Tanıma yöntemi (bilinçli olarak basit ve hafif): konuşmayı yazıya
ÇEVİRMİYORUZ. Kullanıcı her komut için kendi sesiyle 1+ örnek kaydeder;
Ctrl+Space'e basınca söylenen ses, kayıtlı örneklerle MFCC + DTW
(Dynamic Time Warping) ile karşılaştırılır. İnternet/büyük model
gerekmez, sadece Ctrl+Space'e basılınca birkaç saniye çalışır, sadece
kullanıcının kendi sesi ve kendi söylediği kalıplar için güvenilir.

Sadece numpy + sounddevice kullanır (scipy/librosa YOK - python 3.14'te
kurulum sorunu çıkarmasın diye MFCC elle yazıldı). sounddevice sadece
kayıt/oynatma anında import edilir, yani tanıma kodu mikrofon
kütüphanesi olmadan da test edilebilir.

Ayarlar (.env, hepsi opsiyonel):
  SES_ESIK   mutlak mesafe sınırı (varsayılan 3.7) - küçültürsen daha
             seçici olur, büyütürsen daha toleranslı
  SES_ORAN   en iyi komutun mesafesi, ikinci en iyinin bu oranından
             küçük olmalı (varsayılan 0.88) - küçültürsen benzer
             komutlar arasında daha emin olmadan seçmez
  SES_SESSIZLIK  konuşma bittikten kaç sn sessizlik sonra kaydı kes
             (varsayılan 0.45) - küçültürsen daha hızlı ama kelime
             ortasındaki duraklamada erken keser
  SES_BIP    0 yaparsan "konuş" bip'i çalmaz (biraz daha hızlı)
  SES_DURAGAN  sabit uğultuyu (fan) konuşmadan ayıran eşik, dB (varsayılan 3.0);
             0 = kapalı
  (Sürekli dinleme ayarları için bkz. arayuz/surekli_dinleme.py)
Varsayılanlar tahmindir; "Komutlar" penceresindeki "Ses testi" gerçek
mesafeleri gösterir, ona bakarak ayarlanır.
"""

import json
import os
import shutil
import subprocess
import uuid
import wave
from pathlib import Path

import numpy as np

ORNEK_HIZI = 16000
KARE_UZUNLUK = 400      # 25 ms
KARE_ADIM = 160         # 10 ms
FFT_BOYUTU = 512
MEL_SAYISI = 26
MFCC_SAYISI = 12        # c1..c12 (c0/enerji atılıyor - ses şiddetine bağımlı)

TURLER = {
    "program": "Program aç",
    "dosya": "Dosya aç",
    "klasor": "Klasör aç",
    "komut": "Komut çalıştır",
}


# ----------------------------------------------------------------------
# Özellik çıkarma (MFCC)

def _mel(hz):
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def _mel_ters(mel):
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _mel_bankasi_olustur() -> np.ndarray:
    noktalar = _mel_ters(np.linspace(_mel(100.0), _mel(7600.0), MEL_SAYISI + 2))
    kutular = np.floor((FFT_BOYUTU + 1) * noktalar / ORNEK_HIZI).astype(int)
    banka = np.zeros((MEL_SAYISI, FFT_BOYUTU // 2 + 1))
    for m in range(1, MEL_SAYISI + 1):
        sol, orta, sag = kutular[m - 1], kutular[m], kutular[m + 1]
        for k in range(sol, orta):
            banka[m - 1, k] = (k - sol) / max(orta - sol, 1)
        for k in range(orta, sag):
            banka[m - 1, k] = (sag - k) / max(sag - orta, 1)
    return banka


def _dct_olustur() -> np.ndarray:
    n = np.arange(MEL_SAYISI)
    k = np.arange(1, MFCC_SAYISI + 1)[:, None]
    return np.cos(np.pi * k * (2 * n + 1) / (2 * MEL_SAYISI))


_MEL_BANKASI = _mel_bankasi_olustur()
_DCT = _dct_olustur()
_PENCERE = np.hamming(KARE_UZUNLUK)


def _kareler(ses: np.ndarray) -> np.ndarray:
    if len(ses) < KARE_UZUNLUK:
        ses = np.pad(ses, (0, KARE_UZUNLUK - len(ses)))
    n = 1 + (len(ses) - KARE_UZUNLUK) // KARE_ADIM
    idx = np.arange(KARE_UZUNLUK)[None, :] + KARE_ADIM * np.arange(n)[:, None]
    return ses[idx]


def mfcc_cikar(ses: np.ndarray):
    """(kare_sayisi, 12) float32 döner; ses çok kısaysa None."""
    if ses is None or len(ses) < KARE_UZUNLUK * 3:
        return None
    ses = ses.astype(np.float64)
    ses = np.append(ses[0], ses[1:] - 0.97 * ses[:-1])  # ön vurgu
    kareler = _kareler(ses) * _PENCERE
    guc = np.abs(np.fft.rfft(kareler, n=FFT_BOYUTU)) ** 2
    logmel = np.log(guc @ _MEL_BANKASI.T + 1e-10)
    m = logmel @ _DCT.T
    m = (m - m.mean(axis=0)) / (m.std(axis=0) + 1e-8)  # kanal/ses şiddeti farkını yok et
    return m.astype(np.float32)


# ----------------------------------------------------------------------
# Konuşma / sessizlik ayrımı

def _blok_db(x: np.ndarray) -> float:
    return float(10.0 * np.log10(np.mean(x.astype(np.float64) ** 2) + 1e-10))


def _konusma_esigi(dbler) -> float:
    """İlk birkaç bloğun en sessizini gürültü tabanı sayar; konuşma hemen
    başlasa bile eşik makul bir üst sınırda kalır."""
    taban = min(dbler[:3])
    return float(np.clip(taban + 12.0, -50.0, -35.0))


def sesi_kirp(ses: np.ndarray):
    """Baştaki/sondaki sessizliği atar (100 ms pay bırakır). Konuşma yoksa None."""
    kareler = _kareler(ses)
    dbler = 10.0 * np.log10((kareler.astype(np.float64) ** 2).mean(axis=1) + 1e-10)
    esik = _konusma_esigi(list(dbler))
    konusma = np.where(dbler > esik)[0]
    if len(konusma) < 8:  # 80 ms'den kısa = konuşma değil
        return None
    bas = max(konusma[0] - 10, 0)
    son = konusma[-1] + 10
    return ses[bas * KARE_ADIM: son * KARE_ADIM + KARE_UZUNLUK].copy()


def ses_oynakligi(ses: np.ndarray) -> float:
    """Parçanın kare kare enerjisinin (dB) standart sapması. Konuşma hece
    hece yükselip alçalır (genelde 8-14 dB, gürültü altında bile 5+ dB);
    fan/uğultu gibi sabit sesler neredeyse düz kalır (1 dB altı)."""
    kareler = _kareler(ses)
    dbler = 10.0 * np.log10((kareler.astype(np.float64) ** 2).mean(axis=1) + 1e-10)
    return float(np.std(dbler))


def duragan_esik() -> float:
    """SES_DURAGAN (dB, varsayılan 3.0): oynaklığı bundan düşük parça
    konuşma sayılmaz (fan uğultusu vb.). 0 yaparsan kontrol kapanır."""
    try:
        return float(os.environ.get("SES_DURAGAN", "3.0"))
    except ValueError:
        return 3.0


def duragan_gurultu_mu(ses: np.ndarray) -> bool:
    esik = duragan_esik()
    return esik > 0 and ses_oynakligi(ses) < esik


# ----------------------------------------------------------------------
# Mikrofon / hoparlör (sounddevice, tembel import)

def bip_acik() -> bool:
    return os.environ.get("SES_BIP", "1") != "0"


def bip(hz: float = 880.0, sn: float = 0.06, bekle: bool = True) -> None:
    """'Şimdi konuş' işareti. Hoparlör yoksa/hata olursa sessizce geçer.
    bekle=False: çalmaya başlar başlamaz döner (kayıtla üst üste bindirmek için)."""
    if not bip_acik():
        return
    try:
        import sounddevice as sd
        t = np.arange(int(ORNEK_HIZI * sn)) / ORNEK_HIZI
        dalga = (0.25 * np.sin(2 * np.pi * hz * t) * np.hanning(len(t))).astype(np.float32)
        sd.play(dalga, ORNEK_HIZI)
        if bekle:
            sd.wait()
    except Exception:
        pass


def ses_kaydet(maks_sn: float = 5.0, sessizlik_sn: float = None, bekleme_sn: float = 3.0,
               bip_ile: bool = False):
    """Konuşma başlayınca kaydeder, sessizlik_sn kadar susulunca durur
    (varsayılan 0.45 sn, .env'de SES_SESSIZLIK). bekleme_sn içinde konuşma
    başlamazsa None döner. Kırpılmış sesi verir. Bloklayıcıdır - UI
    thread'inden ÇAĞIRMA.

    bip_ile=True: mikrofon akışı AÇILIRKEN bip çalınır (ikisi üst üste
    biner, ardışık beklemekten ~100-200 ms hızlıdır); bip'in kendi sesi
    kayda karışmasın diye ilk ~200 ms atılır ve konuşmanın başladığına
    karar vermek için üst üste 2 yüksek blok (100 ms) aranır."""
    import sounddevice as sd

    if sessizlik_sn is None:
        sessizlik_sn = float(os.environ.get("SES_SESSIZLIK", "0.45"))
    blok_sn = 0.05
    blok = int(ORNEK_HIZI * blok_sn)
    sessiz_limit = max(1, int(round(sessizlik_sn / blok_sn)))
    atlanacak = 4 if (bip_ile and bip_acik()) else 0

    bloklar, dbler = [], []
    konusma_basladi = False
    ust_uste = sessiz = 0
    gecen = 0.0
    with sd.InputStream(samplerate=ORNEK_HIZI, channels=1, dtype="float32",
                        blocksize=blok) as akis:
        if atlanacak:
            bip(bekle=False)
        while True:
            veri, _ = akis.read(blok)
            if atlanacak:
                atlanacak -= 1
                continue
            x = veri[:, 0].copy()
            bloklar.append(x)
            dbler.append(_blok_db(x))
            gecen += blok_sn
            if dbler[-1] > _konusma_esigi(dbler):
                ust_uste += 1
                sessiz = 0
                if ust_uste >= 2:
                    konusma_basladi = True
            else:
                ust_uste = 0
                if konusma_basladi:
                    sessiz += 1
                    if sessiz >= sessiz_limit:
                        break
            if not konusma_basladi and gecen >= bekleme_sn:
                return None
            if gecen >= maks_sn:
                break
    ses = sesi_kirp(np.concatenate(bloklar))
    if ses is not None and duragan_gurultu_mu(ses):
        return None   # sürekli uğultu (fan vb.) konuşma değildir
    return ses


def sesi_cal(ses: np.ndarray) -> None:
    import sounddevice as sd
    sd.play(ses.astype(np.float32), ORNEK_HIZI)


# ----------------------------------------------------------------------
# WAV

def wav_yaz(yol, ses: np.ndarray) -> None:
    pcm = (np.clip(ses, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(ORNEK_HIZI)
        w.writeframes(pcm.tobytes())


def wav_oku(yol) -> np.ndarray:
    with wave.open(str(yol), "rb") as w:
        ham = w.readframes(w.getnframes())
    return np.frombuffer(ham, dtype="<i2").astype(np.float32) / 32767.0


# ----------------------------------------------------------------------
# Ses dosyasından örnek alma (telefon kaydı vb.)

DOSYA_MAKS_SN = 90.0       # bundan uzun dosyanın başı alınır
PARCA_MAKS_SN = 5.0        # canlı kayıt da en fazla 5 sn (ses_kaydet maks_sn)
DOSYA_MAKS_PARCA = 10      # bir dosyadan en fazla bu kadar örnek


def dosya_yukle(yol) -> np.ndarray:
    """Herhangi bir ses dosyasını 16 kHz mono float32 diziye çevirir.
    ffmpeg varsa her biçim (m4a/mp3/ogg/opus/aac/flac/3gp/amr/webm/wav...)
    çalışır; yoksa sadece PCM .wav okunur. Hata olursa RuntimeError."""
    yol = str(yol)
    if shutil.which("ffmpeg"):
        try:
            r = subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-i", yol, "-t", str(DOSYA_MAKS_SN),
                 "-vn", "-ac", "1", "-ar", str(ORNEK_HIZI), "-f", "f32le", "-"],
                capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Dosya okunurken zaman aşımı oldu.")
        if r.returncode != 0 or not r.stdout:
            hata = r.stderr.decode("utf-8", "replace").strip().splitlines()
            raise RuntimeError("Dosya okunamadı: " + (hata[-1] if hata else "bilinmeyen hata"))
        return np.frombuffer(r.stdout, dtype="<f4").copy()

    # ffmpeg yok: sadece PCM wav
    try:
        with wave.open(yol, "rb") as w:
            kanal, genislik, hiz = w.getnchannels(), w.getsampwidth(), w.getframerate()
            ham = w.readframes(min(w.getnframes(), int(hiz * DOSYA_MAKS_SN)))
    except Exception:
        raise RuntimeError("Bu dosya biçimi için ffmpeg gerekli:  sudo apt install ffmpeg  "
                           "(ya da kaydı .wav olarak ver).")
    if genislik == 2:
        x = np.frombuffer(ham, dtype="<i2").astype(np.float32) / 32768.0
    elif genislik == 4:
        x = np.frombuffer(ham, dtype="<i4").astype(np.float32) / 2147483648.0
    elif genislik == 1:
        x = (np.frombuffer(ham, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise RuntimeError("Desteklenmeyen wav biçimi (ffmpeg kurarsan her biçim çalışır).")
    x = x[: len(x) // kanal * kanal].reshape(-1, kanal).mean(axis=1)
    if hiz != ORNEK_HIZI:
        # ucuz yeniden örnekleme: önce kutu filtresi (kabaca alçak geçiren), sonra interpolasyon
        oran = hiz / ORNEK_HIZI
        if oran > 1.0:
            k = max(1, int(round(oran)))
            x = np.convolve(x, np.ones(k) / k, mode="same")
        n_yeni = int(len(x) / oran)
        x = np.interp(np.arange(n_yeni) * oran, np.arange(len(x)), x)
    return x.astype(np.float32)


def sesi_parcala(ses: np.ndarray, sessizlik_sn: float = None) -> list:
    """Uzun bir kayıttan konuşma parçalarını ayırır - bir dosyada komutu
    arka arkaya 5-6 kez söylediysen her biri ayrı örnek olur. Aralarında
    sessizlik_sn'den (varsayılan 0.45, canlı kayıtla aynı) kısa duraklar
    parçayı bölmez. Kayıt seviyesinden bağımsızdır (önce tepe değere göre
    ölçeklenir). Her parça 100 ms pay ile kırpılmış float32 dizi olarak döner."""
    if ses is None or len(ses) < KARE_UZUNLUK * 3:
        return []
    if sessizlik_sn is None:
        sessizlik_sn = float(os.environ.get("SES_SESSIZLIK", "0.45"))
    ses = ses.astype(np.float32)
    tepe = float(np.abs(ses).max())
    if tepe < 1e-4:
        return []
    ses = ses * (0.5 / tepe)

    kareler = _kareler(ses)
    dbler = 10.0 * np.log10((kareler.astype(np.float64) ** 2).mean(axis=1) + 1e-10)
    taban = float(np.percentile(dbler, 10))
    esik = max(taban + 12.0, float(dbler.max()) - 30.0)
    aktif = dbler > esik

    bosluk_kare = int(round(sessizlik_sn / (KARE_ADIM / ORNEK_HIZI)))
    araliklar, bas, son = [], None, None
    for i, a in enumerate(aktif):
        if a:
            if bas is None:
                bas = i
            son = i
        elif bas is not None and i - son > bosluk_kare:
            araliklar.append((bas, son))
            bas = None
    if bas is not None:
        araliklar.append((bas, son))

    parcalar = []
    for b, e in araliklar:
        if e - b + 1 < 15:      # 150 ms'den kısa: tık/öksürük, konuşma değil
            continue
        b = max(b - 10, 0)
        e = e + 10
        parcalar.append(ses[b * KARE_ADIM: e * KARE_ADIM + KARE_UZUNLUK].copy())
    return parcalar


# ----------------------------------------------------------------------
# DTW

def dtw_mesafe(a: np.ndarray, b: np.ndarray) -> float:
    """İki MFCC dizisi arasındaki uzunluğa göre normalize edilmiş DTW mesafesi.
    Her satırı numpy ile vektörel çözer (yatay bağımlılık cumsum hilesiyle):
    D[j] = S[j] + min_{k<=j}(t[k] - S[k]). Süre oranı çok farklıysa inf."""
    n, m = len(a), len(b)
    oran = n / m
    if oran > 2.2 or oran < 1 / 2.2:
        return float("inf")
    maliyet = np.sqrt(((a[:, None, :] - b[None, :, :]) ** 2).sum(axis=-1)).astype(np.float64)
    onceki = np.cumsum(maliyet[0])
    for i in range(1, n):
        kaydirilmis = np.concatenate(([np.inf], onceki[:-1]))
        t = maliyet[i] + np.minimum(onceki, kaydirilmis)
        s = np.cumsum(maliyet[i])
        onceki = s + np.minimum.accumulate(t - s)
    return float(onceki[-1] / (n + m))


# ----------------------------------------------------------------------
# Komut deposu

class KomutDeposu:
    """komutlar/komutlar.json + komutlar/ses/<id>/<n>.wav

    Komut: {"id","ad","tur","hedef","riskli","ornekler":["1.wav",...]}"""

    def __init__(self, kok=None):
        self.kok = Path(kok) if kok else Path(__file__).resolve().parent.parent / "komutlar"
        self.json_yolu = self.kok / "komutlar.json"
        self.ses_klasoru = self.kok / "ses"
        self._komutlar = []
        self._ozellikler = {}   # komut id -> [mfcc, ...]
        self._referans = {}     # komut id -> kendi örnekleri arası ortalama mesafe
        self.yukle()

    def yukle(self) -> None:
        try:
            with open(self.json_yolu, encoding="utf-8") as f:
                self._komutlar = json.load(f)
        except Exception:
            self._komutlar = []
        self._ozellikler.clear()
        self._referans.clear()

    def _kaydet(self) -> None:
        self.kok.mkdir(parents=True, exist_ok=True)
        gecici = self.json_yolu.with_suffix(".tmp")
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(self._komutlar, f, ensure_ascii=False, indent=2)
        os.replace(gecici, self.json_yolu)

    def hepsi(self) -> list:
        return list(self._komutlar)

    def getir(self, komut_id: str):
        return next((k for k in self._komutlar if k["id"] == komut_id), None)

    def _onbellegi_sil(self, komut_id: str) -> None:
        self._ozellikler.pop(komut_id, None)
        self._referans.pop(komut_id, None)

    def ekle_veya_guncelle(self, komut: dict, ornekler: list) -> dict:
        """komut'ta 'id' varsa günceller, yoksa yeni oluşturur. ornekler:
        numpy ses dizileri - klasör baştan yazılır (önce yeni klasöre
        yazıp sonra değiştiriyoruz, yarıda kalırsa eski örnekler bozulmasın)."""
        kid = komut.get("id") or uuid.uuid4().hex[:8]
        self.ses_klasoru.mkdir(parents=True, exist_ok=True)
        yeni = self.ses_klasoru / f"{kid}.yeni"
        if yeni.exists():
            shutil.rmtree(yeni)
        yeni.mkdir()
        dosyalar = []
        for i, ses in enumerate(ornekler, 1):
            ad = f"{i}.wav"
            wav_yaz(yeni / ad, ses)
            dosyalar.append(ad)
        hedef = self.ses_klasoru / kid
        if hedef.exists():
            shutil.rmtree(hedef)
        yeni.rename(hedef)

        kayit = {
            "id": kid,
            "ad": komut["ad"].strip(),
            "tur": komut["tur"],
            "hedef": komut["hedef"].strip(),
            "riskli": bool(komut.get("riskli", False)),
            "ornekler": dosyalar,
        }
        for i, mevcut in enumerate(self._komutlar):
            if mevcut["id"] == kid:
                self._komutlar[i] = kayit
                break
        else:
            self._komutlar.append(kayit)
        self._onbellegi_sil(kid)
        self._kaydet()
        return kayit

    def sil(self, komut_id: str) -> None:
        self._komutlar = [k for k in self._komutlar if k["id"] != komut_id]
        klasor = self.ses_klasoru / komut_id
        if klasor.exists():
            shutil.rmtree(klasor, ignore_errors=True)
        self._onbellegi_sil(komut_id)
        self._kaydet()

    def ornek_sesleri(self, komut: dict) -> list:
        sesler = []
        for ad in komut.get("ornekler", []):
            try:
                sesler.append(wav_oku(self.ses_klasoru / komut["id"] / ad))
            except Exception:
                continue
        return sesler

    def ornek_ozellikleri(self, komut: dict) -> list:
        kid = komut["id"]
        if kid not in self._ozellikler:
            ozellikler = [mfcc_cikar(s) for s in self.ornek_sesleri(komut)]
            self._ozellikler[kid] = [o for o in ozellikler if o is not None]
        return self._ozellikler[kid]

    def referans_mesafe(self, komut: dict):
        """Komutun kendi örnekleri arası ortalama DTW mesafesi (≥2 örnek
        gerekir, yoksa None) - 'aynı şeyi söylerken doğal değişim' ölçüsü."""
        kid = komut["id"]
        if kid not in self._referans:
            oz = self.ornek_ozellikleri(komut)
            mesafeler = [dtw_mesafe(oz[i], oz[j])
                         for i in range(len(oz)) for j in range(i + 1, len(oz))]
            mesafeler = [d for d in mesafeler if np.isfinite(d)]
            self._referans[kid] = float(np.mean(mesafeler)) if mesafeler else None
        return self._referans[kid]


# ----------------------------------------------------------------------
# Tanıma

def tani(depo: KomutDeposu, ses: np.ndarray, sikilik: float = 1.0):
    """Döner: (komut | None, siralama). siralama = [(komut, mesafe), ...]
    küçükten büyüğe (küçük mesafe = daha benzer).
    sikilik: mesafe sınırına uygulanan çarpan (<1 = daha seçici). Sürekli
    dinlemede yanlış uyanmayı azaltmak için 1'den küçük verilir."""
    ozellik = mfcc_cikar(ses)
    if ozellik is None:
        return None, []

    mutlak = float(os.environ.get("SES_ESIK", "3.7"))
    oran = float(os.environ.get("SES_ORAN", "0.88"))

    siralama = []
    for komut in depo.hepsi():
        mesafeler = [dtw_mesafe(ozellik, o) for o in depo.ornek_ozellikleri(komut)]
        if mesafeler:
            siralama.append((komut, min(mesafeler)))
    siralama.sort(key=lambda x: x[1])

    if not siralama or not np.isfinite(siralama[0][1]):
        return None, siralama

    en_iyi, d1 = siralama[0]

    limit = mutlak
    ref = depo.referans_mesafe(en_iyi)
    if ref is not None:
        limit = min(mutlak, max(ref * 1.5, ref + 0.8))
    limit *= sikilik
    if d1 > limit:
        return None, siralama

    if len(siralama) > 1 and np.isfinite(siralama[1][1]) and d1 > oran * siralama[1][1]:
        return None, siralama

    return en_iyi, siralama

"""Yokluk modu durum makinesi: UYANIK / YOKLUK / UYKU.
Aktiviteler: fonk(dur) şeklinde, dur bir threading.Event; set olunca hemen çıkmalı."""
import json, os, random, subprocess, sys, threading, time
if os.name == "nt":
    from yokluk.izleyici_win import Izleyici
else:
    from yokluk.izleyici import Izleyici
from yokluk import ortak

UYANIK, YOKLUK, UYKU, KILITLI = "uyanik", "yokluk", "uyku", "kilitli"
GUNLUK = os.path.expanduser("~/bubble/yokluk/gunluk.jsonl")


def fareGezintisi(suruc, dur):
    for n in range(random.randint(2, 5)):
        if not suruc.isinla(random.uniform(.1, .9), random.uniform(.1, .9), dur=dur):
            return
        dur.wait(random.uniform(.5, 2))


def klonOyunu(suruc, dur, yaz=None):
    """Tam ekran labirent oyununu ayrı süreçte açar; Bubble gerçek fareyle kaçar."""
    yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "oyun.py")
    arg = [sys.executable, yol, "bubble", str(random.randint(40, 90))]
    if suruc.x is not None:
        arg += [f"{suruc.x:.4f}", f"{suruc.y:.4f}"]
    p = subprocess.Popen(arg, stdout=subprocess.PIPE, text=True)

    def oku():
        for satir in p.stdout:
            a = satir.split()
            if len(a) == 3 and a[0] == "P":
                x, y = float(a[1]), float(a[2])
                suruc.x, suruc.y = x, y
                if suruc.konumCb:
                    suruc.konumCb(x, y)
            elif a and a[0] == "SKOR" and yaz:
                yaz("klon oyunu", sonuc=satir.strip())
    threading.Thread(target=oku, daemon=True).start()
    while p.poll() is None and not dur.is_set():
        dur.wait(0.3)
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(3)
        except Exception:
            p.kill()

if os.name == "nt":
    from yokluk.gosteri_win import terminalGosterisi, yazmaGosterisi, cizimGosterisi  # noqa: E402
else:
    from yokluk.gosteri import terminalGosterisi, yazmaGosterisi, cizimGosterisi  # noqa: E402


class YoklukModu:
    def __init__(self, suruc, ekranKilidi=None, rapor=print, kilitAktifMi=ortak.kilitliMi, katman=None,
                 bostaSaniye=300, uykuSaniye=3600, azamiSaniye=1200, tekrarEsik=5,
                 kilitle=True, kilitDongusu=False, kilitBekleSaniye=1800):
        self.suruc, self.ekranKilidi, self.rapor = suruc, ekranKilidi, rapor
        self.kilitAktifMi = kilitAktifMi
        self.katman = katman
        self.azamiSaniye, self.tekrarEsik = azamiSaniye, tekrarEsik
        self.kilitle, self.kilitDongusu, self.kilitBekleSaniye = kilitle, kilitDongusu, kilitBekleSaniye
        self.bilgiler = []
        self.otomatik = False
        self._otoThread = None
        self.bostaSaniye, self.uykuSaniye = bostaSaniye, uykuSaniye
        self.durum = UYANIK
        self.aktiviteler = []          # (ad, fonk, agirlik)
        self.sayac = {}
        self.t0 = 0
        self._dur = threading.Event()
        self._kilit = threading.Lock()
        self._is = None
        self.izleyici = Izleyici(self._girdiGeldi)
        self.izleyici.baslat()

    def aktiviteEkle(self, ad, fonk, agirlik=1.0):
        self.aktiviteler.append((ad, fonk, agirlik))

    def otomatikAc(self):
        self.otomatik = True
        if not self._otoThread:
            self._otoThread = threading.Thread(target=self._otomatik, daemon=True)
            self._otoThread.start()

    def otomatikKapat(self):
        self.otomatik = False

    def _otomatik(self):
        while True:
            time.sleep(5)
            if self.otomatik and self.durum == UYANIK and self.izleyici.bosta() > self.bostaSaniye:
                self.baslat("otomatik")

    def baslat(self, neden="elle"):
        with self._kilit:
            if self.durum != UYANIK or not self.aktiviteler or self.kilitAktifMi():
                return False
            self._dur.clear()
            self.sayac = {}
            self.bilgiler = []
            self.t0 = time.time()
            self.durum = YOKLUK
            if self.ekranKilidi:
                self.ekranKilidi.ac()
            if self.katman:
                self.katman.ac()
                self.suruc.konumCb = self.katman.konum
            self.izleyici.silahli = True
            self._is = threading.Thread(target=self._dongu, daemon=True)
            self._is.start()
            threading.Thread(target=self._nabiz, daemon=True).start()
        self._yaz("basla", neden=neden)
        return True

    def durdur(self, neden="elle"):
        with self._kilit:
            if self.durum == UYANIK:
                return
            self._dur.set()
            self.izleyici.silahli = False
        self._is.join(timeout=5)
        if self.katman:
            self.suruc.konumCb = None
            self.katman.kapat()
        if self.ekranKilidi:
            self.ekranKilidi.kapat()
        sure = int(time.time() - self.t0)
        self.durum = UYANIK
        ortak.durumYaz("uyanik", neden)
        self._yaz("bitis", neden=neden, sure=sure, sayac=self.sayac)
        ozet = ", ".join(f"{a}: {n}" for a, n in self.sayac.items()) or "bir şey yapmadım"
        if self.bilgiler:
            ozet += " | " + "; ".join(self.bilgiler[-3:])
        self.rapor(f"Yokluk modu bitti ({sure} sn). {ozet}")

    def bilgi(self, metin):
        self.bilgiler.append(metin)
        self._yaz("bilgi", metin=metin)

    def _nabiz(self):
        """Kilit sistemi 'yokluk modu çalışıyor mu' diye buradan öğrenir (ortak.yoklukAktifMi)."""
        while self.durum in (YOKLUK, UYKU) and not self._dur.is_set():
            ortak.durumYaz("yokluk")
            if ortak.kilitliMi():              # ekran başka bir sebeple kilitlendi: kilit ekranına yazmayalım
                threading.Thread(target=self.durdur, args=("ekran kilitlendi",), daemon=True).start()
                return
            self._dur.wait(5)

    def _doymaldi(self):
        return (time.time() - self.t0 > self.azamiSaniye
                or (self.sayac and max(self.sayac.values()) >= self.tekrarEsik))

    def _doydu(self):
        """Süre doldu ya da hep aynı şeyleri yaptı: dur, ekranı kilitle, istenirse bekleyip tekrar aç."""
        self.durdur("doydu")
        if not self.kilitle:
            return
        try:
            ortak.kilitle()
        except Exception as h:
            self._yaz("hata", aktivite="kilitle", hata=str(h))
            return
        self.rapor("Yeterince oynadım, ekranı kilitledim.")
        if not self.kilitDongusu:
            return
        self.durum = KILITLI
        self.izleyici.silahli = True
        t = time.time()
        while time.time() - t < self.kilitBekleSaniye:
            time.sleep(2)
            if self.durum != KILITLI:          # sen geldin
                return
        self.izleyici.silahli = False
        ortak.durumYaz("acma")               # kilit sistemi: bu açma bizden, protokol kilidini çıkarma
        ortak.kilidiAc()
        self.durum = UYANIK
        for _ in range(10):                    # kilit tamamen açılana kadar dene
            time.sleep(1)
            if self.baslat("kilit dongusu"):
                return

    def _girdiGeldi(self):
        if self.durum == KILITLI:              # kilitliyken sen geldin: döngüyü bırak
            self.durum = UYANIK
            self.izleyici.silahli = False
            return
        if time.time() - self.t0 < 2:      # başlatma anındaki tuş/fare artığını yok say
            return
        threading.Thread(target=self.durdur, args=("gercek girdi",), daemon=True).start()

    def _dongu(self):
        while not self._dur.is_set():
            if self.durum == YOKLUK and time.time() - self.t0 > self.uykuSaniye:
                self.durum = UYKU
            if self.durum == UYKU:
                self._dur.wait(30)
                continue
            ad, fonk, _ = random.choices(self.aktiviteler,
                                         [a[2] for a in self.aktiviteler])[0]
            try:
                fonk(self._dur)
                self.sayac[ad] = self.sayac.get(ad, 0) + 1
            except Exception as h:
                self._yaz("hata", aktivite=ad, hata=str(h))
            if self._doymaldi():
                threading.Thread(target=self._doydu, daemon=True).start()
                return
            self._dur.wait(random.uniform(2, 8))

    def _yaz(self, olay, **kw):
        try:
            os.makedirs(os.path.dirname(GUNLUK), exist_ok=True)
            with open(GUNLUK, "a", encoding="utf-8") as f:
                f.write(json.dumps({"zaman": time.strftime("%Y-%m-%d %H:%M:%S"),
                                    "olay": olay, **kw}, ensure_ascii=False) + "\n")
        except Exception:
            pass

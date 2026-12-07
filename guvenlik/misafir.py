"""
guvenlik/misafir.py

Sahibin yüz modelinden (yuz_modeli.xml) TAMAMEN AYRI çalışır, ona dokunmaz.

  * Misafirler : ~/.config/bubble/misafirler.json + misafirler/<etiket>/*.png
                 + misafir_modeli.xml. Kayıt ayrı, izin ayrı: misafir_ekle
                 sadece yüzü kaydeder, tarama izni "izin aç" ile verilir ve
                 en fazla 7 gün sürer (varsayılan 1 gün), süre bitince düşer.
  * Davetsiz   : izin istemeden giren / izni olmayan kişilerin yüz fotoğrafları
                 ~/.config/bubble/davetsiz/<tarih>_<n>/ altında, ayrı model
                 davetsiz_modeli.xml. Sahibin ya da misafirlerin modeline ASLA
                 karışmaz.
"""

import json
import os
import shutil
import threading
import time
from pathlib import Path

import cv2
import numpy as np

KOK = Path(os.path.expanduser("~/.config/bubble"))
MISAFIR_JSON = KOK / "misafirler.json"
MISAFIR_FOTO = KOK / "misafirler"
MISAFIR_MODEL = KOK / "misafir_modeli.xml"
DAVETSIZ_FOTO = KOK / "davetsiz"
DAVETSIZ_MODEL = KOK / "davetsiz_modeli.xml"

MISAFIR_ESIK = float(os.environ.get("MISAFIR_ESIK_DEGERI", "55"))
DAVETSIZ_ESIK = float(os.environ.get("DAVETSIZ_ESIK_DEGERI", "50"))
MAKS_IZIN_GUN = 7
MAKS_DAVETSIZ = 200

_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def anahtar(isim: str) -> str:
    """'Ali', 'ali ', 'ALİ' hepsi aynı kişi (Türkçe karakter farkı yok sayılır)."""
    return (isim or "").strip().translate(_TR).lower()


def _kirp(dedektor, kare):
    gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
    yuzler = dedektor.detectMultiScale(gri, scaleFactor=1.1, minNeighbors=5, minSize=(80, 80))
    if len(yuzler) == 0:
        return None
    x, y, w, h = max(yuzler, key=lambda r: r[2] * r[3])
    return cv2.resize(gri[y:y + h, x:x + w], (200, 200))


def _kalan_yazi(bitis: float) -> str:
    kalan = int(bitis - time.time())
    if kalan <= 0:
        return "izin yok"
    gun, kalan = divmod(kalan, 86400)
    saat = kalan // 3600
    if gun:
        return f"izin var, {gun} gün {saat} saat kaldı"
    return f"izin var, {saat} saat {(kalan % 3600) // 60} dk kaldı"


class Misafirler:
    def __init__(self):
        self._kilit = threading.RLock()
        self._dedektor = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        self._veri = self._oku()
        self._misafir_tanyici = self._modeli_oku(MISAFIR_MODEL)
        self._davetsiz_tanyici = self._modeli_oku(DAVETSIZ_MODEL)

    # ------------------------------------------------------------ dosya
    def _oku(self) -> dict:
        try:
            veri = json.loads(MISAFIR_JSON.read_text(encoding="utf-8"))
        except Exception:
            veri = {}
        veri.setdefault("misafirler", {})
        veri.setdefault("davetsiz", {})
        veri.setdefault("sonraki_etiket", 1)
        veri.setdefault("sonraki_davetsiz", 1)
        return veri

    def _yaz(self) -> None:
        KOK.mkdir(parents=True, exist_ok=True)
        MISAFIR_JSON.write_text(json.dumps(self._veri, ensure_ascii=False, indent=1), encoding="utf-8")

    @staticmethod
    def _modeli_oku(yol: Path):
        if not yol.exists():
            return None
        try:
            t = cv2.face.LBPHFaceRecognizer_create()
            t.read(str(yol))
            return t
        except Exception:
            return None

    # --------------------------------------------------------- misafirler
    def ekle(self, isim: str, kareler: list) -> dict:
        isim = (isim or "").strip()
        if not isim:
            return {"basarili": False, "hata": "isim boş."}
        with self._kilit:
            kirpikler = [c for c in (_kirp(self._dedektor, k) for k in kareler) if c is not None]
            if len(kirpikler) < 5:
                return {"basarili": False,
                        "hata": f"yeterli yüz yakalanamadı ({len(kirpikler)}/5+), ışığa bakıp tekrar dene."}
            kayit = self._veri["misafirler"].get(anahtar(isim))
            if kayit is None:
                kayit = {"isim": isim, "etiket": self._veri["sonraki_etiket"], "bitis": 0}
                self._veri["sonraki_etiket"] += 1
            klasor = MISAFIR_FOTO / str(kayit["etiket"])
            shutil.rmtree(klasor, ignore_errors=True)
            klasor.mkdir(parents=True, exist_ok=True)
            for i, c in enumerate(kirpikler):
                cv2.imwrite(str(klasor / f"{i}.png"), c)
            self._veri["misafirler"][anahtar(isim)] = kayit
            self._yaz()
            self._misafir_egit()
            return {"basarili": True, "kayit_sayisi": len(kirpikler)}

    def _misafir_egit(self) -> None:
        goruntuler, etiketler = [], []
        for kayit in self._veri["misafirler"].values():
            for dosya in sorted((MISAFIR_FOTO / str(kayit["etiket"])).glob("*.png")):
                img = cv2.imread(str(dosya), cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    goruntuler.append(img)
                    etiketler.append(kayit["etiket"])
        if not goruntuler:
            self._misafir_tanyici = None
            MISAFIR_MODEL.unlink(missing_ok=True)
            return
        t = cv2.face.LBPHFaceRecognizer_create()
        t.train(goruntuler, np.array(etiketler, dtype=np.int32))
        t.save(str(MISAFIR_MODEL))
        self._misafir_tanyici = t

    def kayitli_mi(self, isim: str) -> bool:
        with self._kilit:
            return anahtar(isim) in self._veri["misafirler"]

    def izinli_mi(self, isim: str) -> bool:
        with self._kilit:
            kayit = self._veri["misafirler"].get(anahtar(isim))
            return bool(kayit) and kayit.get("bitis", 0) > time.time()

    def izin_ac(self, isim: str, gun: float = 1) -> dict:
        with self._kilit:
            kayit = self._veri["misafirler"].get(anahtar(isim))
            if kayit is None:
                return {"basarili": False, "hata": f"'{isim}' kayıtlı bir misafir değil, önce eklemek lazım."}
            try:
                gun = float(gun)
            except (TypeError, ValueError):
                gun = 1.0
            gun = max(1.0, min(float(MAKS_IZIN_GUN), gun))
            kayit["bitis"] = time.time() + gun * 86400
            self._yaz()
            return {"basarili": True, "isim": kayit["isim"], "gun": int(gun)}

    def izin_kapat(self, isim: str) -> dict:
        with self._kilit:
            kayit = self._veri["misafirler"].get(anahtar(isim))
            if kayit is None:
                return {"basarili": False, "hata": f"'{isim}' kayıtlı değil."}
            kayit["bitis"] = 0
            self._yaz()
            return {"basarili": True, "isim": kayit["isim"]}

    def sil(self, isim: str) -> dict:
        with self._kilit:
            kayit = self._veri["misafirler"].pop(anahtar(isim), None)
            if kayit is None:
                return {"basarili": False, "hata": f"'{isim}' kayıtlı değil."}
            shutil.rmtree(MISAFIR_FOTO / str(kayit["etiket"]), ignore_errors=True)
            self._yaz()
            self._misafir_egit()
            return {"basarili": True, "isim": kayit["isim"]}

    def listele(self) -> list:
        with self._kilit:
            return [f"{k['isim']}: {_kalan_yazi(k.get('bitis', 0))}"
                    for k in self._veri["misafirler"].values()]

    def tani(self, kirpik):
        """200x200 gri yüz -> (kayıtlı misafir ismi | None, güven)."""
        with self._kilit:
            if self._misafir_tanyici is None:
                return None, None
            etiket, guven = self._misafir_tanyici.predict(kirpik)
            if guven > MISAFIR_ESIK:
                return None, float(guven)
            for kayit in self._veri["misafirler"].values():
                if kayit["etiket"] == etiket:
                    return kayit["isim"], float(guven)
            return None, float(guven)

    # ----------------------------------------------------------- davetsiz
    def davetsiz_mi(self, kirpik) -> bool:
        with self._kilit:
            if self._davetsiz_tanyici is None:
                return False
            _etiket, guven = self._davetsiz_tanyici.predict(kirpik)
            return guven <= DAVETSIZ_ESIK

    def davetsiz_kaydet(self, yazilan_isim: str, kareler: list) -> bool:
        """İzni olmayan kişinin yüzünü onay sormadan kaydeder + ayrı modele ekler."""
        with self._kilit:
            if len(self._veri["davetsiz"]) >= MAKS_DAVETSIZ:
                return False
            ornekler = [(k, _kirp(self._dedektor, k)) for k in kareler]
            ornekler = [(k, c) for k, c in ornekler if c is not None]
            if not ornekler:
                return False
            etiket = self._veri["sonraki_davetsiz"]
            self._veri["sonraki_davetsiz"] += 1
            zaman = time.strftime("%Y%m%d_%H%M%S")
            klasor = DAVETSIZ_FOTO / f"{zaman}_{etiket}"
            klasor.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(klasor / "kare.jpg"), ornekler[0][0])  # renkli tam kare (kanıt)
            for i, (_k, c) in enumerate(ornekler):
                cv2.imwrite(str(klasor / f"{i}.png"), c)
            kirpikler = [c for _k, c in ornekler]
            etiketler = np.full(len(kirpikler), etiket, dtype=np.int32)
            if self._davetsiz_tanyici is None:
                self._davetsiz_tanyici = cv2.face.LBPHFaceRecognizer_create()
                self._davetsiz_tanyici.train(kirpikler, etiketler)
            else:
                self._davetsiz_tanyici.update(kirpikler, etiketler)
            self._davetsiz_tanyici.save(str(DAVETSIZ_MODEL))
            self._veri["davetsiz"][str(etiket)] = {
                "yazilan_isim": yazilan_isim, "zaman": zaman, "klasor": klasor.name}
            self._yaz()
            return True

    def davetsiz_sifirla(self) -> None:
        """Davetsiz MODELİNİ ve kayıt listesini siler (yanlışlıkla sahip
        yazıldıysa). Fotoğraflar klasörde kalır, silinmez."""
        with self._kilit:
            self._davetsiz_tanyici = None
            DAVETSIZ_MODEL.unlink(missing_ok=True)
            self._veri["davetsiz"] = {}
            self._yaz()

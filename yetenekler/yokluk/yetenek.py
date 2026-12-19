"""yetenekler/yokluk/yetenek.py
Yokluk modu: sen yokken Bubble kendi halinde fareyle oynar, sen dokununca durur.
Tetik: yazılı komut (hızlı kalıp) ya da sesli komuttan çalışan yokluk/tetik.py."""
import json
import os
import subprocess
import threading
import time

from yetenekler.temel_yetenek import TemelYetenek

KOK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "yokluk")
TETIK = os.path.join(KOK, "tetik.txt")
AYAR = os.path.join(KOK, "ayar.json")


class YoklukYetenegi(TemelYetenek):

    def __init__(self):
        self.mod = None
        self.sonRapor = ""
        self._kilit = threading.Lock()
        self.ayar = self._ayarOku()

    def manifest(self) -> dict:
        return {
            "isim": "yokluk",
            "otomatik_baslat": True,
            "aksiyonlar": [
                {"ad": "baslat", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "durdur", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "durum", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "otomatik", "parametreler": {"ac": "bool"}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "kilitdongusu", "parametreler": {"ac": "bool"}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "kenar", "parametreler": {"kenar": "str (alt/ust/sag/sol)"},
                 "cikti_tipi": "metin", "riskli": False},
            ],
            "hizli_kaliplar": [
                {"kalip": ["ben gidiyorum", "ben gidiyorum bilgisayarla oynayabilirsin",
                           "bilgisayarla oynayabilirsin", "yokluk modunu başlat",
                           "yokluk modu", "yokluk modunu aç"],
                 "aksiyon": "baslat", "param": {}},
                {"kalip": ["ben geldim", "yokluk modunu kapat", "yokluk modunu durdur"],
                 "aksiyon": "durdur", "param": {}},
                {"kalip": ["yokluk modu durumu"], "aksiyon": "durum", "param": {}},
                {"kalip": ["otomatik yokluk modunu aç"], "aksiyon": "otomatik", "param": {"ac": True}},
                {"kalip": ["otomatik yokluk modunu kapat"], "aksiyon": "otomatik", "param": {"ac": False}},
                {"kalip": ["kilit döngüsünü aç"], "aksiyon": "kilitdongusu", "param": {"ac": True}},
                {"kalip": ["kilit döngüsünü kapat"], "aksiyon": "kilitdongusu", "param": {"ac": False}},
                {"kalip": ["gözler sağdan baksın"], "aksiyon": "kenar", "param": {"kenar": "sag"}},
                {"kalip": ["gözler soldan baksın"], "aksiyon": "kenar", "param": {"kenar": "sol"}},
                {"kalip": ["gözler alttan baksın"], "aksiyon": "kenar", "param": {"kenar": "alt"}},
                {"kalip": ["gözler üstten baksın"], "aksiyon": "kenar", "param": {"kenar": "ust"}},
            ],
        }

    # ---- yaşam döngüsü ----
    def baslat(self) -> None:
        threading.Thread(target=self._tetikDongu, daemon=True).start()
        if self.ayar.get("otomatik", True):          # varsayılan: kendiliğinden başlasın
            mod, _ = self._hazirla()
            if mod:
                mod.otomatikAc()

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon == "baslat":
            mod, hata = self._hazirla()
            if not mod:
                return self.basarisiz_sonuc(hata)
            if mod.baslat("komut"):
                return self.basarili_sonuc("Tamam, kendi halime bırakıyorum. Dokunursan dururum.")
            return self.basarisiz_sonuc("Başlayamadım: zaten açık ya da kilit ekranı aktif.")
        if aksiyon == "durdur":
            if self.mod and self.mod.durum != "uyanik":
                self.mod.durdur("komut")
                return self.basarili_sonuc(self.sonRapor or "Durdu.")
            return self.basarili_sonuc("Zaten yokluk modunda değilim.")
        if aksiyon == "durum":
            d = self.mod.durum if self.mod else "uyanik"
            return self.basarili_sonuc(f"Durum: {d}. Otomatik: {'açık' if self.ayar.get('otomatik', True) else 'kapalı'}.")
        if aksiyon == "otomatik":
            ac = bool(params.get("ac"))
            self.ayar["otomatik"] = ac
            self._ayarYaz()
            if ac:
                mod, hata = self._hazirla()
                if not mod:
                    return self.basarisiz_sonuc(hata)
                mod.otomatikAc()
                return self.basarili_sonuc(f"Otomatik açık: {self.ayar.get('bostaDk', 5)} dk dokunmazsan başlarım.")
            if self.mod:
                self.mod.otomatikKapat()
            return self.basarili_sonuc("Otomatik başlama kapalı.")
        if aksiyon == "kilitdongusu":
            ac = bool(params.get("ac"))
            self.ayar["kilitDongusu"] = ac
            self._ayarYaz()
            if self.mod:
                self.mod.kilitDongusu = ac
            return self.basarili_sonuc("Kilit döngüsü " + (
                "açık: kilitliyken 30 dk sonra kilidi açıp tekrar oynarım." if ac else "kapalı."))
        if aksiyon == "kenar":
            k = params.get("kenar", "sag")
            self.ayar["kenar"] = k
            self._ayarYaz()
            if self.mod and self.mod.katman:
                self.mod.katman.kenar = k
            return self.basarili_sonuc(f"Gözler bir dahaki sefere {k} kenardan bakacak.")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    # ---- iç ----
    def _hazirla(self):
        with self._kilit:
            if self.mod:
                return self.mod, None
            try:
                if os.name == "nt":
                    from yokluk.surucu_win import Surucu
                else:
                    from yokluk.surucu import Surucu
                from yokluk.ekran import EkranKilidiEngel
                from yokluk.katmankopru import KatmanKopru
                from yokluk.durum import YoklukModu, fareGezintisi, klonOyunu, terminalGosterisi, yazmaGosterisi, cizimGosterisi
                suruc = Surucu()
                mod = YoklukModu(suruc, EkranKilidiEngel(), rapor=self._rapor,
                                 katman=KatmanKopru(self.ayar.get("kenar", "sag")),
                                 bostaSaniye=int(self.ayar.get("bostaDk", 5)) * 60,
                                 azamiSaniye=int(self.ayar.get("azamiDk", 20)) * 60,
                                 tekrarEsik=int(self.ayar.get("tekrar", 5)),
                                 kilitle=bool(self.ayar.get("kilitle", True)),
                                 kilitDongusu=bool(self.ayar.get("kilitDongusu", False)) and os.name != "nt",
                                 kilitBekleSaniye=int(self.ayar.get("kilitBekleDk", 30)) * 60)
                if not mod.izleyici._cihaz:
                    mod.izleyici.durdur()
                    suruc.kapat()
                    return None, ("Fare/klavye cihazlarına erişemiyorum (input grubu). "
                                  "Bilgisayarı bir kez yeniden başlatman lazım.")
                mod.aktiviteEkle("fare gezintisi", lambda dur: fareGezintisi(suruc, dur))
                mod.aktiviteEkle("klon oyunu", lambda dur: klonOyunu(suruc, dur, mod._yaz), 1.5)
                mod.aktiviteEkle("terminal gösterisi", lambda dur: terminalGosterisi(suruc, dur, mod), 1.2)
                mod.aktiviteEkle("yazma gösterisi", lambda dur: yazmaGosterisi(suruc, dur, mod), 1.2)
                mod.aktiviteEkle("resim çizme", lambda dur: cizimGosterisi(suruc, dur, mod), 1.2)
                self.mod = mod
                return mod, None
            except Exception as h:
                return None, f"Yokluk modu kurulamadı: {h}"

    def _rapor(self, metin):
        self.sonRapor = metin
        from cekirdek import platform_uyum
        platform_uyum.bildirim(metin)

    def _tetikDongu(self):
        while True:
            time.sleep(1)
            try:
                if os.path.exists(TETIK):
                    with open(TETIK, encoding="utf-8") as f:
                        komut = f.read().strip()
                    os.remove(TETIK)
                    self.calistir("durdur" if komut == "durdur" else "baslat", {})
            except Exception:
                pass

    def _ayarOku(self):
        try:
            with open(AYAR, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _ayarYaz(self):
        try:
            os.makedirs(KOK, exist_ok=True)
            with open(AYAR, "w", encoding="utf-8") as f:
                json.dump(self.ayar, f)
        except Exception:
            pass

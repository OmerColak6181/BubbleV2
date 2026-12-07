"""
niyet_analiz.py

Çekirdeğin giriş noktası. Kullanıcı mesajını alır, şu yollardan biriyle bir "plan" üretir:

  0. Konu modu : "konu" yeteneği varsa -> konu komutları (hazırlan / konudan çık / konuya ekle ...)
                 LLM'siz yakalanır; konu AÇIKKEN diğer her mesaj (sistem komutu değilse)
                 doğrudan konu.sor'a gider.
  1. Fast-path : hizli_kaliplar tablosunda tam eşleşme -> LLM yok.
  2. Sohbet yolu: mesajda hiçbir komut belirtisi yoksa (yetenek/aksiyon kelimesi, dosya yolu,
     link, @ vb.) planlayıcı ATLANIR, doğrudan "sohbet" yeteneğine gider. Cevap başına
     1 LLM isteği tasarruf (RPM). Şüphede planlayıcıya gider - yanlışlıkla sohbet yapmaktansa
     fazladan istek atmak tercih edildi.
  3. LLM path  : Diğer her şey Planlayıcı'ya.
"""

import logging
import os
import re

logger = logging.getLogger("cekirdek.niyet_analiz")

_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})

# Komut belirtisi sayılan kök kelimeler (önek eşleşmesi, ASCII'ye çevrilmiş).
_ONEKLER = (
    "mail", "eposta", "gmail", "hatirla", "ertele", "ders", "ekran", "yapistir", "whatsapp",
    "mesaj", "grup", "dosya", "klasor", "belge", "pdf", "resim", "foto", "gorsel", "goruntu",
    "parlak", "kilit", "uyku", "uyut", "kapat", "kapa", "baslat", "durdur", "listele", "goster",
    "oku", "yaz", "sil", "tasi", "kopya", "kaydet", "indir", "yukle", "gonder", "calistir",
    "oynat", "izle", "kontrol", "tamamla", "sustur", "okundu", "isaretle", "arastir", "ozetle",
    "yazdir", "yeniden", "komut", "terminal", "kod", "program", "uygulama", "site", "youtube",
    "muzik", "sarki", "video", "firefox", "chrome", "tarayici", "wifi", "bluetooth", "sistem",
    "ram", "cpu", "pil", "hologram", "yuz", "kamera", "obsidian", "arama", "ara ", "acar", "acsana",
    "acin", "acip", "bak", "bul", "getir", "not", "takvim", "alarm", "zamanlayici", "sure",
)
_TAM = {"ac", "ara", "al", "cal", "sor"}  # kısa fiiller: tam eşleşme

# Konu modu: konu AÇIKKEN bile planlayıcıya gitmesi gereken, net sistem komutu belirtileri.
# (Bilinçli dar tutuldu: "kemik", "bulunur", "yazılır" gibi konu sorularını yakalamasın.)
_KONU_DISI = re.compile(
    r"\b(mail\w*|e-?posta\w*|gmail|whatsapp\w*|kilitle\w*|ekran goruntusu|bilgisayari\w*|"
    r"yeniden baslat\w*|muzik\w*|sarki\w*|firefox|chrome|hatirlat\w*|parlak\w*|alarm\w*|"
    r"uyku\w*|uyut\w*|wifi|bluetooth)\b"
)
_KONU_AKTIF_DOSYA = os.path.expanduser("~/bubble/konular/aktif.txt")


def _fold(t: str) -> str:
    return (t or "").translate(_FOLD).lower()


class NiyetAnalizci:
    def __init__(self, yetenek_kayit, planlayici):
        self.yetenek_kayit = yetenek_kayit
        self.planlayici = planlayici

    # ------------------------------------------------------------------
    # konu modu

    @staticmethod
    def _konu_adim(aksiyon: str, param: dict) -> list[dict]:
        return [{"adim_id": 1, "yetenek": "konu", "aksiyon": aksiyon,
                 "param": param, "riskli": False}]

    @staticmethod
    def _konu_aktif() -> bool:
        try:
            with open(_KONU_AKTIF_DOSYA, encoding="utf-8") as f:
                return bool(f.read().strip())
        except Exception:
            return False

    def _konu_plani(self, mesaj: str):
        """Konu komutlarını LLM'siz yakalar. Eşleşme yoksa None."""
        f = _fold(mesaj).strip()
        # _fold karakter karakter çeviriyor, f ile mesaj indeksleri aynı hizada.

        if re.search(r"\bkonu(?:dan|yu)?\s+(?:modu(?:ndan|nu)\s+)?(?:cik|kapat)\b", f):
            return self._konu_adim("kapat", {})

        if re.search(r"\bkonular(?:i|im|imi)?\s+(?:listele|goster)\b|\bhangi konular\b", f):
            return self._konu_adim("konular", {})

        m = re.search(r"\bkonuya\s+(?:sunu\s+|bunu\s+|su notu\s+|notumu\s+)?ekle\b[:\s,]*(.+)", f, re.DOTALL)
        if m:
            metin = mesaj[m.start(1):].strip()
            if metin:
                return self._konu_adim("ekle", {"metin": metin})

        m = re.search(r"^(?:bubble[, ]+)?(.+?)\s+konusunu\s+(?:ac|getir)\b", f)
        if m:
            return self._konu_adim("ac", {"konu": f[m.start(1):m.end(1)].strip()})

        if "hazirla" in f:
            m = (re.search(r"^(?:bubble[, ]+)?(.+?)\s+(?:hakkinda|ile ilgili)\s+(?:(?:cok\s+)?detayli\s+)?konusacagiz", f)
                 or re.search(r"^(?:bubble[, ]+)?(.+?)\s+konusunu\s+hazirla", f))
            if m:
                konu = mesaj[m.start(1):m.end(1)]
                if re.search(r"\bcok\s+detayli\b", f):
                    derinlik = "çok detaylı"
                elif re.search(r"\bdetayli\b", f):
                    derinlik = "detaylı"
                else:
                    derinlik = ""
                konu = re.sub(r"(?i)\b(?:çok|cok)\s+detayl[ıi]\b|\bdetayl[ıi]\b", "", konu)
                konu = re.sub(r"\s+", " ", konu).strip(" ,.-")
                if konu:
                    return self._konu_adim("hazirla", {"konu": konu, "derinlik": derinlik})

        return None

    # ------------------------------------------------------------------

    def _sohbet_mi(self, mesaj: str, katalog: list) -> bool:
        if re.search(r"[/\\~@]|https?:|www\.|\.\w{2,4}\b", mesaj):
            return False
        f = _fold(mesaj)
        kelimeler = re.findall(r"[a-z0-9]+", f)
        dinamik = set()
        for y in katalog:
            dinamik.add(_fold(y.get("isim", ""))[:5])
            for a in y.get("aksiyonlar", []):
                for parca in _fold(a.get("ad", "")).split("_"):
                    if len(parca) >= 4:
                        dinamik.add(parca[:5])
        dinamik.discard("")
        for k in kelimeler:
            if k in _TAM:
                return False
            if any(k.startswith(o.strip()) for o in _ONEKLER if len(o.strip()) >= 3):
                return False
            if len(k) >= 5 and k[:5] in dinamik:
                return False
        return True

    def plan_olustur(self, kullanici_mesaji: str, sohbet_gecmisi: list[dict]) -> list[dict]:
        fast_path_sonucu = self.yetenek_kayit.fast_path_kontrol(kullanici_mesaji)

        if fast_path_sonucu is not None:
            logger.info("Fast-path eşleşti: '%s' -> %s.%s",
                        kullanici_mesaji, fast_path_sonucu["yetenek"], fast_path_sonucu["aksiyon"])
            return [{
                "adim_id": 1,
                "yetenek": fast_path_sonucu["yetenek"],
                "aksiyon": fast_path_sonucu["aksiyon"],
                "param": fast_path_sonucu["param"],
                "riskli": False,  # fast-path kalıpları zaten bilinçli/net komutlardır
            }]

        yetenek_katalogu = self.yetenek_kayit.manifest_katalogu()

        # --- konu modu ---
        if any(y.get("isim") == "konu" for y in yetenek_katalogu):
            konu_plani = self._konu_plani(kullanici_mesaji)
            if konu_plani:
                logger.info("Konu komutu: %s", konu_plani[0]["aksiyon"])
                return konu_plani
            if self._konu_aktif() and not _KONU_DISI.search(_fold(kullanici_mesaji)):
                logger.info("Konu açık -> konu.sor: '%s'", kullanici_mesaji[:60])
                return self._konu_adim("sor", {"soru": kullanici_mesaji})

        if any(y.get("isim") == "sohbet" for y in yetenek_katalogu) \
                and self._sohbet_mi(kullanici_mesaji, yetenek_katalogu):
            logger.info("Komut belirtisi yok, planlayıcı atlandı -> sohbet: '%s'", kullanici_mesaji[:60])
            return [{"adim_id": 1, "yetenek": "sohbet", "aksiyon": "cevap_ver",
                     "param": {"mesaj": kullanici_mesaji}, "riskli": False}]

        logger.info("LLM planlayıcıya devrediliyor: '%s'", kullanici_mesaji[:60])
        return self.planlayici.plan_uret(kullanici_mesaji, yetenek_katalogu, sohbet_gecmisi)

"""
niyet_analiz.py

Çekirdeğin giriş noktası. Kullanıcı mesajını alır, üç yoldan biriyle bir "plan" üretir:

  1. Fast-path : hizli_kaliplar tablosunda tam eşleşme -> LLM yok.
  2. Sohbet yolu: mesajda hiçbir komut belirtisi yoksa (yetenek/aksiyon kelimesi, dosya yolu,
     link, @ vb.) planlayıcı ATLANIR, doğrudan "sohbet" yeteneğine gider. Cevap başına
     1 LLM isteği tasarruf (RPM). Şüphede planlayıcıya gider - yanlışlıkla sohbet yapmaktansa
     fazladan istek atmak tercih edildi.
  3. LLM path  : Diğer her şey Planlayıcı'ya.
"""

import logging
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


def _fold(t: str) -> str:
    return (t or "").translate(_FOLD).lower()


class NiyetAnalizci:
    def __init__(self, yetenek_kayit, planlayici):
        self.yetenek_kayit = yetenek_kayit
        self.planlayici = planlayici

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

        if any(y.get("isim") == "sohbet" for y in yetenek_katalogu) \
                and self._sohbet_mi(kullanici_mesaji, yetenek_katalogu):
            logger.info("Komut belirtisi yok, planlayıcı atlandı -> sohbet: '%s'", kullanici_mesaji[:60])
            return [{"adim_id": 1, "yetenek": "sohbet", "aksiyon": "cevap_ver",
                     "param": {"mesaj": kullanici_mesaji}, "riskli": False}]

        logger.info("LLM planlayıcıya devrediliyor: '%s'", kullanici_mesaji[:60])
        return self.planlayici.plan_uret(kullanici_mesaji, yetenek_katalogu, sohbet_gecmisi)

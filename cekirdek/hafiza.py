"""
cekirdek/hafiza.py

Bubble'ın kalıcı hafızası (iki parça):

  1) KONUŞMA GÜNLÜĞÜ: hologram, WhatsApp, ses ve sohbet penceresinden gelen HER mesaj ve
     verilen her cevap sırayla kaydedilir (PaylasimliYurutucu tek giriş kapısı).
     Yeniden başlatınca da durur (en fazla 300 kayıt). Sohbet yeteneği son mesajları
     yapay zekaya gönderir: "ne dedin?", "yani?" gibi sorular bu sayede cevaplanır.
     Eski konuşmalardan ilgili parçalar da anahtar kelimeyle bulunur.

  2) ANILAR: "bunu hatırla: ..." dediğin kalıcı bilgiler. Sohbette ilgili olanlar yapay
     zekaya otomatik eklenir. Aynısı Obsidian'da <vault>/Bubble/Hafıza.md olarak
     yazılır (tek yönlü: o dosyada elle yaptığın değişiklik geri yazılmaz).

Gizlilik: şifre, API anahtarı, kart/IBAN/TC kimlik numarası gibi şeyler anı olarak
REDDEDİLİR; konuşma günlüğünde de bu tür diziler [gizli] ile değiştirilir.
Konuşma ve anılar sohbet sırasında buluttaki yapay zekaya gönderilebilir.

Dosyalar: ~/.cache/masaustu-pet/konusma.json ve hafiza.json
Obsidian klasörü: BUBBLE_VAULT ortam değişkeni ya da ilk kurulumda verilen ayar (yoksa Obsidian'a yazılmaz).
"""

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path

from cekirdek import ayarlar

logger = logging.getLogger("cekirdek.hafiza")

_KOK = Path(os.environ.get("BUBBLE_VERI_KLASORU", str(Path.home() / ".cache" / "masaustu-pet")))
KONUSMA_YOLU = _KOK / "konusma.json"
ANI_YOLU = _KOK / "hafiza.json"

MAKS_KONUSMA = 300
MAKS_ANI = 300
MAKS_METIN = 2000

# --- gizli bilgi denetimi ---------------------------------------------------
_GIZLI_ANAHTAR = [
    re.compile(r"\b(?:sk|nvapi|ghp|gho|ghs|xox[abp]|AIza|hf)[-_A-Za-z0-9]{16,}"),
    re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),                 # uzun anahtar/token benzeri
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),                  # kart numarası benzeri
    re.compile(r"\b\d{11}\b"),                              # TC kimlik benzeri
    re.compile(r"\bTR\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.I),  # IBAN
]
_GIZLI_KELIMELER = ("şifre", "sifre", "parola", "password", "passwd", "cvv", "pin kodu", "api anahtar", "api key", "token")

_DURAK = {"ve", "ile", "bir", "bu", "şu", "da", "de", "mi", "mı", "mu", "mü", "ne", "için", "gibi",
          "ama", "çok", "daha", "ben", "sen", "biz", "var", "yok", "olarak", "olan", "kadar",
          "sonra", "önce", "evet", "hayır", "tamam", "bana", "sana", "bunu", "şunu", "yani"}


def gizle(metin: str) -> str:
    """Anahtar/kart/kimlik benzeri dizileri [gizli] yapar (konuşma günlüğü için)."""
    for desen in _GIZLI_ANAHTAR:
        metin = desen.sub("[gizli]", metin)
    return metin


def gizli_mi(metin: str) -> bool:
    """Anı olarak kaydedilmemesi gereken bir şey mi?"""
    kucuk = _kucuk(metin)
    return any(k in kucuk for k in _GIZLI_KELIMELER) or gizle(metin) != metin


def _kucuk(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def _kokler(s: str) -> set:
    """Türkçe ek çokluğuna dayanıklı kaba eşleşme: kelimelerin ilk 5 harfi."""
    return {t[:5] for t in re.findall(r"[a-zçğıöşü0-9]+", _kucuk(s))
            if len(t) >= 3 and t not in _DURAK}


def _tarih(zaman: float) -> str:
    return time.strftime("%d.%m %H:%M", time.localtime(zaman))


class Hafiza:
    def __init__(self, konusma_yolu: Path = KONUSMA_YOLU, ani_yolu: Path = ANI_YOLU, vault=None):
        self._konusma_yolu = Path(konusma_yolu)
        self._ani_yolu = Path(ani_yolu)
        yol = vault or os.environ.get("BUBBLE_VAULT") or ayarlar.oku("vault", "")
        self._vault = Path(yol).expanduser() if yol else None
        self._kilit = threading.RLock()
        self._konusma = self._oku(self._konusma_yolu)
        self._anilar = self._oku(self._ani_yolu)

    # ------------------------------------------------------------------
    # Dosya işlemleri

    @staticmethod
    def _oku(yol: Path) -> list:
        try:
            with open(yol, encoding="utf-8") as f:
                veri = json.load(f)
            return veri if isinstance(veri, list) else []
        except Exception:
            return []

    @staticmethod
    def _yaz(yol: Path, veri: list) -> None:
        try:
            yol.parent.mkdir(parents=True, exist_ok=True)
            gecici = yol.with_suffix(".tmp")
            with open(gecici, "w", encoding="utf-8") as f:
                json.dump(veri, f, ensure_ascii=False)
            os.replace(gecici, yol)
        except Exception as hata:
            logger.warning("hafıza yazılamadı (%s): %s", yol.name, hata)

    # ------------------------------------------------------------------
    # Konuşma günlüğü

    def konusma_ekle(self, rol: str, metin: str, kaynak: str = "") -> None:
        """rol: 'kullanici' | 'asistan'"""
        metin = gizle(str(metin or "")).strip()[:MAKS_METIN]
        if not metin or rol not in ("kullanici", "asistan"):
            return
        with self._kilit:
            self._konusma.append({"rol": rol, "metin": metin, "zaman": time.time(), "kaynak": kaynak})
            del self._konusma[:-MAKS_KONUSMA]
            self._yaz(self._konusma_yolu, self._konusma)

    def son(self, adet: int = 12, haric: str = None) -> list:
        """Son mesajlar, baglam.py ile aynı biçimde: [{'rol', 'icerik'}].
        haric: şu an işlenen mesaj (günlüğe zaten girdi) - tekrarlanmasın diye çıkarılır."""
        with self._kilit:
            kayitlar = list(self._konusma)
        if haric:
            hedef = gizle(haric).strip()[:MAKS_METIN]
            if kayitlar and kayitlar[-1]["rol"] == "kullanici" and kayitlar[-1]["metin"] == hedef:
                kayitlar = kayitlar[:-1]
        return [{"rol": k["rol"], "icerik": k["metin"]} for k in kayitlar[-adet:]]

    def konusmada_ara(self, sorgu: str, haric_son: int = 0, adet: int = 5) -> list:
        """Eski konuşmalarda anahtar kelime eşleşmesi. [(zaman, rol, metin)] en iyi eşleşenler."""
        anahtar = _kokler(sorgu)
        if not anahtar:
            return []
        with self._kilit:
            havuz = self._konusma[:-haric_son] if haric_son else list(self._konusma)
        puanli = []
        for k in havuz:
            ortak = len(anahtar & _kokler(k["metin"]))
            if ortak:
                puanli.append((ortak, k["zaman"], k))
        puanli.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [(k["zaman"], k["rol"], k["metin"]) for _, _, k in puanli[:adet]]

    # ------------------------------------------------------------------
    # Anılar

    def hatirla(self, metin: str) -> tuple:
        """(başarılı, mesaj)"""
        metin = " ".join(str(metin or "").split())[:500]
        if len(metin) < 3:
            return False, "Neyi hatırlamam gerektiğini anlayamadım."
        if gizli_mi(metin):
            return False, ("Bunu kaydetmiyorum: şifre, anahtar ya da kart/kimlik numarası gibi "
                           "gizli bir bilgi içeriyor gibi görünüyor.")
        with self._kilit:
            if any(_kucuk(a["metin"]) == _kucuk(metin) for a in self._anilar):
                return True, "Bunu zaten biliyorum."
            self._anilar.append({"id": uuid.uuid4().hex[:8], "metin": metin, "zaman": time.time()})
            del self._anilar[:-MAKS_ANI]
            self._yaz(self._ani_yolu, self._anilar)
            self._vault_yaz()
        return True, f"Tamam, hatırlayacağım: {metin}"

    def unut(self, eslesme: str, hepsi: bool = False) -> tuple:
        """(silinen sayısı, mesaj). Birden fazla eşleşirse 'hepsi' istenmedikçe silmez."""
        kok = _kokler(eslesme)
        kucuk = _kucuk(eslesme).strip()
        if not kucuk:
            return 0, "Neyi unutmam gerektiğini anlayamadım."
        with self._kilit:
            eslesen = [a for a in self._anilar
                       if kucuk in _kucuk(a["metin"]) or (kok and kok <= _kokler(a["metin"]))]
            if not eslesen:
                return 0, "Böyle bir şey hatırlamıyorum."
            if len(eslesen) > 1 and not hepsi:
                liste = "\n".join(f"- {a['metin']}" for a in eslesen[:6])
                return 0, ("Birden fazla anı eşleşti, hangisini unutayım? Daha özel yaz ya da "
                           f"'hepsini unut' de:\n{liste}")
            silinecek = {a["id"] for a in eslesen}
            self._anilar = [a for a in self._anilar if a["id"] not in silinecek]
            self._yaz(self._ani_yolu, self._anilar)
            self._vault_yaz()
        return len(eslesen), f"Unuttum ({len(eslesen)} anı silindi)."

    def listele(self) -> list:
        with self._kilit:
            return [a["metin"] for a in self._anilar]

    def ilgili_anilar(self, sorgu: str, adet: int = 15) -> list:
        with self._kilit:
            anilar = list(self._anilar)
        if len(anilar) <= adet:
            return [a["metin"] for a in anilar]
        anahtar = _kokler(sorgu)
        puanli = sorted(anilar, key=lambda a: (len(anahtar & _kokler(a["metin"])), a["zaman"]), reverse=True)
        return [a["metin"] for a in puanli[:adet]]

    # ------------------------------------------------------------------
    # Yapay zekaya verilecek bağlam metni

    def baglam_blogu(self, sorgu: str, haric_son: int = 12) -> str:
        parcalar = []
        anilar = self.ilgili_anilar(sorgu)
        if anilar:
            parcalar.append("Kullanıcı hakkında hatırladıkların:\n" + "\n".join(f"- {a}" for a in anilar))
        eski = self.konusmada_ara(sorgu, haric_son=haric_son, adet=4)
        if eski:
            satirlar = [f"[{_tarih(z)}] {'Kullanıcı' if r == 'kullanici' else 'Sen'}: {m[:220]}"
                        for z, r, m in sorted(eski)]
            parcalar.append("Daha eski konuşmalardan ilgili parçalar:\n" + "\n".join(satirlar))
        return "\n\n".join(parcalar)

    # ------------------------------------------------------------------

    def _vault_yaz(self) -> None:
        """Anıları Obsidian'a okunabilir not olarak yazar (klasör yoksa sessizce atlar)."""
        try:
            if self._vault is None or not self._vault.is_dir():
                return
            klasor = self._vault / "Bubble"
            klasor.mkdir(exist_ok=True)
            satirlar = ["# Bubble Hafızası", "",
                        "> Bu dosya Bubble tarafından otomatik yazılır; elle yaptığın değişiklikler geri alınır.",
                        "> Silmek için Bubble'a 'bunu unut: ...' de.", ""]
            satirlar += [f"- {a['metin']}  _({_tarih(a['zaman'])})_" for a in self._anilar]
            (klasor / "Hafıza.md").write_text("\n".join(satirlar) + "\n", encoding="utf-8")
        except Exception as hata:
            logger.warning("Obsidian hafıza notu yazılamadı: %s", hata)

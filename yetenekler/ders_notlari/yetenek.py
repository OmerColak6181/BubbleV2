"""
yetenekler/ders_notlari/yetenek.py

Obsidian'daki ders notlarında konuya göre arama yapar, en ilgili parçaları seçip
ekrana post-it olarak yapıştırır. LLM çağrısı YOK (RPM yemez): kelime eşleşmesiyle seçer.

Vault: BUBBLE_OBSIDIAN_VAULT ya da ~/Belgeler/Obsidian Notes/Notlar. Sadece belirli bir
alt klasörde aramak için ~/.config/bubble/ayarlar.json içine "ders_klasoru": "Dersler" yaz.
Bubble/, .obsidian, .trash ve Silinenler klasörleri taranmaz.
"""

import os
import re
from pathlib import Path

from cekirdek import ayarlar_deposu as ayar
from yetenekler.temel_yetenek import TemelYetenek

_VARSAYILAN_VAULT = Path.home() / "Belgeler" / "Obsidian Notes" / "Notlar"
_ATLA = {"Bubble", ".obsidian", ".trash", "Silinenler"}
_DOSYA_SINIRI = 3000
_OKUMA_SINIRI = 300_000
_PARCA_KARAKTER = 1400
_EN_COK_NOT = 2

_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})
_DURAK = {"ile", "icin", "olan", "bir", "ve", "veya", "bana", "benim", "notlarimdan", "notlarimda",
          "notlarim", "notlar", "notum", "notumdan", "ekrana", "ekranima", "ekranda", "yapistir",
          "yapistirir", "goster", "bilgi", "bilgileri", "bilgiyi", "hakkinda", "ilgili", "ait",
          "olarak", "bubble", "lutfen", "sec", "sunu", "bunu", "cikar", "bul", "getir", "ders",
          "dersi", "dersten", "dersinden", "dersin", "dersim", "not", "nota", "notu"}


def _fold(t: str) -> str:
    return (t or "").translate(_FOLD).lower()


def _kokler(konu: str) -> list:
    kelimeler = re.findall(r"[a-z0-9]+", _fold(konu))
    sonuc = []
    for k in kelimeler:
        if len(k) < 3 or k in _DURAK:
            continue
        k = k[:6]  # Türkçe ekler için kaba kök
        if k not in sonuc:
            sonuc.append(k)
    return sonuc


def _temizle(metin: str) -> str:
    if metin.startswith("---"):
        son = metin.find("\n---", 3)
        if son != -1:
            metin = metin[son + 4:]
    metin = re.sub(r"!\[\[[^\]]*\]\]", "", metin)
    metin = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", metin)
    metin = re.sub(r"\[\[([^\]]*)\]\]", r"\1", metin)
    return metin


def _parcala(metin: str) -> list:
    """[(baslik, parca)] - boş satır ve başlıklarda bölünür, uzun parçalar kısaltılır."""
    sonuc, baslik, cur = [], "", []

    def bosalt():
        if cur:
            sonuc.append((baslik, "\n".join(cur).strip()))
            cur.clear()

    for satir in metin.replace("\r", "").split("\n"):
        if satir.lstrip().startswith("#"):
            bosalt()
            baslik = satir.lstrip("# ").strip()
        elif not satir.strip():
            bosalt()
        else:
            cur.append(satir.rstrip())
            if sum(len(x) for x in cur) > 500:
                bosalt()
    bosalt()
    return [(b, p) for b, p in sonuc if p]


class DersNotlariYetenegi(TemelYetenek):

    def __init__(self):
        self.postit = None

    def postit_baglan(self, postit) -> None:
        self.postit = postit

    def manifest(self) -> dict:
        return {
            "isim": "ders_notlari",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "ekrana_yapistir",
                    "parametreler": {"konu": "str (hangi konu/ders bilgisi isteniyor)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [],
        }

    def aktif_mi(self) -> bool:
        return True

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon != "ekrana_yapistir":
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")
        if self.postit is None:
            return self.basarisiz_sonuc("post-it sistemi henüz bağlanmadı.")
        konu = (params.get("konu") or "").strip()
        kokler = _kokler(konu)
        if not kokler:
            return self.basarisiz_sonuc("Hangi konunun notunu getireyim? Bir konu söyle.")
        try:
            return self._ara_ve_yapistir(konu, kokler)
        except Exception as hata:
            return self.basarisiz_sonuc(f"ders notları aranırken hata: {hata}")

    # ------------------------------------------------------------------

    def _kok_klasor(self) -> Path:
        vault = Path(os.environ.get("BUBBLE_OBSIDIAN_VAULT", "").strip() or _VARSAYILAN_VAULT)
        alt = str(ayar.al("ders_klasoru", "") or "").strip()
        return vault / alt if alt else vault

    def _dosyalar(self, kok: Path) -> list:
        sonuc = []
        for p in kok.rglob("*.md"):
            ust = p.relative_to(kok).parts[:-1]
            if any(x in _ATLA or x.startswith(".") for x in ust):
                continue
            sonuc.append(p)
            if len(sonuc) >= _DOSYA_SINIRI:
                break
        return sonuc

    def _ara_ve_yapistir(self, konu: str, kokler: list) -> dict:
        kok = self._kok_klasor()
        if not kok.exists():
            return self.basarisiz_sonuc(f"Obsidian klasörü bulunamadı: {kok}")

        puanli = []
        for p in self._dosyalar(kok):
            try:
                ham = p.read_text(encoding="utf-8", errors="ignore")[:_OKUMA_SINIRI]
            except Exception:
                continue
            ad, govde = _fold(p.stem), _fold(ham)
            eslesen = sum(1 for k in kokler if k in ad or k in govde)
            if not eslesen:
                continue
            puan = eslesen * 10 + sum(5 for k in kokler if k in ad) + sum(min(govde.count(k), 5) for k in kokler)
            puanli.append((puan, p, ham))
        if not puanli:
            return self.basarisiz_sonuc(f"Notlarında '{konu}' ile eşleşen bir şey bulamadım.")
        puanli.sort(key=lambda x: x[0], reverse=True)

        yapistirilan = []
        for _, p, ham in puanli[:_EN_COK_NOT]:
            parcalar = _parcala(_temizle(ham))
            adaylar = []
            for sira, (baslik, parca) in enumerate(parcalar):
                f = _fold(baslik + " " + parca)
                esl = sum(1 for k in kokler if k in f)
                if esl:
                    adaylar.append((esl * 3 + sum(min(f.count(k), 3) for k in kokler), sira, baslik, parca))
            if not adaylar:
                continue
            adaylar.sort(key=lambda x: x[0], reverse=True)
            secilen, toplam = [], 0
            for _, sira, baslik, parca in adaylar:
                if toplam + len(parca) > _PARCA_KARAKTER and secilen:
                    break
                secilen.append((sira, baslik, parca))
                toplam += len(parca)
            secilen.sort(key=lambda x: x[0])
            satirlar, son_baslik = [], None
            for _, baslik, parca in secilen:
                if baslik and baslik != son_baslik:
                    satirlar.append(f"▸ {baslik}")
                    son_baslik = baslik
                satirlar.append(parca)
            self.postit.goster(p.stem, "\n\n".join(satirlar), "mavi")
            yapistirilan.append(p.stem)

        if not yapistirilan:
            return self.basarisiz_sonuc(f"Notlarında '{konu}' ile ilgili bir parça seçemedim.")
        return self.basarili_sonuc("Ekrana yapıştırdım: " + ", ".join(yapistirilan))

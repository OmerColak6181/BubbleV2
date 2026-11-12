"""
arayuz/not_yoneticisi.py

Notlar ve hatırlatıcılar - TEK sistem: bir not yazarsın, istersen ona tarih/saat verirsin;
saat verdiysen vakti gelince Bubble hatırlatır.

- Her not Obsidian vault'unda AYRI bir Markdown dosyasıdır:
    <vault>/Bubble/2026-10-08 1420 - Başlık.md
  (başında Obsidian "özellikler" bloğu: bubble_id, olusturma, hatirlat, durum, kaynak).
  Vault yolu: BUBBLE_OBSIDIAN_VAULT ortam değişkeni, yoksa ~/Belgeler/Obsidian Notes/Notlar.
  Vault bulunamazsa ~/.cache/masaustu-pet/notlar_md/ kullanılır.
- Küçük bir indeks (~/.cache/masaustu-pet/notlar.json) hatırlatma zamanlarını ve
  "bildirildi" durumunu tutur. Obsidian'da silinen bir notun dosyası yoksa indeksten düşer.
- Silme = dosya <vault>/Bubble/Silinenler/ klasörüne taşınır (geri alınabilir).
- Hatırlatma: sistem tepsisi bildirimi (hologram kapalıyken de görünür) + hologram açıksa
  Bubble'ın sesli/yazılı hatırlatması. Bubble kapalıyken kaçırılan hatırlatmalar açılışta
  "kaçırıldı" diye verilir.

zaman_coz(): Türkçe doğal zaman ifadeleri ("yarın 18'de", "2 saat sonra", "pazartesi 09.00",
"10 ekim 14:00", "bu akşam"...) -> datetime.
"""

import json
import logging
import os
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer

logger = logging.getLogger("arayuz.not_yoneticisi")

_VARSAYILAN_VAULT = Path.home() / "Belgeler" / "Obsidian Notes" / "Notlar"
_YEDEK_KLASOR = Path.home() / ".cache" / "masaustu-pet" / "notlar_md"
_ALT_KLASOR = "Bubble"
_INDEKS_YOLU = Path.home() / ".cache" / "masaustu-pet" / "notlar.json"
_KONTROL_ARALIGI_MS = 20_000
_KACIRILDI_DAKIKA = 3
_VARSAYILAN_ERTELEME_DK = 10

# ----------------------------------------------------------------------
# Türkçe zaman ifadesi çözümleyici

_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})
_AYLAR = {"ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7,
          "agustos": 8, "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12}
_GUNLER = {"pazartesi": 0, "sali": 1, "carsamba": 2, "persembe": 3, "cuma": 4, "cumartesi": 5, "pazar": 6}
_PERIYOT_SAATI = {"sabah": 9, "ogle": 12, "ogleden sonra": 15, "aksam": 19, "gece": 22}


def _fold(t: str) -> str:
    return t.translate(_FOLD).lower().replace("’", "'").replace("`", "'")


def zaman_coz(metin, simdi=None):
    """Türkçe zaman ifadesini datetime'a çevirir; anlaşılamazsa ya da geçmişteyse None.
    Tüm cümle üzerinde arama yapar ("yarın 18'de ödev hatırlat" de çalışır)."""
    simdi = (simdi or datetime.now()).replace(second=0, microsecond=0)
    t = _fold(str(metin or "")).strip()
    if not t:
        return None

    if re.search(r"\bdun\b|\bgecen\b|\bgecmis\b", t):  # "dün", "geçen hafta": geçmişe hatırlatıcı kurulmaz
        return None

    # 1) ISO: 2026-10-09T18:00 / 2026-10-09 18:00
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[t ]+(\d{1,2}):(\d{2}))?", t)
    if m:
        try:
            dt = datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4] or 9), int(m[5] or 0))
        except ValueError:
            return None
        return dt if dt > simdi else None

    # 2) göreli: "2 saat sonra", "30 dakika sonra", "1,5 saat sonra", "3 gün sonra"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(saat|sa|dakika|dk|gun|hafta)\s*(?:sonra|icinde)", t)
    if m:
        n = float(m[1].replace(",", "."))
        birim = m[2]
        if birim in ("saat", "sa"):
            return simdi + timedelta(hours=n)
        if birim in ("dakika", "dk"):
            return simdi + timedelta(minutes=n)
        if birim == "gun":
            return simdi + timedelta(days=n)
        return simdi + timedelta(weeks=n)

    work = t
    tarih = None            # (yil|None, ay, gun)
    gun_farki = None
    hedef_gun = None

    m = re.search(r"\b(\d{1,2})\s+(" + "|".join(_AYLAR) + r")(?:\s+(\d{4}))?\b", work)
    if m:
        tarih = (int(m[3]) if m[3] else None, _AYLAR[m[2]], int(m[1]))
        work = work[:m.start()] + " " + work[m.end():]

    if re.search(r"\bbugun\b|\bbu aksam\b|\bbu gece\b|\bbu sabah\b", work):
        gun_farki = 0
    elif re.search(r"\byarin\b", work):
        gun_farki = 1
    mg = re.search(r"\b(" + "|".join(sorted(_GUNLER, key=len, reverse=True)) + r")\b", work)
    if mg:
        hedef_gun = _GUNLER[mg[1]]
    haftaya = bool(re.search(r"\bhaftaya\b|\bgelecek hafta\b", work))

    if tarih is None and gun_farki is None and hedef_gun is None:  # 10.10 / 10/10/2026
        m = re.search(r"\b(\d{1,2})([./])(\d{1,2})(?:[./](\d{4}))?\b", work)
        if m:
            x, ayrac, y, yil = int(m[1]), m[2], int(m[3]), m[4]
            if (ayrac == "/" or yil or y <= 12) and 1 <= x <= 31 and 1 <= y <= 12 \
                    and not re.search(r"saat\s*$", work[:m.start()]):
                tarih = (int(yil) if yil else None, y, x)
                work = work[:m.start()] + " " + work[m.end():]

    # saat
    saat = dak = None
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", work)
    if not m:
        m = re.search(r"\bsaat\s*(\d{1,2})(?:[.:](\d{2}))?\b", work)
    if not m:
        m = re.search(r"\b(\d{1,2})\s*'\s*(?:d[ea]|t[ea]|[ea])\b", work)
    if not m and (gun_farki is not None or hedef_gun is not None or tarih is not None):
        m = re.search(r"\b(\d{1,2})\.(\d{2})\b", work)
    if m:
        saat = int(m[1])
        dak = int(m[2]) if m.lastindex and m.lastindex >= 2 and m[2] else 0
        if not (0 <= saat <= 23 and 0 <= dak <= 59):
            return None

    periyot = next((ad for ad in ("ogleden sonra", "ogle", "aksam", "sabah", "gece")
                    if re.search(r"\b" + ad + r"\b", work)), None)
    if periyot and saat is not None:
        if periyot in ("aksam", "ogleden sonra") and saat < 12:
            saat += 12
        elif periyot == "gece" and 6 <= saat <= 11:
            saat += 12
        elif periyot == "ogle" and saat < 11:
            saat += 12
    elif periyot:
        saat, dak = _PERIYOT_SAATI[periyot], 0

    bugun = datetime(simdi.year, simdi.month, simdi.day)
    yil_belirli = True
    if tarih is not None:
        yil_belirli = tarih[0] is not None
        try:
            taban = datetime(tarih[0] or simdi.year, tarih[1], tarih[2])
        except ValueError:
            return None
    elif gun_farki is not None:
        taban = bugun + timedelta(days=gun_farki)
    elif hedef_gun is not None:
        if haftaya:
            taban = bugun - timedelta(days=bugun.weekday()) + timedelta(days=7 + hedef_gun)
        else:
            taban = bugun + timedelta(days=(hedef_gun - bugun.weekday()) % 7)
    elif saat is not None:
        taban = bugun
    else:
        return None

    if saat is None:
        saat, dak = 9, 0
    dt = taban.replace(hour=saat, minute=dak)
    if dt <= simdi:
        if tarih is not None and not yil_belirli:
            dt = dt.replace(year=dt.year + 1)
        elif hedef_gun is not None and not haftaya:
            dt += timedelta(days=7)
        elif gun_farki is None and tarih is None and hedef_gun is None:
            dt += timedelta(days=1)  # sadece saat verildi ve bugün geçmiş
        else:
            return None
    return dt


# ----------------------------------------------------------------------

def _dosya_adi_temizle(metin: str, sinir: int = 60) -> str:
    t = re.sub(r'[\\/:*?"<>|#^\[\]\n\r\t]+', " ", metin)
    t = re.sub(r"\s+", " ", t).strip(" .")
    if len(t) > sinir:
        t = t[:sinir].rsplit(" ", 1)[0] or t[:sinir]
    return t or "Not"


class NotYoneticisi(QObject):
    def __init__(self, hologram_sunucu, kucuk_bubble=None, vault=None, indeks=None, simdi_fn=None):
        super().__init__()
        self._hologram = hologram_sunucu
        self._kucuk = kucuk_bubble
        self._tepsi = None
        self._simdi = simdi_fn or datetime.now
        kok = Path(vault) if vault else Path(os.environ.get("BUBBLE_OBSIDIAN_VAULT", "").strip() or _VARSAYILAN_VAULT)
        if not kok.exists():
            print(f"[notlar] Obsidian vault bulunamadı ({kok}) - notlar {_YEDEK_KLASOR} içine yazılacak.",
                  file=sys.stderr)
            kok = _YEDEK_KLASOR
        self._klasor = kok / _ALT_KLASOR
        self._indeks_yolu = Path(indeks) if indeks else _INDEKS_YOLU
        self._notlar = self._yukle()
        self._son_hatirlatilan = ""
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._kontrol)
        self._zamanlayici.start(_KONTROL_ARALIGI_MS)
        QTimer.singleShot(8000, self._kontrol)

    def tepsi_baglan(self, tepsi) -> None:
        self._tepsi = tepsi

    # ------------------------------------------------------------------
    # Saklama

    def _yukle(self) -> list:
        try:
            with open(self._indeks_yolu, encoding="utf-8") as f:
                liste = json.load(f)
        except Exception:
            return []
        kalan = [n for n in liste if (self._klasor / n.get("dosya", "")).is_file()]
        if len(kalan) != len(liste):
            logger.info("%d not dosyası bulunamadı, indeksten düşürüldü.", len(liste) - len(kalan))
        return kalan

    def _kaydet(self) -> None:
        try:
            self._indeks_yolu.parent.mkdir(parents=True, exist_ok=True)
            gecici = self._indeks_yolu.with_suffix(".json.tmp")
            with open(gecici, "w", encoding="utf-8") as f:
                json.dump(self._notlar, f, ensure_ascii=False)
            gecici.replace(self._indeks_yolu)
        except Exception as e:
            print(f"[notlar] indeks kaydedilemedi: {e}", file=sys.stderr)

    def _yol(self, n: dict) -> Path:
        return self._klasor / n["dosya"]

    @staticmethod
    def _govde(yazi: str) -> str:
        if yazi.startswith("---\n"):
            son = yazi.find("\n---", 4)
            if son != -1:
                return yazi[son + 4:].lstrip("\n").rstrip()
        return yazi.strip()

    def _icerik(self, n: dict) -> str:
        try:
            return self._govde(self._yol(n).read_text(encoding="utf-8"))
        except Exception:
            return n.get("ozet", "")

    def _alan_guncelle(self, n: dict, **alanlar) -> None:
        """Dosyadaki özellikler bloğunda alanları günceller/ekler."""
        try:
            yol = self._yol(n)
            yazi = yol.read_text(encoding="utf-8")
            if not yazi.startswith("---\n") or yazi.find("\n---", 4) == -1:
                return
            son = yazi.find("\n---", 4)
            satirlar = yazi[4:son].split("\n")
            for ad, deger in alanlar.items():
                satirlar = [s for s in satirlar if not s.startswith(f"{ad}:")]
                if deger is not None:
                    satirlar.append(f"{ad}: {deger}")
            yol.write_text("---\n" + "\n".join(satirlar) + yazi[son:], encoding="utf-8")
        except Exception as e:
            print(f"[notlar] dosya güncellenemedi: {e}", file=sys.stderr)

    # ------------------------------------------------------------------
    # Çekirdek işlemler (ana thread'de çalışır)

    def _not_ekle(self, metin: str, zaman: str = "", baslik: str = "", hatirlatici: bool = False) -> dict:
        metin = (metin or "").strip()
        if not metin:
            return {"ok": False, "hata": "Notun içeriği boş."}
        simdi = self._simdi()
        hatirlat = None
        zaman_hatasi = False
        if (zaman or "").strip():
            hatirlat = zaman_coz(zaman, simdi)
            zaman_hatasi = hatirlat is None
        elif hatirlatici:
            hatirlat = zaman_coz(metin, simdi)  # saat cümlenin içinde olabilir
        if hatirlatici and hatirlat is None:
            return {"ok": False, "hata": "zaman", "zaman_verildi": bool((zaman or "").strip())}

        baslik = (baslik or "").strip() or _dosya_adi_temizle(metin.split("\n", 1)[0])
        self._klasor.mkdir(parents=True, exist_ok=True)
        govde_adi = _dosya_adi_temizle(baslik)
        dosya = f"{simdi:%Y-%m-%d %H%M} - {govde_adi}.md"
        sayac = 2
        while (self._klasor / dosya).exists():
            dosya = f"{simdi:%Y-%m-%d %H%M} - {govde_adi} ({sayac}).md"
            sayac += 1

        nid = uuid.uuid4().hex[:8]
        ozellikler = [f"bubble_id: {nid}", f"olusturma: {simdi.isoformat(timespec='minutes')}"]
        if hatirlat:
            ozellikler.append(f"hatirlat: {hatirlat.isoformat(timespec='minutes')}")
        ozellikler += ["durum: acik", "kaynak: bubble"]
        try:
            (self._klasor / dosya).write_text("---\n" + "\n".join(ozellikler) + "\n---\n\n" + metin + "\n",
                                              encoding="utf-8")
        except Exception as e:
            return {"ok": False, "hata": f"Not dosyası yazılamadı: {e}"}

        n = {"id": nid, "dosya": dosya, "baslik": baslik, "ozet": re.sub(r"\s+", " ", metin)[:200],
             "hatirlat": hatirlat.isoformat(timespec="minutes") if hatirlat else None,
             "durum": "acik", "olusturma": simdi.isoformat(timespec="minutes"), "bildirildi": False}
        self._notlar.append(n)
        self._kaydet()
        return {"ok": True, "not": n, "hatirlat": hatirlat, "zaman_hatasi": zaman_hatasi}

    def _coz(self, eslesme: str, havuz: list = None) -> dict:
        havuz = self._notlar if havuz is None else havuz
        if not havuz:
            return {"hata": "Eşleşecek not yok."}
        g = _fold((eslesme or "").strip())
        for n in havuz:
            if n["id"] == (eslesme or "").strip():
                return {"not": n}
        if g in ("", "son", "bu", "su", "bunu", "sunu", "son not", "bu not", "su not", "bu hatirlatma"):
            n = (next((x for x in havuz if x["id"] == self._son_hatirlatilan), None)
                 or sorted(havuz, key=lambda x: x["olusturma"])[-1])
            return {"not": n}
        adaylar = [n for n in havuz if g in _fold(n["baslik"]) or g in _fold(n.get("ozet", ""))]
        if not adaylar:
            return {"hata": f'"{eslesme}" ile eşleşen bir not bulamadım.'}
        if len(adaylar) > 1:
            return {"hata": "Birden fazla not eşleşti, biraz daha net söyle.",
                    "adaylar": [self._satir(n) for n in adaylar[:5]]}
        return {"not": adaylar[0]}

    def _zaman_yaz(self, dt: datetime) -> str:
        simdi = self._simdi()
        if dt.date() == simdi.date():
            return f"bugün {dt:%H:%M}"
        if dt.date() == (simdi + timedelta(days=1)).date():
            return f"yarın {dt:%H:%M}"
        return f"{dt:%d.%m %H:%M}" if dt.year == simdi.year else f"{dt:%d.%m.%Y %H:%M}"

    def _satir(self, n: dict) -> str:
        isaret = "[x]" if n["durum"] == "tamam" else "[ ]"
        ek = ""
        if n.get("hatirlat") and n["durum"] == "acik":
            ek = f"  ⏰ {self._zaman_yaz(datetime.fromisoformat(n['hatirlat']))}"
        return f"{isaret} {n['baslik']}{ek}"

    def _listele(self, filtre: str = "") -> list:
        f = _fold((filtre or "").strip())
        acik = [n for n in self._notlar if n["durum"] == "acik"]
        if f in ("", "acik", "notlar", "notlarim", "hepsi", "tumu"):
            return sorted(acik, key=lambda n: n["olusturma"], reverse=True)
        if f.startswith("hatirlat"):
            return sorted([n for n in acik if n.get("hatirlat")], key=lambda n: n["hatirlat"])
        if f in ("tamam", "tamamlanan", "tamamlanmis", "bitti", "bitenler"):
            return sorted([n for n in self._notlar if n["durum"] == "tamam"],
                          key=lambda n: n["olusturma"], reverse=True)
        if f == "bugun":
            bugun = self._simdi().date().isoformat()
            return sorted([n for n in acik if (n.get("hatirlat") or "").startswith(bugun)], key=lambda n: n["hatirlat"])
        return self._ara(filtre)

    def _ara(self, kelime: str) -> list:
        k = _fold((kelime or "").strip())
        if not k:
            return []
        sonuc = []
        for n in self._notlar:
            if k in _fold(n["baslik"]) or k in _fold(self._icerik(n)):
                sonuc.append(n)
        return sorted(sonuc, key=lambda n: n["olusturma"], reverse=True)

    def _tamamla(self, eslesme: str) -> dict:
        s = self._coz(eslesme, [n for n in self._notlar if n["durum"] == "acik"])
        if "not" not in s:
            return {"ok": False, **s}
        n = s["not"]
        n["durum"] = "tamam"
        self._alan_guncelle(n, durum="tamam")
        self._kaydet()
        return {"ok": True, "not": n}

    def _sil(self, eslesme: str) -> dict:
        s = self._coz(eslesme)
        if "not" not in s:
            return {"ok": False, **s}
        n = s["not"]
        try:
            hedef = self._klasor / "Silinenler"
            hedef.mkdir(parents=True, exist_ok=True)
            yol = self._yol(n)
            yeni = hedef / yol.name
            sayac = 2
            while yeni.exists():
                yeni = hedef / f"{yol.stem} ({sayac}){yol.suffix}"
                sayac += 1
            yol.replace(yeni)
        except Exception as e:
            return {"ok": False, "hata": f"Dosya taşınamadı: {e}"}
        self._notlar = [x for x in self._notlar if x["id"] != n["id"]]
        self._kaydet()
        return {"ok": True, "not": n}

    def _ertele(self, eslesme: str, zaman: str = "") -> dict:
        s = self._coz(eslesme, [n for n in self._notlar if n["durum"] == "acik" and n.get("hatirlat")])
        if "not" not in s:
            return {"ok": False, **s}
        n = s["not"]
        simdi = self._simdi()
        yeni = zaman_coz(zaman, simdi) if (zaman or "").strip() else simdi + timedelta(minutes=_VARSAYILAN_ERTELEME_DK)
        if yeni is None:
            return {"ok": False, "hata": "zaman"}
        n["hatirlat"] = yeni.isoformat(timespec="minutes")
        n["bildirildi"] = False
        self._alan_guncelle(n, hatirlat=n["hatirlat"])
        self._kaydet()
        return {"ok": True, "not": n, "hatirlat": yeni}

    # ------------------------------------------------------------------
    # Hatırlatma zamanlayıcısı

    def _bildir(self, metin: str) -> bool:
        teslim = False
        if self._tepsi is not None:
            try:
                from PyQt6.QtCore import QCoreApplication
                from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
                # QApplication yoksa (test/başsız çalışma) supportsMessages() çağrılamaz; varsay: destekli
                destek = (not isinstance(QCoreApplication.instance(), QApplication)
                          or QSystemTrayIcon.supportsMessages())
                if destek:
                    self._tepsi.showMessage("Bubble", metin, QSystemTrayIcon.MessageIcon.Information, 20000)
                    teslim = True
            except Exception as e:
                print(f"[notlar] tepsi bildirimi gösterilemedi: {e}", file=sys.stderr)
        if self._hologram.bagli_mi():
            self._hologram.proaktif_soyle(metin)
            teslim = True
        if teslim and self._kucuk is not None:
            self._kucuk.set_konusuyor(True)
            QTimer.singleShot(8000, lambda: self._kucuk.set_konusuyor(False))
        return teslim

    def _kontrol(self) -> None:
        simdi = self._simdi()
        vadesi = []
        for n in self._notlar:
            if n["durum"] == "acik" and n.get("hatirlat") and not n.get("bildirildi"):
                zaman = datetime.fromisoformat(n["hatirlat"])
                if zaman <= simdi:
                    vadesi.append((zaman, n))
        if not vadesi:
            return
        vadesi.sort(key=lambda x: x[0])
        satirlar = []
        for zaman, n in vadesi:
            kacirildi = simdi - zaman > timedelta(minutes=_KACIRILDI_DAKIKA)
            ek = f" (kaçırıldı: {self._zaman_yaz(zaman)})" if kacirildi else ""
            satirlar.append((n, ek))
        if len(satirlar) == 1:
            n, ek = satirlar[0]
            metin = f"⏰ Hatırlatma{ek}:\n{self._icerik(n)[:300]}"
        else:
            metin = f"⏰ {len(satirlar)} hatırlatma:\n" + "\n".join(f"- {n['baslik']}{ek}" for n, ek in satirlar[:6])
            if len(satirlar) > 6:
                metin += f"\n... ve {len(satirlar) - 6} tane daha"
        if not self._bildir(metin):
            return  # ne tepsi ne hologram - bir sonraki turda tekrar dene
        for n, _ in satirlar:
            n["bildirildi"] = True
        self._son_hatirlatilan = satirlar[-1][0]["id"]
        self._kaydet()

    # ------------------------------------------------------------------
    # Yeteneğin çağırdığı arayüz (worker thread'den çağrılır -> ana thread'e taşınır)

    def _ana(self, fn):
        return self._hologram.ana_thread_de(fn)

    _ZAMAN_ORNEGI = "Örneğin: 'yarın 18:00', '2 saat sonra', 'pazartesi 09.00', '10 ekim 14:00'."

    def ekle(self, metin: str, zaman: str = "", baslik: str = "", hatirlatici: bool = False) -> str:
        s = self._ana(lambda: self._not_ekle(metin, zaman, baslik, hatirlatici))
        if not s["ok"]:
            if s["hata"] == "zaman":
                if s.get("zaman_verildi"):
                    return "Verdiğin zamanı anlayamadım ya da geçmişte kaldı. " + self._ZAMAN_ORNEGI
                return "Ne zaman hatırlatayım? " + self._ZAMAN_ORNEGI
            return s["hata"]
        n = s["not"]
        yer = f"Obsidian > {_ALT_KLASOR}/{n['dosya']}"
        if s["hatirlat"]:
            return f'Tamam, "{n["baslik"]}" için {self._zaman_yaz(s["hatirlat"])} hatırlatacağım. ({yer})'
        if s["zaman_hatasi"]:
            return (f'Notu kaydettim ({yer}) ama verdiğin zamanı anlayamadığım için hatırlatıcı koymadım. '
                    + self._ZAMAN_ORNEGI)
        return f'Notu kaydettim: "{n["baslik"]}". ({yer})'

    def listele(self, filtre: str = "") -> str:
        liste = self._ana(lambda: self._listele(filtre))
        if not liste:
            return "Bu filtreyle eşleşen not yok." if (filtre or "").strip() else "Açık notun yok."
        satirlar = [f"- {self._satir(n)}" for n in liste[:15]]
        if len(liste) > 15:
            satirlar.append(f"... ve {len(liste) - 15} tane daha")
        return f"{len(liste)} not:\n" + "\n".join(satirlar)

    def ara(self, kelime: str) -> str:
        if not (kelime or "").strip():
            return "Ne arayayım? Bir kelime söyle."
        liste = self._ana(lambda: self._ara(kelime))
        if not liste:
            return f"'{kelime}' geçen not bulamadım."
        satirlar = [f"- {self._satir(n)}" for n in liste[:10]]
        return f"'{kelime}' için {len(liste)} not:\n" + "\n".join(satirlar)

    def oku(self, eslesme: str) -> str:
        def _oku():
            s = self._coz(eslesme)
            return (s["not"], self._icerik(s["not"])) if "not" in s else s
        s = self._ana(_oku)
        if isinstance(s, dict):
            return s["hata"] + ("\n" + "\n".join(f"- {a}" for a in s["adaylar"]) if s.get("adaylar") else "")
        n, metin = s
        return f"{n['baslik']}:\n{metin[:1500]}"

    def tamamla(self, eslesme: str) -> str:
        s = self._ana(lambda: self._tamamla(eslesme))
        if s["ok"]:
            return f'"{s["not"]["baslik"]}" tamamlandı olarak işaretlendi.'
        return s["hata"] + ("\n" + "\n".join(f"- {a}" for a in s["adaylar"]) if s.get("adaylar") else "")

    def sil(self, eslesme: str) -> str:
        s = self._ana(lambda: self._sil(eslesme))
        if s["ok"]:
            return f'"{s["not"]["baslik"]}" silindi (Obsidian > {_ALT_KLASOR}/Silinenler klasörüne taşındı, geri alabilirsin).'
        return s["hata"] + ("\n" + "\n".join(f"- {a}" for a in s["adaylar"]) if s.get("adaylar") else "")

    def ertele(self, eslesme: str = "", zaman: str = "") -> str:
        s = self._ana(lambda: self._ertele(eslesme, zaman))
        if s["ok"]:
            return f'"{s["not"]["baslik"]}" hatırlatması {self._zaman_yaz(s["hatirlat"])} saatine ertelendi.'
        if s.get("hata") == "zaman":
            return "Verdiğin zamanı anlayamadım. " + self._ZAMAN_ORNEGI
        return s["hata"] + ("\n" + "\n".join(f"- {a}" for a in s["adaylar"]) if s.get("adaylar") else "")

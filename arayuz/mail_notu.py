"""
arayuz/mail_notu.py

Yeni gelen (ve posta kutusunda okunmamış) maillerden "benden ne isteniyor?" çıkarır;
bir iş varsa Obsidian'a not + ekrana post-it yapıştırır. Reklam/bülten ise sessiz kalır.

RPM'i korumak için: ilk içe aktarmada (eski mailler) çalışmaz, tur başına en fazla 5 mail,
çağrılar arası 3 sn bekler, aynı mail ikinci kez işlenmez. LLM işi arka plan thread'inde.
Kapatılan göndericiler: tepsi > Arka Plan > "Mail notu: göndericileri seç…".
"""

import re
import sys
import threading
import time
from email.utils import parseaddr

from PyQt6.QtCore import QObject, pyqtSignal

from cekirdek import ayarlar_deposu as ayar

_TUR_SINIRI = 5
_BEKLEME_SN = 3.0

_SISTEM = (
    "Sana gelen bir maili değerlendiriyorsun. Alıcıdan bir işlem, başvuru, ödeme, teslim ya da "
    "son tarih bekleniyorsa, ne yapması gerektiğini TEK kısa Türkçe cümleyle yaz "
    "(örn: 'Deneyap hesabını oluştur'). Reklam, bülten, kampanya, bilgilendirme ya da yapılacak "
    "bir şey yoksa sadece YOK yaz. Başka hiçbir şey yazma."
)


def _kisa(kimden: str) -> str:
    ad, adres = parseaddr(kimden or "")
    return ad or adres or kimden or "?"


class MailNotCikarici(QObject):
    _not_hazir = pyqtSignal(object)

    def __init__(self, notlar, postit, llm=None, hologram=None):
        super().__init__()
        self._notlar = notlar
        self._postit = postit
        self._llm = llm
        self._hologram = hologram
        self._not_hazir.connect(self._notu_olustur)

    def isle(self, yeniler: list, ilk_aktarim: bool = False) -> None:
        """Ana thread'de çağrılır (MailIzleyici._sonucu_isle)."""
        # bilinen göndericiler menüdeki liste için hep kaydedilir
        bilinen = dict(ayar.al("bilinen_gondericiler", {}))
        for m in yeniler:
            if m.get("adres"):
                bilinen[m["adres"].lower()] = _kisa(m.get("kimden", ""))
        if len(bilinen) > 300:
            bilinen = dict(list(bilinen.items())[-300:])
        ayar.ayarla("bilinen_gondericiler", bilinen)

        if ilk_aktarim or not ayar.arka_plan_acik_mi("mail_notu", True):
            return
        kapali = {str(a).lower() for a in ayar.al("mail_not_kapali", [])}
        try:
            susturulan = {str(x).lower() for x in (self._hologram.mail_susturulanlar() or [])}
        except Exception:
            susturulan = set()
        islenen = list(ayar.al("mail_not_islenen", []))

        adaylar = []
        for m in yeniler:
            adres = (m.get("adres") or "").lower()
            if m.get("okundu_imap") or m.get("anahtar") in islenen:
                continue
            if adres in kapali or (adres and any(adres in s for s in susturulan)):
                continue
            adaylar.append(m)
        adaylar = adaylar[:_TUR_SINIRI]
        if not adaylar:
            return
        islenen += [m["anahtar"] for m in adaylar]
        ayar.ayarla("mail_not_islenen", islenen[-500:])
        threading.Thread(target=self._calis, args=(adaylar,), daemon=True).start()

    def _llm_al(self):
        if self._llm is None:
            from cekirdek.llm_istemcisi import NvidiaLLMIstemcisi
            self._llm = NvidiaLLMIstemcisi()
        return self._llm

    def _calis(self, adaylar: list) -> None:
        for i, m in enumerate(adaylar):
            if i:
                time.sleep(_BEKLEME_SN)
            try:
                girdi = (f"Gönderen: {m.get('kimden', '')}\nKonu: {m.get('konu', '')}\n"
                         f"İçerik: {(m.get('govde') or m.get('ozet') or '')[:1200]}")
                cevap = self._llm_al().tamamla(_SISTEM, girdi, [])
            except Exception as e:
                print(f"[mailnotu] LLM hatası, tur bırakıldı: {e}", file=sys.stderr)
                return
            gorev = re.sub(r"\s+", " ", (cevap or "").strip().strip("\"'`")).strip()
            if len(gorev) < 3 or gorev.lower().startswith(("yok", "hayır")):
                continue
            self._not_hazir.emit({"gorev": gorev[:200], "kimden": _kisa(m.get("kimden", "")),
                                  "konu": m.get("konu", "")})

    def _notu_olustur(self, d: dict) -> None:
        """Ana thread."""
        baslik = f"Mail: {d['kimden']} - {d['konu']}"[:70]
        metin = f"{d['gorev']}\n\nGönderen: {d['kimden']}\nKonu: {d['konu']}"
        nid = None
        try:
            s = self._notlar._not_ekle(metin, baslik=baslik)
            if s.get("ok"):
                nid = s["not"]["id"]
        except Exception as e:
            print(f"[mailnotu] not yazılamadı: {e}", file=sys.stderr)
        cb = (lambda: self._notlar._tamamla(nid)) if nid else None
        self._postit.goster(f"📧 {d['kimden']}", f"{d['gorev']}\n\nKonu: {d['konu']}", "sari", cb)

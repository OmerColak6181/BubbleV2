"""
arayuz/paylasimli_yurutucu.py

Bubble'ın birden fazla "giriş noktası" var: hologram (pygame), WhatsApp köprüsü
(whatsapp_koprusu.py)... Hepsi aynı paylaşımlı BaglamYoneticisi'ni (sohbet geçmişi,
aktif plan vb.) kullanıyor; aynı anda iki mesaj işlenirse ikisi aynı nesneyi eş zamanlı
değiştirmeye çalışır (race condition). Bu yüzden her an EN FAZLA BİR worker çalışır.

ESKİSİNDEN FARKI: Çekirdek meşgulken gelen istek artık reddedilmiyor ("meşgul"),
SIRAYA alınıyor (FIFO) ve sırası gelince çalışıyor.

- Sıra sınırı: 10 bekleyen istek. Dolduysa mesaj_baslat() False döner.
- oncelikli=True olan istek (örn. "ekranı kilitle") sıranın başına geçer; çalışan işi
  bölmez, sadece bekleyenlerin önüne girer.
- Takılı kalan iş: bir worker BUBBLE_GOREV_ZAMAN_ASIMI saniyeden (varsayılan 600) uzun
  sürerse isteğin sahibine hata bildirilir, sıradakine geçilir; takılan thread arkada
  bırakılır ve geç gelen sonuçları yok sayılır. (Eskiden bir iş sonsuza dek takılırsa
  tek slot kalıcı "meşgul" kalıyordu.)

Not: mesaj_baslat / bekleyenleri_iptal_et ANA Qt thread'inde çağrılmalı (hologram ve
WhatsApp köprüsü zaten öyle çağırıyor).
"""

import logging
import os
import threading
from collections import deque

from PyQt6.QtCore import QTimer

from arayuz.worker import CekirdekWorker

logger = logging.getLogger("arayuz.paylasimli_yurutucu")

SIRA_LIMITI = 10
GOREV_ZAMAN_ASIMI_SN = float(os.environ.get("BUBBLE_GOREV_ZAMAN_ASIMI", "600"))


class PaylasimliYurutucu:
    def __init__(self, niyet_analizci, yurutucu, baglam, worker_sinifi=CekirdekWorker, hafiza=None):
        self.hafiza = hafiza  # cekirdek/hafiza.py: her mesaj ve cevap kalıcı konuşma günlüğüne yazılır
        self.niyet_analizci = niyet_analizci
        self.yurutucu = yurutucu
        self.baglam = baglam
        self._worker_sinifi = worker_sinifi
        self._worker = None
        self._calisan_mesaj = ""
        self._sira = deque()
        self.ses = None  # cekirdek/ses.py: verilirse cevaplar sesli okunur (bubble_baslat.py bağlar)
        self._takili = []  # zaman aşımıyla bırakılan, hâlâ çalışıyor olabilecek worker'lar
        self._kilit = threading.Lock()
        # Özel modlar (örn. sosyal paylaşım oturumu): kanca(mesaj, yanit_cb, hata_cb, bitti_cb) -> True ise
        # mesajı kendisi cevaplamıştır, normal planlayıcıya/sohbet AI'sına gitmez. Ana Qt thread'inde çağrılır.
        self.mod_kancalari = []

    # ------------------------------------------------------------------

    def mesaj_baslat(self, mesaj: str, yanit_hazir_cb, hata_olustu_cb, bitti_cb,
                     *, sirada_cb=None, oncelikli: bool = False) -> bool:
        """Mesajı hemen başlatır ya da sıraya alır.

        Döner: True = kabul edildi (çalışıyor ya da sırada), False = sıra dolu.
        sirada_cb(n): istek sıraya alındıysa bir kez çağrılır (n = sıra numarası, 1 = bir sonraki).
        yanit_hazir_cb / hata_olustu_cb / bitti_cb: sırası gelip işlenince çağrılır."""
        if self.ses is not None:
            self.ses.sustur()  # yeni mesaj gelince eski konuşma kesilir
        gorev = {"mesaj": mesaj, "yanit": self._kayitli_yanit(yanit_hazir_cb),
                 "hata": hata_olustu_cb, "bitti": bitti_cb}
        for kanca in self.mod_kancalari:
            try:
                if kanca(mesaj, gorev["yanit"], hata_olustu_cb, bitti_cb):
                    self._hafizaya_yaz("kullanici", mesaj)
                    return True
            except Exception:
                logger.exception("mod kancası hatası")
        sira_no = 0
        with self._kilit:
            if self._worker is None:
                self._baslat(gorev)
            else:
                if len(self._sira) >= SIRA_LIMITI:
                    return False
                if oncelikli:
                    self._sira.appendleft(gorev)
                    sira_no = 1
                else:
                    self._sira.append(gorev)
                    sira_no = len(self._sira)
        if sira_no and sirada_cb is not None:
            try:
                sirada_cb(sira_no)
            except Exception:
                logger.exception("sirada_cb hatası")
        return True

    def _kayitli_yanit(self, cb):
        """Cevap verilince konuşma günlüğüne yazar ve (ses bağlıysa) sesli okur."""
        def sarmal(metin, *args):
            if self.hafiza is not None:
                try:
                    self.hafiza.konusma_ekle("asistan", metin)
                except Exception:
                    logger.exception("konuşma günlüğü (asistan) yazılamadı")
            if self.ses is not None:
                try:
                    self.ses.konus(metin)
                except Exception:
                    logger.exception("sesli okuma hatası")
            cb(metin, *args)
        return sarmal

    def _hafizaya_yaz(self, rol: str, metin: str) -> None:
        if self.hafiza is not None:
            try:
                self.hafiza.konusma_ekle(rol, metin)
            except Exception:
                logger.exception("konuşma günlüğü yazılamadı")

    def bos_mu(self) -> bool:
        """Çalışan da bekleyen de yoksa True (arayüzdeki 'konuşuyor' göstergesi için)."""
        return self._worker is None and not self._sira

    def durum(self) -> dict:
        return {"calisiyor": self._worker is not None, "calisan_mesaj": self._calisan_mesaj,
                "bekleyen": len(self._sira)}

    def bekleyenleri_iptal_et(self) -> int:
        """Sıradaki (henüz başlamamış) istekleri iptal eder; çalışan işe dokunmaz."""
        with self._kilit:
            bekleyenler = list(self._sira)
            self._sira.clear()
        for g in bekleyenler:
            self._cagir(g["hata"], "Bekleyen istek iptal edildi.")
            self._cagir(g["bitti"])
        return len(bekleyenler)

    # ------------------------------------------------------------------

    @staticmethod
    def _cagir(cb, *args) -> None:
        try:
            cb(*args)
        except Exception:
            logger.exception("callback hatası")

    def _baslat(self, gorev: dict) -> None:
        """Kilit ALTINDA çağrılır; self._worker boşken."""
        # İşlenmeye başlarken yaz: günlükteki sıra, işlenme sırasıdır (FIFO)
        self._hafizaya_yaz("kullanici", gorev["mesaj"])
        worker = self._worker_sinifi(self.niyet_analizci, self.yurutucu, self.baglam, gorev["mesaj"])
        self._worker = worker
        self._calisan_mesaj = gorev["mesaj"]
        worker.yanit_hazir.connect(gorev["yanit"])
        worker.hata_olustu.connect(gorev["hata"])
        worker.finished.connect(lambda w=worker, g=gorev: self._bitti(w, g))
        worker.start()
        if GOREV_ZAMAN_ASIMI_SN > 0:
            QTimer.singleShot(int(GOREV_ZAMAN_ASIMI_SN * 1000),
                              lambda w=worker, g=gorev: self._zaman_asimi(w, g))

    def _bitti(self, worker, gorev: dict) -> None:
        with self._kilit:
            if worker in self._takili:  # zaman aşımıyla zaten bırakılmıştı, geç bitti
                self._takili.remove(worker)
                worker.deleteLater()
                return
            if self._worker is not worker:
                return
            self._worker = None
            self._calisan_mesaj = ""
        worker.deleteLater()
        self._cagir(gorev["bitti"])
        self._siradakini_baslat()

    def _siradakini_baslat(self) -> None:
        with self._kilit:
            if self._worker is not None or not self._sira:
                return
            self._baslat(self._sira.popleft())

    def _zaman_asimi(self, worker, gorev: dict) -> None:
        with self._kilit:
            if self._worker is not worker:
                return  # zaten bitmiş
            self._worker = None
            self._calisan_mesaj = ""
            self._takili.append(worker)
        logger.error("Görev %s sn'yi aştı, takılı sayıldı: %r", GOREV_ZAMAN_ASIMI_SN, gorev["mesaj"][:60])
        for sinyal in (worker.yanit_hazir, worker.hata_olustu):  # geç gelen sonuçlar karışmasın
            try:
                sinyal.disconnect()
            except TypeError:
                pass
        self._cagir(gorev["hata"], "Bu istek çok uzun sürdü, iptal edip sıradakine geçtim.")
        self._cagir(gorev["bitti"])
        self._siradakini_baslat()

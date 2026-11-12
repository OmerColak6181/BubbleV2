"""
guvenlik/izleyici.py

Periyodik olarak (varsayılan 3.5 dakikada bir) kameradan bir kare alıp
kimin bilgisayar başında olduğuna bakar:
  - hiç yüz yoksa (kimse yok / uzaklaşılmış) -> direkt ekranı kilitler
    (uyarmanın anlamı yok, karşıda kimse yok)
  - yüz var ama kayıtlı kişi değilse -> uyarı + PIN sorar, doğru PIN
    girilmezse (ya da diyalog kapatılırsa) ekranı kilitler
  - kayıtlı kişiyse -> hiçbir şey yapmaz

Ekran kilitleme, sistem yeteneğiyle (yetenekler/sistem/yetenek.py)
AYNI komutu (loginctl lock-session) kullanır - iki farklı kilitleme
yolu olmasın diye.

Henüz yüz kaydı yapılmadıysa (kayitli_mi() False) hiçbir kontrol
yapmaz - "yüzümü kaydet" komutuyla (bkz. yetenekler/guvenlik/yetenek.py)
önce kayıt gerekiyor.
"""

import os
import subprocess
import time

from PyQt6.QtCore import QObject, QTimer

from guvenlik.yuz_tanima import YuzTanima
from guvenlik.kamera import kare_yakala, kareler_yakala
from guvenlik.kilit_ekrani import KilitEkrani

_VARSAYILAN_ARALIK_DK = 3.5


class YuzIzleyici(QObject):
    def __init__(self, aralik_dakika: float = None):
        super().__init__()
        self._tanima = YuzTanima()
        self._ertelenmis_kadar = 0.0
        self._kilit_ekrani = None

        aralik = aralik_dakika if aralik_dakika is not None else float(
            os.environ.get("YUZ_KILIDI_ARALIK_DK", _VARSAYILAN_ARALIK_DK)
        )
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._kontrol_et)
        self._zamanlayici.start(int(aralik * 60 * 1000))

    def ertele(self, dakika: float) -> None:
        self._ertelenmis_kadar = time.time() + dakika * 60

    def yuzumu_kaydet(self, ekle: bool = False) -> dict:
        kareler = kareler_yakala(adet=20)
        if not kareler:
            return {"basarili": False, "hata": "kameraya erişilemedi."}
        return self._tanima.kaydet(kareler, ekle=ekle)

    def kayitli_mi(self) -> bool:
        return self._tanima.kayitli_mi()

    # ------------------------------------------------------------------

    def _kontrol_et(self) -> None:
        if time.time() < self._ertelenmis_kadar:
            return
        if self._kilit_ekrani is not None:
            return  # zaten bir kilit ekranı açık, üst üste açma
        if not self._tanima.kayitli_mi():
            return  # henüz yüz kaydı yapılmamış, kontrol etmenin anlamı yok

        kare = kare_yakala()
        if kare is None:
            return  # kamera erişilemedi, sessizce atla (log de yazılabilir)

        sonuc = self._tanima.dogrula(kare)
        if not sonuc["yuz_bulundu"]:
            self._kilitle()
            return
        if not sonuc["eslesme"]:
            self._kilit_ekranini_ac()

    def _kilit_ekranini_ac(self) -> None:
        self._kilit_ekrani = KilitEkrani(self._tanima, on_kapandi=self._kilit_ekrani_kapandi)
        self._kilit_ekrani.goster()

    def _kilit_ekrani_kapandi(self, basarili: bool = False) -> None:
        self._kilit_ekrani = None

    def izleme_aktif_mi(self) -> bool:
        return self._zamanlayici.isActive()

    def izlemeyi_ac(self) -> None:
        if not self._zamanlayici.isActive():
            self._zamanlayici.start()

    def izlemeyi_kapat_onayla(self, basarili_cb=None, basarisiz_cb=None) -> None:
        """Yüz izlemeyi kapatmadan önce bizim protokol/kod kilit ekranını
        gösterip onay ister. Doğru kod/yüz eşleşmesi -> izleme durur ve
        basarili_cb() çağrılır. Yanlış kod MAKS_YANLIS_KOD'u aşarsa gerçek
        OS kilidine düşülür, izleme KAPATILMAZ, basarisiz_cb() çağrılır."""
        if self._kilit_ekrani is not None:
            return  # zaten bir kilit ekranı açık, üst üste açma

        def _sonuc(basarili: bool) -> None:
            self._kilit_ekrani = None
            if basarili:
                self._zamanlayici.stop()
                if basarili_cb:
                    basarili_cb()
            elif basarisiz_cb:
                basarisiz_cb()

        self._kilit_ekrani = KilitEkrani(self._tanima, on_kapandi=_sonuc)
        self._kilit_ekrani.goster()

    def _kilitle(self) -> None:
        try:
            subprocess.run("loginctl lock-session", shell=True, timeout=5)
        except Exception:
            pass

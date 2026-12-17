"""
arayuz/kisayol.py

Global kısayolları dinler - uygulama odakta olmasa bile (başka bir
pencerede/tarayıcıdayken de) çalışır. pynput, işletim sistemi
seviyesinde ayrı bir OS thread'inde dinler; Qt tarafına sinyal ile
haber verir (Qt bunu otomatik olarak ana thread'e taşır).

  Alt+Space   -> tetiklendi      (hologramı aç)
  Ctrl+Space  -> ses_tetiklendi  (eski sesli komut: ses örneği eşleştirme)
  Super+Space -> yazi_tetiklendi (YENİ: konuşmayı yazıya çevir, normal mesaj gibi işle;
                                  Super = Windows tuşu)
  Ctrl+Alt+B  -> bana_bak_tetiklendi (YENİ: "bana bak" - kamera kısa süre açılır,
                                  el sallayınca Bubble sevinir ve klonlardan el çıkar;
                                  tekrar basmak = iptal)

Kısayollar .env'de YAZI_KISAYOLU (varsayılan "<cmd>+<space>", pynput'ta
<cmd> = Linux'ta Super/Windows tuşu) ve SES_KISAYOLU ve BANA_BAK_KISAYOLU ile değiştirilebilir (pynput biçimi,
örn. "<ctrl>+<alt>+v"). Not: pynput kısayolu "yutmaz" - Ctrl+Space o
sırada odaktaki uygulamaya da gider (bazı editörlerde otomatik tamamlama
açabilir); rahatsız ederse SES_KISAYOLU ile başka bir kombinasyon seç.
"""

import os
import sys

from PyQt6.QtCore import QObject, pyqtSignal
from pynput import keyboard


class GlobalKisayolDinleyici(QObject):
    tetiklendi = pyqtSignal()
    ses_tetiklendi = pyqtSignal()
    yazi_tetiklendi = pyqtSignal()
    bana_bak_tetiklendi = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._dinleyici = None

    def baslat(self) -> None:
        ses_kisayolu = os.environ.get("SES_KISAYOLU", "<ctrl>+<space>").strip()
        yazi_kisayolu = os.environ.get("YAZI_KISAYOLU", "<cmd>+<space>").strip()
        bana_bak_kisayolu = os.environ.get("BANA_BAK_KISAYOLU", "<ctrl>+<alt>+b").strip()
        adaylar = {
            "<alt>+<space>": self._tetikle,
            ses_kisayolu: self._ses_tetikle,
            yazi_kisayolu: self._yazi_tetikle,
            bana_bak_kisayolu: self._bana_bak_tetikle,
        }
        kisayollar = {}
        for kalip, islev in adaylar.items():
            try:
                keyboard.HotKey.parse(kalip)   # geçersizse ValueError
            except ValueError as e:
                print(f"[kisayol] geçersiz kısayol {kalip!r}: {e} - atlandı.", file=sys.stderr)
                continue
            kisayollar[kalip] = islev
        self._dinleyici = keyboard.GlobalHotKeys(kisayollar)
        self._dinleyici.start()

    def durdur(self) -> None:
        if self._dinleyici is not None:
            self._dinleyici.stop()
            self._dinleyici = None

    def _tetikle(self) -> None:
        self.tetiklendi.emit()

    def _ses_tetikle(self) -> None:
        self.ses_tetiklendi.emit()

    def _yazi_tetikle(self) -> None:
        self.yazi_tetiklendi.emit()

    def _bana_bak_tetikle(self) -> None:
        self.bana_bak_tetiklendi.emit()

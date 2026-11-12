"""
arayuz/postit.py

Ekrana yapışan not (post-it) pencereleri. Taşınabilir (başlık çubuğundan sürükle),
boyutu ayarlanabilir (sağ alt köşe), uzun metinde tekerlekle kayar.
PostItYoneticisi.goster() HER thread'den çağrılabilir (sinyalle ana thread'e geçer).
"""

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizeGrip,
                             QTextBrowser, QVBoxLayout, QWidget)

_MAKS_ACIK = 8
_RENKLER = {
    "sari": ("#fff2a8", "#e0c850", "#3b3300"),
    "mavi": ("#d3eaff", "#8fbfe8", "#10304d"),
    "yesil": ("#d7f5d0", "#8fcf86", "#173d12"),
    "pembe": ("#ffdce6", "#e8a0b8", "#4d1027"),
}


class PostItPenceresi(QWidget):
    kapandi = pyqtSignal(object)

    def __init__(self, baslik: str, metin: str, renk: str = "sari", tamam_cb=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._tamam_cb = tamam_cb
        zemin, kenar, yazi = _RENKLER.get(renk, _RENKLER["sari"])
        self.resize(300, 220)
        self.setMinimumSize(170, 110)

        dis = QVBoxLayout(self)
        dis.setContentsMargins(0, 0, 0, 0)
        kart = QFrame(self)
        kart.setObjectName("kart")
        kart.setStyleSheet(
            f"#kart {{ background:{zemin}; border:1px solid {kenar}; border-radius:10px; }}"
            f"QLabel, QPushButton {{ color:{yazi}; background:transparent; border:none; }}"
            f"QPushButton {{ font-size:14px; padding:0 6px; }}"
            f"QPushButton:hover {{ background:{kenar}; border-radius:6px; }}")
        dis.addWidget(kart)

        ic = QVBoxLayout(kart)
        ic.setContentsMargins(10, 6, 8, 6)
        ust = QHBoxLayout()
        etiket = QLabel(baslik)
        etiket.setStyleSheet("font-weight:600;")
        etiket.setMinimumWidth(10)
        ust.addWidget(etiket, 1)
        if tamam_cb is not None:
            b = QPushButton("✓")
            b.setToolTip("Tamamlandı olarak işaretle ve kapat")
            b.clicked.connect(self._tamam)
            ust.addWidget(b)
        k = QPushButton("✕")
        k.setToolTip("Kapat (not Obsidian'da kalır)")
        k.clicked.connect(self.close)
        ust.addWidget(k)
        ic.addLayout(ust)

        govde = QTextBrowser()
        govde.setFrameShape(QFrame.Shape.NoFrame)
        govde.setOpenExternalLinks(True)
        govde.setStyleSheet(f"background:transparent; color:{yazi}; font-size:13px;")
        govde.setPlainText(metin)
        ic.addWidget(govde, 1)

        alt = QHBoxLayout()
        alt.addStretch(1)
        alt.addWidget(QSizeGrip(kart))
        ic.addLayout(alt)

    def _tamam(self) -> None:
        try:
            self._tamam_cb()
        except Exception as e:
            print(f"[postit] tamamlama hatası: {e}")
        self.close()

    def mousePressEvent(self, olay) -> None:
        if olay.button() == Qt.MouseButton.LeftButton and olay.position().y() < 36:
            h = self.windowHandle()
            if h is not None:
                h.startSystemMove()
                return
        super().mousePressEvent(olay)

    def closeEvent(self, olay) -> None:
        self.kapandi.emit(self)
        super().closeEvent(olay)


class PostItYoneticisi(QObject):
    _gelen = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self._acik = []
        self._gelen.connect(self._goster_ana)

    def goster(self, baslik: str, metin: str, renk: str = "sari", tamam_cb=None) -> None:
        self._gelen.emit({"baslik": baslik, "metin": metin, "renk": renk, "tamam_cb": tamam_cb})

    def _goster_ana(self, d: dict) -> None:
        while len(self._acik) >= _MAKS_ACIK:
            self._acik.pop(0).close()
        w = PostItPenceresi(d["baslik"], d["metin"], d["renk"], d["tamam_cb"])
        w.kapandi.connect(self._kapandi)
        ekran = QGuiApplication.primaryScreen()
        if ekran is not None:
            g = ekran.availableGeometry()
            n = len(self._acik)
            w.move(g.right() - w.width() - 24 - (n % 4) * 30, g.top() + 60 + (n % 4) * 40)
        self._acik.append(w)
        w.show()

    def _kapandi(self, w) -> None:
        if w in self._acik:
            self._acik.remove(w)

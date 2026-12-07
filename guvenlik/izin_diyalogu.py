"""
guvenlik/izin_diyalogu.py

Tarayıcı motoru (WebEngine) KULLANMAYAN, düz Qt'den iki hafif pencere:
  Uyari : tam ekran karartma + kocaman yazı ("<AD> KAMERAYA BAK / YOKSA KİLİTLERİM")
  Soru  : tam ekran karartma + ortada kart: soru, düğmeler, isteğe bağlı yazı alanı
          ("not defteri" sarısı), geri sayım. Süre dolarsa cevap None gelir.

Cevap her zaman YAZIYLA / düğmeyle alınır, mikrofon yok.
"""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QGuiApplication, QPainter
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

_BAYRAK = (Qt.WindowType.FramelessWindowHint
           | Qt.WindowType.WindowStaysOnTopHint
           | Qt.WindowType.Tool)
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def evet_hayir(metin: str):
    t = (metin or "").strip().translate(_TR).lower()
    if t in ("var", "evet", "e", "izni var", "iznim var", "tamam"):
        return "evet"
    if t in ("yok", "hayir", "h", "izni yok", "iznim yok"):
        return "hayir"
    return None


class _Perde(QWidget):
    def __init__(self, alfa: int):
        super().__init__()
        self._alfa = alfa
        self._bitti = False
        self.setWindowFlags(_BAYRAK)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(QGuiApplication.primaryScreen().geometry())
        self._one_zamanlayici = QTimer(self)
        self._one_zamanlayici.timeout.connect(self._one_getir)

    def paintEvent(self, _olay) -> None:
        QPainter(self).fillRect(self.rect(), QColor(8, 0, 4, self._alfa))

    def _one_getir(self) -> None:
        if not self.isActiveWindow():
            self.raise_()
            self.activateWindow()

    def goster(self) -> None:
        self.showFullScreen()
        self._one_getir()
        self._one_zamanlayici.start(1000)

    def kapat(self) -> None:
        if self._bitti:
            return
        self._bitti = True
        self._one_zamanlayici.stop()
        self.close()
        self.deleteLater()

    def closeEvent(self, olay) -> None:
        # Alt+F4 gibi kullanıcı kaynaklı kapatma reddedilir.
        if self._bitti or not olay.spontaneous():
            olay.accept()
        else:
            olay.ignore()


class Uyari(_Perde):
    def __init__(self, ust: str, alt: str = ""):
        super().__init__(alfa=215)
        duzen = QVBoxLayout(self)
        duzen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        u = QLabel(ust)
        u.setAlignment(Qt.AlignmentFlag.AlignCenter)
        u.setStyleSheet("color:#ff3b3b; background:transparent; font-size:84px; font-weight:800;")
        duzen.addWidget(u)
        if alt:
            a = QLabel(alt)
            a.setAlignment(Qt.AlignmentFlag.AlignCenter)
            a.setStyleSheet("color:white; background:transparent; font-size:38px; font-weight:600;")
            duzen.addWidget(a)


class Soru(_Perde):
    """cevap(deger: str | None, metin: str) tam bir kez çağrılır.
    metin_modu: "yok" | "isim" (yazı alanı + Tamam) | "evet_hayir" (yazı alanı, var/yok)."""

    def __init__(self, baslik, aciklama, dugmeler, zaman_asimi_sn, cevap,
                 metin_modu="yok", yer_tutucu=""):
        super().__init__(alfa=170)
        self._cevap = cevap
        self._modu = metin_modu
        self._kalan = int(zaman_asimi_sn)
        self._verildi = False

        dis = QVBoxLayout(self)
        dis.setAlignment(Qt.AlignmentFlag.AlignCenter)
        kart = QFrame()
        kart.setObjectName("kart")
        kart.setFixedWidth(560)
        kart.setStyleSheet(
            "QFrame#kart{background:#16161d; border:1px solid #3a3a48; border-radius:18px;}"
            "QLabel{color:white; background:transparent;}"
            "QLineEdit{background:#fff6b8; color:#2a2a2a; border:none; border-bottom:3px solid #d9b84a;"
            " border-radius:6px; padding:12px; font-size:20px;}"
            "QPushButton{background:#2b2b38; color:white; border:none; border-radius:12px;"
            " padding:13px 20px; font-size:16px;}"
            "QPushButton:hover{background:#3a3a4c;}"
        )
        k = QVBoxLayout(kart)
        k.setContentsMargins(30, 28, 30, 24)
        k.setSpacing(14)

        b = QLabel(baslik)
        b.setWordWrap(True)
        b.setStyleSheet("font-size:26px; font-weight:700;")
        k.addWidget(b)
        a = QLabel(aciklama)
        a.setWordWrap(True)
        a.setStyleSheet("font-size:16px; color:#c9c9d6;")
        k.addWidget(a)

        self._alan = None
        if metin_modu != "yok":
            self._alan = QLineEdit()
            self._alan.setPlaceholderText(yer_tutucu)
            self._alan.returnPressed.connect(self._enter)
            k.addWidget(self._alan)

        self._ipucu = QLabel("")
        self._ipucu.setStyleSheet("font-size:13px; color:#ff8a8a;")
        k.addWidget(self._ipucu)

        satir = QHBoxLayout()
        for metin, deger in dugmeler:
            d = QPushButton(metin)
            d.clicked.connect(lambda _=False, v=deger: self._dugme(v))
            satir.addWidget(d)
        k.addLayout(satir)

        self._sayac = QLabel("")
        self._sayac.setStyleSheet("font-size:12px; color:#8a8a99;")
        k.addWidget(self._sayac)
        dis.addWidget(kart)

        self._sn = QTimer(self)
        self._sn.timeout.connect(self._sn_tik)
        self._sayac_yaz()

    def goster(self) -> None:
        super().goster()
        self._sn.start(1000)
        if self._alan is not None:
            self._alan.setFocus()

    def _sayac_yaz(self) -> None:
        self._sayac.setText(f"Cevap süresi: {self._kalan} sn")

    def _sn_tik(self) -> None:
        self._kalan -= 1
        if self._kalan <= 0:
            self._bitir(None, "")
            return
        self._sayac_yaz()

    def _enter(self) -> None:
        if self._modu == "isim":
            self._dugme("tamam")
        elif self._modu == "evet_hayir":
            deger = evet_hayir(self._alan.text())
            if deger is None:
                self._ipucu.setText("'var' ya da 'yok' yaz.")
            else:
                self._bitir(deger, self._alan.text())

    def _dugme(self, deger) -> None:
        metin = self._alan.text().strip() if self._alan is not None else ""
        if self._modu == "isim" and deger == "tamam" and not metin:
            self._ipucu.setText("Adını yazmadan geçemezsin.")
            return
        self._bitir(deger, metin)

    def _bitir(self, deger, metin) -> None:
        if self._verildi:
            return
        self._verildi = True
        self._sn.stop()
        self.kapat()
        try:
            self._cevap(deger, metin)
        except Exception as hata:
            print(f"[izin_diyalogu] cevap hatası: {hata}")

    def kapat(self) -> None:
        # Dışarıdan kapatılırsa (örn. kilitleme başladı) cevap çağrılmaz.
        self._verildi = True
        self._sn.stop()
        super().kapat()

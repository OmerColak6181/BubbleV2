"""
guvenlik/kilit_ekrani.py

Protokol kilit ekranı - BAŞTAN YAZILDI, artık tarayıcı motoru (QtWebEngine) ve
guvenlik/arayuz/kilit_ekrani.html KULLANMIYOR (kasmanın ana sebebi buydu: büyük
PNG + CSS blur + ayrı Chromium süreci). Düz Qt: ekran görüntüsü küçültülüp
büyütülerek ucuzça bulanıklaştırılıyor, üstüne tek bir kart çiziliyor.

  * "Yüzümü tara" düğmesi GERÇEKTEN kamerayı açıp tarıyor.
  * Açılışta otomatik 5 kez yüz taraması, olmazsa kod girişi (Yüzümü tara ile tekrar denenir).
  * Kod: aşağıdaki protokol kuralı. Acil şifre: kullanıcının kurulumda belirlediği (hash'li saklanır).
  * 5 yanlış kod -> gerçek OS kilidi (loginctl), on_kapandi(False).

PROTOKOL KURALI (değişmedi):
  Protokol : [8 rakam][1 küçük harf][- veya _][uzunluk 5-12], örn. "86753827b-5"
  Kod      : 1. karakter = protokol harfinden KAYDIRMA harf sonrası (Türk alfabesi, z'den sonra a;
               kaydırma sayısı kullanıcıya özel, ayarlardan okunur, varsayılan 1);
             "-" ise BÜYÜK, "_" ise küçük harf
             2. karakter = 8 rakamlık bloğun 1. rakamı
             son karakter = bloğun 2. rakamı
             toplam uzunluk = sondaki sayı, aradaki karakterler serbest (boşluksuz)
  Örnek: "86753827b-5" -> C8xx6 (xx serbest)
"""

import os
import random
import subprocess
import tempfile
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPixmap
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QVBoxLayout, QWidget)

from cekirdek import ayarlar
from guvenlik.kamera import KameraOturumu

SCAN_ARALIK_SN = 1.2
MAKS_DENEME = 5
MAKS_YANLIS_KOD = 5

# Klavye kilidi (grabKeyboard) varsayılan KAPALI: istersen KILIT_KLAVYE_KILIDI=1
KLAVYE_KILIDI_AKTIF = os.environ.get("KILIT_KLAVYE_KILIDI", "0").strip() == "1"

TR_ALFABE = "abcçdefgğhıijklmnoöprsştuüvyz"


def _protokol_uret() -> str:
    rakamlar = "".join(random.choice("0123456789") for _ in range(8))
    return f"{rakamlar}{random.choice(TR_ALFABE)}{random.choice('-_')}{random.randint(5, 12)}"


def _protokolu_coz(protokol: str):
    rakamlar, harf, ayirici, uzunluk = protokol[:8], protokol[8], protokol[9], int(protokol[10:])
    sonraki = TR_ALFABE[(TR_ALFABE.index(harf) + ayarlar.kaydirma()) % len(TR_ALFABE)]
    beklenen = sonraki.upper() if ayirici == "-" else sonraki
    return beklenen, rakamlar[0], rakamlar[1], uzunluk


def _kod_dogru_mu(girilen: str, protokol: str) -> bool:
    if ayarlar.acil_sifre_dogru_mu(girilen):
        return True
    if not protokol:
        return False
    harf, ilk, son, uzunluk = _protokolu_coz(protokol)
    if len(girilen) != uzunluk or girilen[0] != harf or girilen[1] != ilk or girilen[-1] != son:
        return False
    return not any(c.isspace() for c in girilen[2:-1])


def _siyah_mi(pix: QPixmap) -> bool:
    if pix.isNull():
        return True
    img = pix.toImage().scaled(16, 9)
    for x in range(16):
        for y in range(9):
            c = img.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 30:
                return False
    return True


def _ekran_goruntusu() -> QPixmap:
    pix = QGuiApplication.primaryScreen().grabWindow(0)
    if not _siyah_mi(pix):
        return pix
    # Wayland'da grabWindow siyah dönebilir -> spectacle (izin penceresi açmaz).
    yol = Path(tempfile.gettempdir()) / "bubble_kilit_ss.png"
    try:
        subprocess.run(["spectacle", "-b", "-n", "-o", str(yol)], timeout=6, capture_output=True)
        p2 = QPixmap(str(yol))
        yol.unlink(missing_ok=True)
        if not _siyah_mi(p2):
            return p2
    except Exception:
        pass
    return QPixmap()


_STIL = """
QFrame#kart { background: rgba(26,26,34,205); border: 1px solid rgba(255,255,255,45); border-radius: 22px; }
QLabel { color: white; background: transparent; }
QLabel#baslik { font-size: 28px; font-weight: 600; }
QLabel#durum { font-size: 15px; color: rgba(255,255,255,175); }
QLabel#protokol { font-size: 11px; color: rgba(255,255,255,70); }
QLineEdit { background: rgba(255,255,255,28); border: 1px solid rgba(255,255,255,55); border-radius: 12px;
            padding: 12px; color: white; font-size: 19px; letter-spacing: 2px; }
QPushButton { background: rgba(255,255,255,38); color: white; border: none; border-radius: 12px;
              padding: 12px 18px; font-size: 15px; }
QPushButton:hover { background: rgba(255,255,255,62); }
QPushButton:disabled { color: rgba(255,255,255,90); }
QPushButton#ana { background: #7c5cff; }
QPushButton#ana:hover { background: #8d70ff; }
"""


class KilitEkrani(QWidget):
    """on_kapandi(basarili: bool): yüz eşleşti / doğru kod -> True,
    MAKS_YANLIS_KOD aşıldı (OS kilidine düşüldü) -> False."""

    def __init__(self, yuz_tanima, on_kapandi=None, baslik="Bubble Kilidi", onay_metni="Hoş geldin."):
        super().__init__()
        self._baslik = baslik
        self._onay_metni = onay_metni
        self._tanima = yuz_tanima
        self._on_kapandi = on_kapandi
        self._yanlis_kod = 0
        self._deneme = 0
        self._maks = MAKS_DENEME
        self._oturum = None
        self._kapandi_mi = False
        self._kapanis_izinli = False
        self._basarili_mi = False
        self._protokol = _protokol_uret()

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setGeometry(QGuiApplication.primaryScreen().geometry())
        self.setStyleSheet(_STIL)

        # Ucuz bulanıklık: 1/24 boyuta küçült, çizerken büyüt.
        pix = _ekran_goruntusu()
        self._arka = None
        if not pix.isNull():
            self._arka = pix.scaled(max(1, pix.width() // 24), max(1, pix.height() // 24),
                                    Qt.AspectRatioMode.IgnoreAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)

        self._arayuz_kur()

        self._tarama_zamanlayici = QTimer(self)
        self._tarama_zamanlayici.timeout.connect(self._tara)
        self._on_top_zamanlayici = QTimer(self)
        self._on_top_zamanlayici.timeout.connect(self._one_getir)

    # ------------------------------------------------------------------ arayüz
    def _arayuz_kur(self) -> None:
        dis = QVBoxLayout(self)
        dis.addStretch()
        orta = QHBoxLayout()
        orta.addStretch()

        self._kart = QFrame()
        self._kart.setObjectName("kart")
        self._kart.setFixedWidth(440)
        k = QVBoxLayout(self._kart)
        k.setContentsMargins(34, 32, 34, 26)
        k.setSpacing(14)

        baslik = QLabel(self._baslik)
        baslik.setObjectName("baslik")
        baslik.setAlignment(Qt.AlignmentFlag.AlignCenter)
        k.addWidget(baslik)

        self._durum = QLabel("")
        self._durum.setObjectName("durum")
        self._durum.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._durum.setWordWrap(True)
        k.addWidget(self._durum)

        self._kod = QLineEdit()
        self._kod.setEchoMode(QLineEdit.EchoMode.Password)
        self._kod.setPlaceholderText("Kod")
        self._kod.returnPressed.connect(self._gonder)
        k.addWidget(self._kod)

        satir = QHBoxLayout()
        self._tara_dugme = QPushButton("Yüzümü tara")
        self._tara_dugme.clicked.connect(lambda: self._tarama_baslat(MAKS_DENEME))
        satir.addWidget(self._tara_dugme)
        ac = QPushButton("Aç")
        ac.setObjectName("ana")
        ac.clicked.connect(self._gonder)
        satir.addWidget(ac)
        k.addLayout(satir)

        # Protokol bilerek sıradan/sıkıcı bir cümlenin içinde, silik duruyor.
        protokol = QLabel(f"Protokol sayısı aktif edildi.  {self._protokol}")
        protokol.setObjectName("protokol")
        protokol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        k.addWidget(protokol)

        orta.addWidget(self._kart)
        orta.addStretch()
        dis.addLayout(orta)
        dis.addStretch()

    def paintEvent(self, _olay) -> None:
        p = QPainter(self)
        if self._arka is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(self.rect(), self._arka)
            p.fillRect(self.rect(), QColor(0, 0, 0, 120))
        else:
            p.fillRect(self.rect(), QColor(12, 12, 18))

    def _durum_yaz(self, metin: str) -> None:
        self._durum.setText(metin)

    # ------------------------------------------------------------------ yaşam döngüsü
    def goster(self) -> None:
        self.showFullScreen()
        self._one_getir()
        self._on_top_zamanlayici.start(1000)
        if KLAVYE_KILIDI_AKTIF:
            try:
                self.grabKeyboard()
            except Exception:
                pass
        self._kod.setFocus()
        QTimer.singleShot(250, lambda: self._tarama_baslat(MAKS_DENEME))

    def _one_getir(self) -> None:
        if not self.isActiveWindow():
            self.raise_()
            self.activateWindow()

    def closeEvent(self, olay) -> None:
        # Alt+F4 (kullanıcı kaynaklı) reddedilir; app.quit() gibi uygulama geneli kapanışa izin verilir.
        if self._kapanis_izinli or not olay.spontaneous():
            olay.accept()
        else:
            olay.ignore()

    # ------------------------------------------------------------------ yüz taraması
    def _tarama_baslat(self, deneme_sayisi: int) -> None:
        if self._kapandi_mi or self._tarama_zamanlayici.isActive():
            return
        self._oturum = KameraOturumu()
        if not self._oturum.ac():
            self._durum_yaz("Kamera açılamadı. Kodu gir.")
            self._oturum = None
            return
        self._deneme = 0
        self._maks = deneme_sayisi
        self._tara_dugme.setEnabled(False)
        self._durum_yaz("Yüzün taranıyor…")
        self._tarama_zamanlayici.start(int(SCAN_ARALIK_SN * 1000))

    def _tarama_bitir(self, mesaj: str) -> None:
        self._tarama_zamanlayici.stop()
        if self._oturum is not None:
            self._oturum.kapat()
            self._oturum = None
        self._tara_dugme.setEnabled(True)
        self._durum_yaz(mesaj)
        self._kod.setFocus()

    def _tara(self) -> None:
        kare = self._oturum.kare() if self._oturum is not None else None
        if kare is not None:
            sonuc = self._tanima.dogrula(kare)
            if sonuc["yuz_bulundu"] and sonuc["eslesme"]:
                self._basarili()
                return
        self._deneme += 1
        if self._deneme >= self._maks:
            self._tarama_bitir("Yüz tanınmadı. Kodu gir ya da tekrar tara.")
        else:
            self._durum_yaz(f"Yüzün taranıyor… ({self._deneme}/{self._maks})")

    # ------------------------------------------------------------------ kod
    def _gonder(self) -> None:
        kod = self._kod.text()
        self._kod.clear()
        if _kod_dogru_mu(kod, self._protokol):
            self._basarili()
            return
        self._yanlis_kod += 1
        if self._yanlis_kod >= MAKS_YANLIS_KOD:
            self._gercek_kilide_dus()
            return
        self._durum_yaz(f"Yanlış kod ({self._yanlis_kod}/{MAKS_YANLIS_KOD})")
        self._salla()

    def _salla(self) -> None:
        taban = self._kart.pos()
        for i, dx in enumerate((-14, 14, -10, 10, -5, 5, 0)):
            QTimer.singleShot(i * 35, lambda dx=dx: self._kart.move(taban.x() + dx, taban.y()))

    def _basarili(self) -> None:
        self._basarili_mi = True
        self._tarama_bitir(self._onay_metni)
        QTimer.singleShot(700, self._kapat)

    def _gercek_kilide_dus(self) -> None:
        self._tarama_bitir("")
        try:
            subprocess.Popen(["loginctl", "lock-session"])
        except Exception:
            pass
        self._kapat()

    def _kapat(self) -> None:
        if self._kapandi_mi:
            return
        self._kapandi_mi = True
        self._kapanis_izinli = True
        self._tarama_zamanlayici.stop()
        self._on_top_zamanlayici.stop()
        if self._oturum is not None:
            self._oturum.kapat()
            self._oturum = None
        if KLAVYE_KILIDI_AKTIF:
            try:
                self.releaseKeyboard()
            except Exception:
                pass
        if self._on_kapandi:
            try:
                self._on_kapandi(self._basarili_mi)
            except Exception as hata:
                print(f"[kilit_ekrani] on_kapandi hatası: {hata}")
        self.close()
        self.deleteLater()

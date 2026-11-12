"""
arayuz/panel.py

Genişletilmiş panel - Alt+Space ya da küçük Bubble'a tıklayınca açılan
büyük, Jarvis-tarzı sohbet penceresi. Görsel katman artık QML
(gorseller/panel_arka_plan.qml) ile çiziliyor - GPU hızlandırmalı
halkalar, nabız, parçacıklar (Faz 1'deki elle-QPainter gradyanın
yerini aldı). Sohbet/giriş alanı hâlâ normal QWidget'lar (QTextEdit,
QLineEdit) - QQuickWidget'ın üstüne katman olarak bindiriliyor, metin
girişi/seçimi/kaydırma gibi işler için native widget'lar QML'den daha
güvenilir ve az efor istiyor.

Burada Bubble karakteri GÖRÜNMEZ, sadece sohbet arayüzü var (tasarım
kararı: panel ve karakter ayrı varlıklar).

OnayKoprusu burada yaşıyor (worker thread <-> ana thread köprüsü):
yurutucu.py riskli bir adımda "gui" yeteneğinin onay_sor'unu SENKRON
çağırıyor, bu çağrı CekirdekWorker (arka plan QThread'i) içinden
geliyor. OnayKoprusu.sor() o thread'i threading.Event ile bekletir;
Qt, sinyal-slot bağlantısını (worker thread -> ana thread, bound
method olduğu için) otomatik olarak queued connection ile taşıdığı
için gerçek diyalog ana thread'de (donmadan) açılır.
"""

import os
import threading
from datetime import datetime
from pathlib import Path

import psutil
from PyQt6.QtCore import Qt, QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QLinearGradient
from PyQt6.QtQuickWidgets import QQuickWidget
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTextEdit, QLineEdit,
    QPushButton, QLabel, QDialog,
)

from arayuz.worker import CekirdekWorker
from yetenekler.gui.yetenek import OnayKoprusuArayuzu

GENISLIK = 560
YUKSEKLIK = 640
QML_YOLU = str(Path(__file__).resolve().parent / "gorseller" / "panel_arka_plan.qml")


class OnayKoprusu(QObject, OnayKoprusuArayuzu):
    """yetenekler/gui/yetenek.py:GuiYetenegi.koprusu_baglan() ile
    çekirdeğe bağlanan gerçek köprü. sor(), worker thread'i
    threading.Event ile bekletir; onay_istendi sinyali Qt tarafından
    otomatik queued connection ile ana thread'e taşınır."""

    onay_istendi = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._event = threading.Event()
        self._sonuc = False

    def sor(self, mesaj: str) -> bool:
        self._event.clear()
        self._sonuc = False
        self.onay_istendi.emit(mesaj)
        self._event.wait()
        return self._sonuc

    def cevapla(self, onay: bool) -> None:
        self._sonuc = onay
        self._event.set()


class OnayDialogu(QDialog):
    def __init__(self, mesaj: str, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(420, 190)
        self._sonuc = False

        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(28, 24, 28, 20)

        baslik = QLabel("⚠ Riskli adım onayı")
        baslik.setStyleSheet("color:#e9d5ff; font-size:15px; font-weight:600;")
        duzen.addWidget(baslik)

        etiket = QLabel(mesaj)
        etiket.setWordWrap(True)
        etiket.setStyleSheet("color:#f3e8ff; font-size:13px; margin-top:8px;")
        duzen.addWidget(etiket)

        duzen.addStretch()

        buton_satiri = QHBoxLayout()
        hayir = QPushButton("Hayır")
        evet = QPushButton("Evet, çalıştır")
        for buton in (hayir, evet):
            buton.setCursor(Qt.CursorShape.PointingHandCursor)
        hayir.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.08); color:#e9d5ff;"
            "border:1px solid rgba(216,180,254,0.35); border-radius:8px; padding:8px 18px;}"
            "QPushButton:hover{background:rgba(255,255,255,0.16);}"
        )
        evet.setStyleSheet(
            "QPushButton{background:#9333ea; color:white; border:none;"
            "border-radius:8px; padding:8px 18px; font-weight:600;}"
            "QPushButton:hover{background:#a855f7;}"
        )
        hayir.clicked.connect(lambda: self._kapat(False))
        evet.clicked.connect(lambda: self._kapat(True))
        buton_satiri.addWidget(hayir)
        buton_satiri.addWidget(evet)
        duzen.addLayout(buton_satiri)

    def _kapat(self, onay: bool):
        self._sonuc = onay
        self.accept()

    def sonuc(self) -> bool:
        return self._sonuc

    def paintEvent(self, event):
        boyayici = QPainter(self)
        boyayici.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradyan = QLinearGradient(0, 0, 0, self.height())
        gradyan.setColorAt(0.0, QColor(49, 21, 82, 235))
        gradyan.setColorAt(1.0, QColor(20, 12, 38, 235))
        boyayici.setBrush(gradyan)
        boyayici.setPen(QColor(168, 85, 247, 120))
        boyayici.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)


class GenisletilmisPanel(QWidget):
    def __init__(self, niyet_analizci, yurutucu, baglam):
        super().__init__()
        self.niyet_analizci = niyet_analizci
        self.yurutucu = yurutucu
        self.baglam = baglam
        self._worker = None
        self._kucuk_bubble = None  # bkz. set_kucuk_referansi()

        self.onay_koprusu = OnayKoprusu()
        self.onay_koprusu.onay_istendi.connect(self._onay_diyalogu_goster)

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(GENISLIK, YUKSEKLIK)
        self.hide()

        self._arka_plani_kur()
        self._arayuzu_kur()
        self._konumlandir()

        # Üst şeritteki saat/CPU/RAM/disk göstergeleri - gerçek sistem
        # verisi, sahte sayı yok. psutil.cpu_percent(interval=None) bir
        # sonraki çağrıya kadar geçen süreye göre anlık ortalama döner,
        # bloklamaz - ana thread'i (Qt event loop) etkilemez.
        psutil.cpu_percent(interval=None)  # ilk çağrı referans alır, atla
        self._sistem_zamanlayici = QTimer(self)
        self._sistem_zamanlayici.timeout.connect(self._sistem_verilerini_guncelle)
        self._sistem_zamanlayici.start(2000)
        self._sistem_verilerini_guncelle()

    def _sistem_verilerini_guncelle(self) -> None:
        kok = self.arka_plan.rootObject()
        if kok is None:
            return
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            disk = psutil.disk_usage(os.path.expanduser("~")).percent
        except Exception:
            return
        kok.setProperty("cpuYuzde", cpu)
        kok.setProperty("ramYuzde", ram)
        kok.setProperty("diskYuzde", disk)
        kok.setProperty("saatMetni", datetime.now().strftime("%H:%M"))

    def set_kucuk_referansi(self, kucuk_bubble) -> None:
        """bubble_baslat.py çağırır - konuşma sırasında küçük Bubble'ın
        da panelle senkron nabız atması için (opsiyonel, None olabilir)."""
        self._kucuk_bubble = kucuk_bubble

    # ------------------------------------------------------------------

    def _arka_plani_kur(self):
        self.arka_plan = QQuickWidget(self)
        self.arka_plan.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.arka_plan.setClearColor(Qt.GlobalColor.transparent)
        self.arka_plan.setSource(QUrl.fromLocalFile(QML_YOLU))
        self.arka_plan.setGeometry(0, 0, GENISLIK, YUKSEKLIK)
        self.arka_plan.lower()

        for hata in self.arka_plan.errors():
            print(f"[panel] QML hatası: {hata}")

    def _konusuyor_ayarla(self, deger: bool) -> None:
        kok = self.arka_plan.rootObject()
        if kok is not None:
            kok.setProperty("konusuyor", deger)
        if self._kucuk_bubble is not None:
            self._kucuk_bubble.set_konusuyor(deger)

    def _konumlandir(self):
        ekran = self.screen().availableGeometry()
        self.move(ekran.width() - GENISLIK - 40, (ekran.height() - YUKSEKLIK) // 2)

    def _arayuzu_kur(self):
        self.icerik = QWidget(self)
        self.icerik.setGeometry(0, 0, GENISLIK, YUKSEKLIK)
        self.icerik.raise_()

        disis = QVBoxLayout(self.icerik)
        disis.setContentsMargins(22, 20, 22, 20)
        disis.setSpacing(14)

        baslik_satiri = QHBoxLayout()
        baslik = QLabel("bubble")
        baslik.setStyleSheet("color:#f3e8ff; font-size:17px; font-weight:700; letter-spacing:1px;")
        kapat = QPushButton("✕")
        kapat.setFixedSize(28, 28)
        kapat.setCursor(Qt.CursorShape.PointingHandCursor)
        kapat.setStyleSheet(
            "QPushButton{background:transparent; color:#c4b5fd; border:none; font-size:14px;}"
            "QPushButton:hover{color:#f3e8ff;}"
        )
        kapat.clicked.connect(self.hide)
        baslik_satiri.addWidget(baslik)
        baslik_satiri.addStretch()
        baslik_satiri.addWidget(kapat)
        disis.addLayout(baslik_satiri)

        # Üstteki QML gösterge şeridinin (saat + CPU/RAM/disk) görünmesi
        # için boş, saydam bir alan - burada hiçbir widget çizilmiyor,
        # arkadaki QML doğrudan görünüyor.
        gosterge_bosluk = QWidget()
        gosterge_bosluk.setFixedHeight(96)
        gosterge_bosluk.setStyleSheet("background: transparent;")
        disis.addWidget(gosterge_bosluk)

        self.sohbet_alani = QTextEdit()
        self.sohbet_alani.setReadOnly(True)
        self.sohbet_alani.setStyleSheet(
            "QTextEdit{background:rgba(255,255,255,0.03); border:1px solid rgba(216,180,254,0.16);"
            "border-radius:14px; padding:14px; color:#ede9fe; font-size:13px;}"
        )
        disis.addWidget(self.sohbet_alani, stretch=1)

        giris_satiri = QHBoxLayout()
        self.giris_kutusu = QLineEdit()
        self.giris_kutusu.setPlaceholderText("Bubble'a bir şey söyle...")
        self.giris_kutusu.setStyleSheet(
            "QLineEdit{background:rgba(255,255,255,0.06); border:1px solid rgba(216,180,254,0.25);"
            "border-radius:20px; padding:10px 16px; color:#f3e8ff; font-size:13px;}"
            "QLineEdit:focus{border:1px solid rgba(216,180,254,0.6);}"
        )
        self.giris_kutusu.returnPressed.connect(self._mesaj_gonder)

        self.gonder_butonu = QPushButton("Gönder")
        self.gonder_butonu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gonder_butonu.setStyleSheet(
            "QPushButton{background:#9333ea; color:white; border:none; border-radius:20px;"
            "padding:10px 20px; font-weight:600; font-size:13px;}"
            "QPushButton:hover{background:#a855f7;}"
            "QPushButton:disabled{background:rgba(147,51,234,0.35); color:rgba(255,255,255,0.5);}"
        )
        self.gonder_butonu.clicked.connect(self._mesaj_gonder)

        giris_satiri.addWidget(self.giris_kutusu, stretch=1)
        giris_satiri.addWidget(self.gonder_butonu)
        disis.addLayout(giris_satiri)

    # ------------------------------------------------------------------

    def ac_kapa(self):
        if self.isVisible():
            self.hide()
        else:
            self._konumlandir()
            self.show()
            self.raise_()
            self.activateWindow()
            self.giris_kutusu.setFocus()

    def _mesaj_ekle(self, gonderen: str, metin: str):
        renk = "#c4b5fd" if gonderen == "sen" else "#f3e8ff"
        etiket = "Sen" if gonderen == "sen" else "Bubble"
        metin_html = metin.replace("\n", "<br>")
        self.sohbet_alani.append(
            f'<div style="margin-bottom:10px;">'
            f'<span style="color:{renk}; font-weight:600;">{etiket}:</span> '
            f'<span style="color:#ede9fe;">{metin_html}</span></div>'
        )

    def _mesaj_gonder(self):
        mesaj = self.giris_kutusu.text().strip()
        if not mesaj or self._worker is not None:
            return

        self._mesaj_ekle("sen", mesaj)
        self.giris_kutusu.clear()
        self.giris_kutusu.setEnabled(False)
        self.gonder_butonu.setEnabled(False)
        self._konusuyor_ayarla(True)

        self._worker = CekirdekWorker(self.niyet_analizci, self.yurutucu, self.baglam, mesaj)
        self._worker.yanit_hazir.connect(self._yanit_alindi)
        self._worker.hata_olustu.connect(self._hata_alindi)
        self._worker.finished.connect(self._worker_bitti)
        self._worker.start()

    def _yanit_alindi(self, metin: str):
        self._mesaj_ekle("bubble", metin)

    def _hata_alindi(self, metin: str):
        self._mesaj_ekle("bubble", f"⚠ {metin}")

    def _worker_bitti(self):
        self._worker = None
        self._konusuyor_ayarla(False)
        self.giris_kutusu.setEnabled(True)
        self.gonder_butonu.setEnabled(True)
        self.giris_kutusu.setFocus()

    def _onay_diyalogu_goster(self, mesaj: str):
        diyalog = OnayDialogu(mesaj, parent=self)
        diyalog.exec()
        self.onay_koprusu.cevapla(diyalog.sonuc())

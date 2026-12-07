"""
arayuz/ilk_kurulum.py

İlk açılış sihirbazı (düz Qt, WebEngine yok). Sorar:
  1) Adın  (zorunlu)
  2) NVIDIA API anahtarı (sohbet için; boş geçilirse sohbet çalışmaz)
  3) Acil durum şifresi + kod kaydırma sayısı (kilit ekranı için, zorunlu)
  4) İsteğe bağlı: Obsidian klasörü
  5) Bilgisayar açılınca Bubble kendiliğinden başlasın mı
Sonra ana program yüzünü kaydettirir (yuz_kaydi_bekliyor).
Hiçbir şey repoya yazılmaz: ~/.config/bubble/ayarlar.json ve ~/.config/masaustu-pet.env
"""

import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QSpinBox, QVBoxLayout)

from cekirdek import ayarlar

PROJE_KOKU = Path(__file__).resolve().parent.parent
AUTOSTART = Path.home() / ".config" / "autostart"


def otomatik_baslatma_yaz(acik: bool) -> None:
    """Gerçek yolla bubble.desktop yazar (Linux/KDE-GNOME). Kapalıysa siler."""
    if sys.platform == "win32":
        from cekirdek import platform_uyum
        platform_uyum.windows_otomatik_baslatma(PROJE_KOKU, acik)
        return
    dosya = AUTOSTART / "bubble.desktop"
    if not acik:
        dosya.unlink(missing_ok=True)
        return
    AUTOSTART.mkdir(parents=True, exist_ok=True)
    ikon = PROJE_KOKU / "arayuz" / "tepsi_ikonu.png"
    dosya.write_text(
        "[Desktop Entry]\nType=Application\nName=Bubble\nComment=Bubble masaüstü asistanı\n"
        f"Exec=bash -c 'cd \"{PROJE_KOKU}\" && exec python3 bubble_baslat.py'\n"
        + (f"Icon={ikon}\n" if ikon.exists() else "")
        + "Terminal=false\nHidden=false\nX-GNOME-Autostart-enabled=true\nX-KDE-autostart-after=panel\n",
        encoding="utf-8")


_STIL = """
QDialog { background: #14141b; }
QLabel { color: #e9e9f2; font-size: 14px; }
QLabel#baslik { font-size: 26px; font-weight: 700; color: white; }
QLabel#alt { color: #9a9ab0; font-size: 13px; }
QLabel#bolum { color: #a99bff; font-size: 12px; font-weight: 700; letter-spacing: 1px; }
QLabel#ipucu { color: #ff7a7a; font-size: 13px; }
QFrame#ayrac { background: #2a2a38; max-height: 1px; min-height: 1px; }
QLineEdit, QSpinBox { background: #1f1f2b; color: white; border: 1px solid #34344a; border-radius: 10px;
                      padding: 8px 12px; font-size: 14px; min-height: 22px; }
QLineEdit:focus, QSpinBox:focus { border: 1px solid #7c5cff; }
QCheckBox { color: #e9e9f2; font-size: 14px; spacing: 8px; }
QPushButton { background: #2b2b3a; color: white; border: none; border-radius: 10px; padding: 10px 16px; font-size: 14px; }
QPushButton:hover { background: #38384c; }
QPushButton#ana { background: #7c5cff; font-size: 15px; font-weight: 600; padding: 13px; }
QPushButton#ana:hover { background: #8d70ff; }
"""


def _etiketli(metin: str, alan, ipucu: str = "") -> QVBoxLayout:
    kutu = QVBoxLayout()
    kutu.setSpacing(5)
    kutu.addWidget(QLabel(metin))
    kutu.addWidget(alan)
    if ipucu:
        a = QLabel(ipucu)
        a.setObjectName("alt")
        a.setWordWrap(True)
        kutu.addWidget(a)
    return kutu


def _bolum(metin: str) -> QLabel:
    b = QLabel(metin)
    b.setObjectName("bolum")
    return b


def _ayrac() -> QFrame:
    f = QFrame()
    f.setObjectName("ayrac")
    return f


class IlkKurulum(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bubble")
        self.setStyleSheet(_STIL)
        dis = QVBoxLayout(self)
        dis.setContentsMargins(40, 28, 40, 24)
        dis.setSpacing(10)

        baslik = QLabel("Bubble'a hoş geldin")
        baslik.setObjectName("baslik")
        baslik.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dis.addWidget(baslik)
        giris = QLabel("Başlamadan önce seni tanımam lazım. Bilgilerin sadece bu bilgisayarda kalır.")
        giris.setObjectName("alt")
        giris.setAlignment(Qt.AlignmentFlag.AlignCenter)
        giris.setWordWrap(True)
        dis.addWidget(giris)
        dis.addSpacing(6)

        # --- sen
        dis.addWidget(_bolum("SEN"))
        self.ad = QLineEdit()
        self.ad.setPlaceholderText("Sana nasıl hitap edeyim?")
        dis.addLayout(_etiketli("Adın", self.ad))
        dis.addWidget(_ayrac())

        # --- güvenlik
        dis.addWidget(_bolum("GÜVENLİK (KİLİT EKRANI)"))
        self.acil = QLineEdit()
        self.acil.setPlaceholderText("en az 8 karakter")
        self.acil.setEchoMode(QLineEdit.EchoMode.Password)
        self.kaydirma = QSpinBox()
        self.kaydirma.setRange(1, 28)
        self.kaydirma.setValue(1)
        self.kaydirma.setFixedWidth(140)
        satir = QHBoxLayout()
        satir.setSpacing(14)
        satir.addLayout(_etiketli("Acil durum şifresi", self.acil), 1)
        satir.addLayout(_etiketli("Kod kaydırma (1-28)", self.kaydirma))
        dis.addLayout(satir)
        ipucu_g = QLabel("Yüzün tanınmazsa acil şifreyle açarsın. Kilit ekranındaki 'protokol' harfinden "
                         "kaydırma sayısı kadar sonraki harf, kodun ilk harfidir. İkisini de sadece sen bil.")
        ipucu_g.setObjectName("alt")
        ipucu_g.setWordWrap(True)
        dis.addWidget(ipucu_g)
        dis.addWidget(_ayrac())

        # --- bağlantılar
        dis.addWidget(_bolum("BAĞLANTILAR"))
        self.nvidia = QLineEdit()
        self.nvidia.setPlaceholderText("nvapi-...")
        self.nvidia.setEchoMode(QLineEdit.EchoMode.Password)
        dis.addLayout(_etiketli("NVIDIA API anahtarı", self.nvidia,
                                "Sohbet için gerekli (build.nvidia.com, ücretsiz)."))
        self.vault = QLineEdit()
        self.vault.setPlaceholderText("isteğe bağlı")
        sec = QPushButton("Seç")
        sec.clicked.connect(self._klasor_sec)
        vsat = QHBoxLayout()
        vsat.addWidget(self.vault, 1)
        vsat.addWidget(sec)
        vkutu = QVBoxLayout()
        vkutu.setSpacing(5)
        vkutu.addWidget(QLabel("Obsidian klasörü"))
        vkutu.addLayout(vsat)
        dis.addLayout(vkutu)
        dis.addWidget(_ayrac())

        self.otomatik = QCheckBox("Bilgisayar açılınca Bubble kendiliğinden başlasın")
        self.otomatik.setChecked(True)
        dis.addWidget(self.otomatik)

        self.ipucu = QLabel("")
        self.ipucu.setObjectName("ipucu")
        self.ipucu.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dis.addWidget(self.ipucu)

        tamam = QPushButton("Kaydet ve başla")
        tamam.setObjectName("ana")
        tamam.setDefault(True)
        tamam.clicked.connect(self._kaydet)
        dis.addWidget(tamam)

    def showEvent(self, olay) -> None:
        super().showEvent(olay)
        self.layout().activate()
        self.setFixedSize(560, self.layout().totalHeightForWidth(560))
        ekran = QGuiApplication.primaryScreen().availableGeometry()
        cerceve = self.frameGeometry()
        cerceve.moveCenter(ekran.center())
        self.move(cerceve.topLeft())
        self.ad.setFocus()

    def _klasor_sec(self) -> None:
        yol = QFileDialog.getExistingDirectory(self, "Obsidian klasörü")
        if yol:
            self.vault.setText(yol)

    def _kaydet(self) -> None:
        ad = self.ad.text().strip()
        if not ad:
            self.ipucu.setText("Adını yazmadan devam edemezsin.")
            return
        if len(self.acil.text()) < 8:
            self.ipucu.setText("Acil durum şifresi en az 8 karakter olmalı.")
            return
        ayarlar.acil_sifre_ayarla(self.acil.text())
        ayarlar.yaz(protokol_kaydirma=self.kaydirma.value())
        if self.nvidia.text().strip():
            ayarlar.env_yaz("NVIDIA_API_KEY", self.nvidia.text().strip())
        ayarlar.yaz(sahip_adi=ad, vault=self.vault.text().strip(),
                    kurulum_tamam=True, yuz_kaydi_bekliyor=True)
        try:
            otomatik_baslatma_yaz(self.otomatik.isChecked())
        except Exception as hata:
            print(f"[ilk_kurulum] otomatik başlatma yazılamadı: {hata}", file=sys.stderr)
        self.accept()


def calistir() -> bool:
    """QApplication zaten varken çağrılır. Kullanıcı kapatırsa False döner."""
    return IlkKurulum().exec() == QDialog.DialogCode.Accepted

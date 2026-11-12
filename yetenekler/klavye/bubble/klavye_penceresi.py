"""
On Parmak Arenası'nı Bubble içinden kendi (native) penceresinde açar.
Tarayıcı sekmesi değil, ayrı bir uygulama penceresi gibi davranır.

Kullanım (Bubble'ın klavye yeteneğinden):

    from yetenekler.klavye.klavye_penceresi import klavye_penceresini_ac
    klavye_penceresini_ac()

Gereksinimler: PyQt6, PyQt6-WebEngine (Bubble'ın kilit_ekrani.py'de zaten
kullandığı QWebEngineView ile aynı yaklaşım).
"""

import os
import socket
import subprocess
import sys
import time

# NOT: Bazı sistemlerde (özellikle AMDGPU kernel sürücüsünün doğru
# tanınmadığı durumlarda, bkz. "VK_ERROR_INCOMPATIBLE_DRIVER" uyarısı)
# QtWebEngine'in Vulkan/GPU compositing denemesi pencerenin hiç
# açılmamasına ya da sessizce çökmesine sebep oluyor. Bu yüzden GPU
# hızlandırmasını PyQt6 import edilmeden ÖNCE devre dışı bırakıyoruz -
# Chromium flag'leri process başlarken okunuyor, sonradan set etmek
# işe yaramıyor. Zaten dışarıdan (ör. .bashrc, systemd servis dosyası)
# QTWEBENGINE_CHROMIUM_FLAGS set edilmişse ona dokunmuyoruz.
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--disable-gpu --disable-gpu-compositing --disable-software-rasterizer",
)

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMainWindow
from PyQt6.QtWebEngineWidgets import QWebEngineView

# Bu dosyanın bulunduğu yerin bir üstü = proje kökü (server.js, dist/, api/ burada)
UYGULAMA_KOKU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 4488
URL = f"http://127.0.0.1:{PORT}/"

_sunucu_sureci: subprocess.Popen | None = None
_pencere: "KlavyePenceresi | None" = None


def _port_acik_mi(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _sunucuyu_baslat() -> None:
    """dist/ build edilmiş mi kontrol eder, sunucu ayakta değilse başlatır."""
    global _sunucu_sureci

    if _port_acik_mi(PORT):
        return  # zaten çalışıyor

    dist_yolu = os.path.join(UYGULAMA_KOKU, "dist")
    if not os.path.isdir(dist_yolu):
        raise RuntimeError(
            f"'{dist_yolu}' bulunamadı. İlk kurulumda şu komutları bir kere "
            f"çalıştırman gerekiyor:\n  cd {UYGULAMA_KOKU} && npm install && npm run build"
        )

    _sunucu_sureci = subprocess.Popen(
        ["node", "server.js"],
        cwd=UYGULAMA_KOKU,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # sunucunun ayağa kalkmasını bekle (en fazla ~5sn)
    for _ in range(50):
        if _port_acik_mi(PORT):
            return
        time.sleep(0.1)
    raise RuntimeError("Yerel sunucu (server.js) başlatılamadı.")


class KlavyePenceresi(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("On Parmak Arenası")
        self.resize(1180, 800)
        self.setMinimumSize(760, 560)

        self.gorunum = QWebEngineView()
        self.gorunum.load(QUrl(URL))
        self.setCentralWidget(self.gorunum)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt imzası)
        global _sunucu_sureci, _pencere
        if _sunucu_sureci is not None:
            _sunucu_sureci.terminate()
            _sunucu_sureci = None
        _pencere = None
        event.accept()


def klavye_penceresini_ac() -> None:
    """Zaten açıksa öne getirir, değilse sunucuyu başlatıp yeni pencere açar."""
    global _pencere

    _sunucuyu_baslat()

    app = QApplication.instance() or QApplication(sys.argv)

    if _pencere is not None:
        _pencere.show()
        _pencere.raise_()
        _pencere.activateWindow()
        return

    _pencere = KlavyePenceresi()
    _pencere.show()

    # Eğer bu script Bubble'ın kendi QApplication event loop'u dışında,
    # tek başına çalıştırılıyorsa (test amaçlı) döngüyü burada başlat.
    if app.applicationName() != "Bubble":
        app.exec()


if __name__ == "__main__":
    klavye_penceresini_ac()

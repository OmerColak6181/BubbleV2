"""
arayuz/maskot_etkilesim.py

Küçük Bubble'ın üstündeki etkileşimler:

  Sol göze tek tık   -> mini sohbet penceresi (başka yere tıklanınca kapanır)
  Sol göze çift tık  -> büyük sohbet penceresi
  Sağ göze tık       -> kullanıcının ayarlarda tanımladığı komut (boşsa hiçbir şey olmaz)
  Üstünde tekerlek   -> ayarlardaki eylem: ses seviyesi / parlaklık / kapalı

Ayarlar cekirdek/ayarlar_deposu.py'de "maskot" anahtarı altında durur
(sohbet penceresinde Customize > Maskot sekmesinden değişir).

Ses: wpctl (PipeWire) -> pactl -> amixer sırasıyla denenir.
Parlaklık: brightnessctl -> ddcutil (harici monitör) sırasıyla denenir.
Hiçbiri yoksa ekranda kısa bir uyarı çıkar, başka bir şey olmaz.
"""

import logging
import os
import re
import shutil
import subprocess
import threading
import time

from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QLabel, QMessageBox

from cekirdek import ayarlar_deposu as depo
from cekirdek import platform_uyum as uyum

logger = logging.getLogger("maskot_etkilesim")

CIFT_TIK_SN = 0.38        # iki sol göz tıkı arası bu kadarsa çift tık
YENIDEN_ACMA_SN = 0.45    # pencere az önce kapandıysa aynı tık onu tekrar açmasın

KULAKLIKLAR = ("klasik", "kulakustu", "kedi", "kulakici", "retro", "mikrofonlu")
VARSAYILAN = {"tekerlek": "ses", "adim": 5, "sag_goz_komut": "", "sag_goz_onay": False,
              "renk": "", "saydamlik": 100, "kulaklik": "klasik",
              "kulaklik_renk": "#2b2b35", "kulaklik_vurgu": "#ff8a57"}
_dinleyiciler = []   # ayar kaydedilince çağrılır (küçük Bubble anında güncellensin)


def _hex(v, yedek: str) -> str:
    """'#abc', 'ff7a30', '#FF7A30' -> '#ff7a30'. Geçersizse yedek."""
    if not isinstance(v, str):
        return yedek
    s = v.strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", s):
        s = "".join(c * 2 for c in s)
    return "#" + s.lower() if re.fullmatch(r"[0-9a-fA-F]{6}", s) else yedek


def dinle(islev) -> None:
    _dinleyiciler.append(islev)
TEKERLEK_SECENEKLERI = ("ses", "parlaklik", "kapali")


# ----------------------------------------------------------------------
# Ayarlar

def _temizle(ham) -> dict:
    ham = ham if isinstance(ham, dict) else {}
    ayar = dict(VARSAYILAN)
    if ham.get("tekerlek") in TEKERLEK_SECENEKLERI:
        ayar["tekerlek"] = ham["tekerlek"]
    try:
        ayar["adim"] = max(1, min(25, int(ham.get("adim", VARSAYILAN["adim"]))))
    except (TypeError, ValueError):
        pass
    komut = ham.get("sag_goz_komut", "")
    ayar["sag_goz_komut"] = komut.strip()[:500] if isinstance(komut, str) else ""
    ayar["sag_goz_onay"] = bool(ham.get("sag_goz_onay", False))
    ayar["renk"] = _hex(ham.get("renk", ""), "")             # boş = varsayılan renk
    try:
        ayar["saydamlik"] = max(20, min(100, int(ham.get("saydamlik", 100))))
    except (TypeError, ValueError):
        pass
    if ham.get("kulaklik") in KULAKLIKLAR:
        ayar["kulaklik"] = ham["kulaklik"]
    ayar["kulaklik_renk"] = _hex(ham.get("kulaklik_renk"), VARSAYILAN["kulaklik_renk"])
    ayar["kulaklik_vurgu"] = _hex(ham.get("kulaklik_vurgu"), VARSAYILAN["kulaklik_vurgu"])
    return ayar


def ayarlari_oku() -> dict:
    return _temizle(depo.al("maskot", {}))


def ayarlari_yaz(ham) -> dict:
    ayar = _temizle(ham)
    depo.ayarla("maskot", ayar)
    for islev in list(_dinleyiciler):
        try:
            islev(ayar)
        except Exception as e:
            logger.warning("maskot ayar dinleyicisi: %s", e)
    return ayar


# ----------------------------------------------------------------------
# Ses ve parlaklık (arka plan thread'inde çağrılır)

def _calistir(argv, zaman_asimi: int = 4) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=zaman_asimi)


def ses_degistir(yuzde: int) -> str:
    """Sistem sesini yuzde kadar değiştirir (+/-). OSD metni döner."""
    if os.name == "nt":
        return uyum.ses_degistir(yuzde)
    if shutil.which("wpctl"):
        hedef = "@DEFAULT_AUDIO_SINK@"
        if yuzde > 0:
            _calistir(["wpctl", "set-mute", hedef, "0"])
        _calistir(["wpctl", "set-volume", "-l", "1.0", hedef,
                   f"{abs(yuzde)}%{'+' if yuzde > 0 else '-'}"])
        cikti = _calistir(["wpctl", "get-volume", hedef]).stdout
        m = re.search(r"([0-9]*\.?[0-9]+)", cikti)
        if m:
            return f"🔊 Ses {round(float(m.group(1)) * 100)}%"
        return "🔊 Ses ayarlandı"
    if shutil.which("pactl"):
        cikti = _calistir(["pactl", "get-sink-volume", "@DEFAULT_SINK@"]).stdout
        m = re.search(r"(\d+)%", cikti)
        simdi = int(m.group(1)) if m else 50
        yeni = max(0, min(100, simdi + yuzde))
        if yuzde > 0:
            _calistir(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"])
        _calistir(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{yeni}%"])
        return f"🔊 Ses {yeni}%"
    if shutil.which("amixer"):
        cikti = _calistir(["amixer", "sset", "Master",
                           f"{abs(yuzde)}%{'+' if yuzde > 0 else '-'}"]).stdout
        m = re.search(r"\[(\d+)%\]", cikti)
        return f"🔊 Ses {m.group(1)}%" if m else "🔊 Ses ayarlandı"
    return "Ses ayarı için wpctl, pactl veya amixer gerekli"


def parlaklik_degistir(yuzde: int) -> str:
    """Ekran parlaklığını yuzde kadar değiştirir (+/-). OSD metni döner."""
    if os.name == "nt":
        return uyum.parlaklik_degistir(yuzde)
    if shutil.which("brightnessctl"):
        cikti = _calistir(["brightnessctl", "-m"]).stdout.strip().split(",")
        try:
            simdi = int(cikti[3].rstrip("%"))
        except (IndexError, ValueError):
            simdi = 50
        yeni = max(1, min(100, simdi + yuzde))   # 0 = ekran kararır, o yüzden en az 1
        _calistir(["brightnessctl", "set", f"{yeni}%"])
        return f"🔆 Parlaklık {yeni}%"
    if shutil.which("ddcutil"):
        sonuc = _calistir(["ddcutil", "setvcp", "10", "+" if yuzde > 0 else "-", str(abs(yuzde))],
                          zaman_asimi=8)
        if sonuc.returncode == 0:
            return f"🔆 Parlaklık {'+' if yuzde > 0 else '-'}{abs(yuzde)}%"
        return "ddcutil monitöre erişemedi (i2c izni?)"
    return "Parlaklık için brightnessctl veya ddcutil gerekli"


# ----------------------------------------------------------------------
# Ekranda kısa bilgi etiketi

class OsdEtiketi(QLabel):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet(
            "QLabel { background: #1b1b1a; color: #e7e5df; border: 1px solid #343432;"
            " border-radius: 10px; padding: 6px 13px; font-size: 13px; }")
        self._zaman = QTimer(self)
        self._zaman.setSingleShot(True)
        self._zaman.setInterval(1000)
        self._zaman.timeout.connect(self.hide)

    def goster(self, metin: str, kucuk) -> None:
        self.setText(metin)
        self.adjustSize()
        g = kucuk.frameGeometry()
        ekran = kucuk.screen().availableGeometry()
        x = g.center().x() - self.width() // 2
        y = g.top() - self.height() - 4
        if y < ekran.top():
            y = g.bottom() + 4
        x = max(ekran.left(), min(x, ekran.right() - self.width()))
        self.move(QPoint(x, y))
        self.show()
        self._zaman.start()


# ----------------------------------------------------------------------

class MaskotEtkilesim(QObject):
    _osd_sinyal = pyqtSignal(str)

    def __init__(self, kucuk, buyuk_sohbet, mini_olustur):
        """kucuk: KucukBubble. buyuk_sohbet: SohbetPenceresi.
        mini_olustur: ilk sol göz tıkında çağrılıp MiniSohbet döndüren işlev
        (pencere ihtiyaç olana kadar hiç oluşturulmaz - RAM)."""
        super().__init__(kucuk)
        self._kucuk = kucuk
        self._buyuk = buyuk_sohbet
        self._mini_olustur = mini_olustur
        self._mini = None
        self._son_sol = 0.0
        self._osd = OsdEtiketi()
        self._osd_sinyal.connect(lambda m: self._osd.goster(m, self._kucuk))

        # tekerlek birikimi (dokunmatik yüzeyde küçük parçalar halinde gelir)
        self._birikim = 0.0
        self._kilit = threading.Lock()
        self._bekleyen = {"ses": 0, "parlaklik": 0}
        self._isci_calisiyor = False

        dinle(kucuk.gorunum_uygula)     # sohbetteki Maskot sekmesi kaydedince anında uygulanır
        kucuk.goz_tiklandi.connect(self._goz)
        kucuk.tekerlek.connect(self._tekerlek)

    # ------------------------------------------------------------------
    # Gözler

    def _mini_al(self):
        if self._mini is None:
            self._mini = self._mini_olustur()
        return self._mini

    def _goz(self, taraf: str) -> None:
        simdi = time.monotonic()
        if taraf == "sol":
            if simdi - self._son_sol < CIFT_TIK_SN:           # çift tık -> büyük sohbet
                self._son_sol = 0.0
                if self._mini is not None:
                    self._mini.mini_kapat()
                self._buyuk.goster()
                return
            self._son_sol = simdi
            mini = self._mini_al()
            if mini.isVisible():
                mini.mini_kapat()                              # tekrar tık = kapat
            elif simdi - mini.son_kapanis > YENIDEN_ACMA_SN:   # dışarı-tık kapanışıyla aynı tık değilse aç
                mini.goster_yaninda(self._kucuk)
        elif taraf == "sag":
            if self._mini is not None:
                self._mini.mini_kapat()
            self._sag_goz()
        else:                                                  # gövdeye tık: mini sohbet açıksa kapansın
            if self._mini is not None and self._mini.isVisible():
                self._mini.mini_kapat()

    def _sag_goz(self) -> None:
        ayar = ayarlari_oku()
        komut = ayar["sag_goz_komut"]
        if not komut:
            return                                             # şimdilik hiçbir şey olmasın
        if ayar["sag_goz_onay"] and not self._onay_iste(komut):
            return
        ortak = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if os.name == "nt":
                subprocess.Popen(komut, shell=True, creationflags=0x00000008 | 0x00000200, **ortak)
            else:
                subprocess.Popen(komut, shell=True, start_new_session=True, **ortak)
        except Exception as e:
            logger.warning("sağ göz komutu çalışmadı: %s", e)
            self._osd_sinyal.emit(f"Komut çalışmadı: {e}"[:80])

    def _onay_iste(self, komut: str) -> bool:
        kutu = QMessageBox()
        kutu.setWindowTitle("Bubble — onay")
        kutu.setIcon(QMessageBox.Icon.Warning)
        kutu.setText("Sağ göz komutu çalıştırılsın mı?")
        kutu.setInformativeText(komut)
        kutu.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        kutu.setDefaultButton(QMessageBox.StandardButton.No)
        kutu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        return kutu.exec() == QMessageBox.StandardButton.Yes

    # ------------------------------------------------------------------
    # Tekerlek

    def _tekerlek(self, delta: float) -> None:
        ayar = ayarlari_oku()
        mod = ayar["tekerlek"]
        if mod not in ("ses", "parlaklik"):
            return
        # tekerlek yukarı = deltaY negatif = artır; 1 çentik (100) = "adım" yüzde
        self._birikim += -delta / 100.0 * ayar["adim"]
        tam = int(self._birikim)
        if tam == 0:
            return
        self._birikim -= tam
        with self._kilit:
            self._bekleyen[mod] += tam
            if self._isci_calisiyor:
                return
            self._isci_calisiyor = True
        threading.Thread(target=self._isci, daemon=True).start()

    def _isci(self) -> None:
        """Komutlar yavaş olabilir (ddcutil ~1 sn): GUI donmasın, art arda gelen
        tekerlek hareketleri tek komutta birleşsin."""
        while True:
            with self._kilit:
                isler = {k: v for k, v in self._bekleyen.items() if v}
                self._bekleyen = {"ses": 0, "parlaklik": 0}
                if not isler:
                    self._isci_calisiyor = False
                    return
            for mod, yuzde in isler.items():
                try:
                    metin = ses_degistir(yuzde) if mod == "ses" else parlaklik_degistir(yuzde)
                except Exception as e:
                    logger.warning("%s ayarı başarısız: %s", mod, e)
                    metin = f"{'Ses' if mod == 'ses' else 'Parlaklık'} ayarlanamadı"
                self._osd_sinyal.emit(metin)

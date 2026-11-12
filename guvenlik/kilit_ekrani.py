"""
guvenlik/kilit_ekrani.py

Tam ekran, Apple tarzı bulanık kilit arayüzünü (guvenlik/arayuz/kilit_ekrani.html)
PyQt6 içine bağlayan cam. Tasarım Design Arena ile üretildi, bu dosya sadece
HTML'i besleyip ondan gelen tek olayı (kod gönderimi) dinler — tasarıma dokunmaz.

Bağımlılık: pip install PyQt6-WebEngine

ÖNEMLİ (bir kereye mahsus kurulum notu): QtWebEngine'in düzgün çalışması için
QApplication OLUŞTURULMADAN ÖNCE şu satır çalıştırılmış olmalı
(bubble_baslat.py'nin en başına, QApplication(...) satırından ÖNCE):

    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

===========================================================================
PROTOKOL TABANLI DİNAMİK KOD SİSTEMİ (sabit PIN'in yerine geçti)
===========================================================================
Artık sabit bir YUZ_KILIDI_PIN YOK. Her kilit ekranı açılışında rastgele bir
"protokol" metni üretilip ekranda gösteriliyor, örn: "86753827b-5". Doğru kod
bu metinden ZİHİNDEN hesaplanan, aşağıdaki kurala göre değişen bir dizidir:

  Protokol formatı : [8 rakam][1 küçük harf][ayırıcı: - veya _][uzunluk: 5-12]

  1) HARF: protokoldeki harften bir SONRAKİ harf (Türk alfabesine göre,
     z'den sonra a'ya döner) kodun İLK karakteridir.
       - ayırıcı "-" (normal tire) ise BÜYÜK harf
       - ayırıcı "_" (alt tire) ise küçük harf
  2) SAYI: kodun 2. karakteri, protokoldeki 8 rakamlık bloğun 1. rakamı;
     kodun SON karakteri, aynı bloğun 2. rakamıdır.
  3) UZUNLUK: protokolün sonundaki sayı (5-12), kodun TOPLAM uzunluğudur.
     Harf + ilk rakam + son rakam = 3 karakter sabit; aradaki
     (uzunluk - 3) karakter TAMAMEN SERBEST (rakam/harf, boşluk hariç,
     içeriğinin önemi yok — sadece uzunluğu tutturman yeterli).

  Örnek: "86753827b-5" -> harf b'den sonraki c, ayırıcı "-" -> büyük "C";
  8 rakamlık blok "86753827" -> ilk rakam 8, ikinci rakam 6; uzunluk 5.
  Geçerli kod: C8xx6 (xx = istediğin 2 karakter, örn. C8426, C8916 ...).

Bu şema kriptografik değil, "omuzdan bakan biri hep aynı şifreyi görmesin"
diye tasarlanmış bilinçli bir dezavantaj: algoritmayı bilen biri (bu kodu
okuyan biri) protokolü görüp kodu hesaplayabilir. Gerçek güvenlik ağı hâlâ
MAKS_YANLIS_KOD aşılınca düşülen gerçek OS kilididir (loginctl).

ACİL DURUM KODU: bu sistem çalışmazsa/unutulursa diye 39 karakter üst üste
"1" (ACIL_SIFRE) her zaman kabul edilir.
===========================================================================

Akış:
  1. Ekranın anlık görüntüsü alınır, HTML'e window.setBackgroundImage() ile
     "arka plan" olarak basılır — gerçek masaüstü bulanıklaştırılır.
  2. window.setScanning() ile tarama animasyonu başlar, periyodik olarak
     kameradan kare alınıp YuzTanima.dogrula() çağrılır.
  3. Eşleşme bulunursa pencere kapanır. MAKS_DENEME kere bulunamazsa
     window.setFailed() ile kod ekranına düşülür (protokol zaten
     window.setProtokol() ile ekranda).
  4. Kod gönderildiğinde ("bubble-auth://submit/<kod>" navigasyonuyla
     JS -> Python'a taşınır) yukarıdaki kurala göre doğrulanır.
"""

import os
import random
import subprocess
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QUrl, QByteArray, QBuffer, QIODevice
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QWidget, QVBoxLayout
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView

from guvenlik.kamera import kare_yakala

HTML_YOLU = Path(__file__).parent / "arayuz" / "kilit_ekrani.html"

SCAN_ARALIK_SN = 1.6
MAKS_DENEME = 5
MAKS_YANLIS_KOD = 5

# Klavye kilidi (grabKeyboard) Alt+Tab'ı X11'de engelleyebiliyor ama
# QWebEngineView'e yazmayı TAMAMEN KİLİTLEYEBİLİYOR (test edildi, bozdu) -
# bu yüzden VARSAYILAN OLARAK KAPALI. Kendi makinende denemek istersen
# ortam değişkeniyle aç: KILIT_KLAVYE_KILIDI=1
KLAVYE_KILIDI_AKTIF = os.environ.get("KILIT_KLAVYE_KILIDI", "0").strip() == "1"

TR_ALFABE = "abcçdefgğhıijklmnoöprsştuüvyz"
ACIL_SIFRE = "1" * 39


def _protokol_uret() -> str:
    rakamlar = "".join(random.choice("0123456789") for _ in range(8))
    harf = random.choice(TR_ALFABE)
    ayirici = random.choice("-_")
    uzunluk = random.randint(5, 12)
    return f"{rakamlar}{harf}{ayirici}{uzunluk}"


def _protokolu_coz(protokol: str):
    """('86753827b-5' gibi) -> (beklenen_ilk_harf, ilk_rakam, son_rakam, uzunluk)"""
    rakamlar = protokol[:8]
    harf = protokol[8]
    ayirici = protokol[9]
    uzunluk = int(protokol[10:])

    idx = TR_ALFABE.index(harf)
    sonraki_harf = TR_ALFABE[(idx + 1) % len(TR_ALFABE)]
    beklenen_harf = sonraki_harf.upper() if ayirici == "-" else sonraki_harf

    return beklenen_harf, rakamlar[0], rakamlar[1], uzunluk


def _kod_dogru_mu(girilen: str, protokol: str) -> bool:
    if girilen == ACIL_SIFRE:
        return True
    if not protokol:
        return False
    beklenen_harf, ilk_rakam, son_rakam, uzunluk = _protokolu_coz(protokol)
    if len(girilen) != uzunluk:
        return False
    if girilen[0] != beklenen_harf:
        return False
    if girilen[1] != ilk_rakam:
        return False
    if girilen[-1] != son_rakam:
        return False
    if any(c.isspace() for c in girilen[2:-1]):
        return False
    return True


class _KilitSayfasi(QWebEnginePage):
    """`bubble-auth://submit/<kod>` navigasyonlarını yakalayıp gerçek sayfa
    geçişini engelleyen özel sayfa. JS -> Python tek yönlü köprü budur;
    ayrı bir qwebchannel.js enjeksiyonuna gerek bırakmaz."""

    def __init__(self, kod_geldi_cb, parent=None):
        super().__init__(parent)
        self._kod_geldi_cb = kod_geldi_cb

    def acceptNavigationRequest(self, url: QUrl, tur, ana_cerceve: bool) -> bool:
        if url.scheme() == "bubble-auth" and url.host() == "submit":
            kod = QUrl.fromPercentEncoding(url.path().lstrip("/").encode())
            self._kod_geldi_cb(kod)
            return False
        return super().acceptNavigationRequest(url, tur, ana_cerceve)


class KilitEkrani(QWidget):
    """guvenlik/izleyici.py'deki eski küçük PinDialogu'nun yerine geçer.
    on_kapandi(basarili: bool) - pencere kapandığında çağrılır; basarili
    yüz eşleşmesi veya doğru kod girildiyse True, MAKS_YANLIS_KOD aşılıp
    gerçek OS kilidine düşüldüyse False olur."""

    def __init__(self, yuz_tanima, on_kapandi=None):
        super().__init__()
        self._tanima = yuz_tanima
        self._on_kapandi = on_kapandi
        self._deneme = 0
        self._yanlis_kod = 0
        self._kapandi_mi = False
        self._kapanis_izinli = False
        self._basarili_mi = False
        self._protokol = _protokol_uret()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )

        ekran = QGuiApplication.primaryScreen()
        self.setGeometry(ekran.geometry())

        self._view = QWebEngineView(self)
        self._view.setPage(_KilitSayfasi(self._kod_geldi, self._view))
        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(0, 0, 0, 0)
        duzen.addWidget(self._view)

        self._view.loadFinished.connect(self._yuklendi)
        self._view.load(QUrl.fromLocalFile(str(HTML_YOLU)))

        self._tarama_zamanlayici = QTimer(self)
        self._tarama_zamanlayici.timeout.connect(self._tara)

        # Alt+Tab ile arkaya düşürülmeye karşı: periyodik olarak kendini
        # öne getirir. Klavye kilidiyle (X11) birlikte kullanılıyor.
        self._on_top_zamanlayici = QTimer(self)
        self._on_top_zamanlayici.timeout.connect(self._one_getir)
        self._on_top_zamanlayici.start(400)

    # ------------------------------------------------------------------

    def goster(self) -> None:
        self.showFullScreen()
        self._one_getir()
        if KLAVYE_KILIDI_AKTIF:
            try:
                self.grabKeyboard()
            except Exception:
                pass

    def _one_getir(self) -> None:
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        # Alt+F4 (veya WM'in başka bir kapatma isteği) buraya "spontaneous"
        # (kullanıcı/WM kaynaklı) bir olay olarak gelir - onu reddediyoruz.
        # app.quit() gibi UYGULAMA GENELİ bir kapanış ise spontaneous=False
        # gelir - bunu reddedersek tüm Bubble uygulaması kapanamaz hale
        # gelirdi, bu yüzden onu engellemiyoruz.
        if self._kapanis_izinli or not event.spontaneous():
            event.accept()
        else:
            event.ignore()

    def _yuklendi(self, basarili: bool) -> None:
        if not basarili:
            return
        self._js(
            "window.onPasswordSubmit = function(kod){"
            "try{window.location.href="
            "'bubble-auth://submit/'+encodeURIComponent(kod);}catch(e){}"
            "};"
        )
        self._arkaplan_gonder()
        self._js(f"window.setProtokol('{self._protokol}');")
        self._js("window.setScanning();")
        self._deneme = 0
        self._tarama_zamanlayici.start(int(SCAN_ARALIK_SN * 1000))

    def _arkaplan_gonder(self) -> None:
        ekran = QGuiApplication.primaryScreen()
        pixmap = ekran.grabWindow(0)
        veri = QByteArray()
        tampon = QBuffer(veri)
        tampon.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(tampon, "PNG")
        tampon.close()
        b64 = bytes(veri.toBase64()).decode("ascii")
        self._js(f"window.setBackgroundImage('data:image/png;base64,{b64}');")

    def _js(self, kod: str) -> None:
        self._view.page().runJavaScript(kod)

    def _tara(self) -> None:
        kare = kare_yakala()
        if kare is None:
            return  # kamera erişilemedi, bir sonraki tikte tekrar dene
        sonuc = self._tanima.dogrula(kare)
        if sonuc["yuz_bulundu"] and sonuc["eslesme"]:
            self._basarili()
            return
        self._deneme += 1
        if self._deneme >= MAKS_DENEME:
            self._tarama_zamanlayici.stop()
            self._js("window.setFailed();")

    def _kod_geldi(self, kod: str) -> None:
        if _kod_dogru_mu(kod, self._protokol):
            self._basarili()
            return
        self._yanlis_kod += 1
        if self._yanlis_kod >= MAKS_YANLIS_KOD:
            self._gercek_kilide_dus()
            return
        self._js("window.shakeWrongPassword();")

    def _basarili(self) -> None:
        self._basarili_mi = True
        self._tarama_zamanlayici.stop()
        self._js("window.setRecognized('');")
        QTimer.singleShot(1300, self._kapat)

    def _gercek_kilide_dus(self) -> None:
        self._tarama_zamanlayici.stop()
        try:
            subprocess.run("loginctl lock-session", shell=True, timeout=5)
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
        if KLAVYE_KILIDI_AKTIF:
            try:
                self.releaseKeyboard()
            except Exception:
                pass
        if self._on_kapandi:
            try:
                self._on_kapandi(self._basarili_mi)
            except Exception:
                pass
        self.close()
        self.deleteLater()

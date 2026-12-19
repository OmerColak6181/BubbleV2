"""
arayuz/sohbet_penceresi.py

Bubble sohbet penceresi. Arayüz arayuz/gorseller/sohbet.html (Claude masaüstü düzeninde
tek dosyalık web arayüzü) olarak çizilir; bu dosya onu bir QWebEngineView içinde açar ve
Bubble çekirdeğine bağlar:

  - yazılan mesaj  -> PaylasimliYurutucu (hologram/WhatsApp/ses ile aynı sıra ve onay mantığı)
  - Windows+Space ile konuştukların + cevap (YaziSes) sayfada da görünür
  - sayfadaki mikrofon / "Bubble ile konuş" düğmeleri yerel Whisper'ı (YaziSes) tetikler
  - sayfadaki Görünüm > vurgu rengi seçimi tema.py'ye yazılır: hologram ve pet aynı temaya geçer
      coral -> Koyu Gri | blue -> Lacivert | sage -> Yeşil

Sohbetler/projeler/ayarlar sayfanın yerel depolamasında (~/.cache/masaustu-pet/sohbet_web/)
saklanır, buluta gitmez.

MİNİ SOHBET (MiniSohbet): küçük Bubble'ın sol gözüne tıklayınca açılan, aynı sayfanın
(sohbet.html#mini) küçük hali. Aynı profili (aynı yerel depolamayı) paylaşır, iki pencere
arasında sohbetler sayfadaki "storage" olayıyla eşitlenir. Başka yere tıklanınca kapanır.

GÜVENLİK
  - Sayfa yalnızca yerel dosyadan yüklenir; başka adrese gezinme ve açılır pencere engellenir.
  - Sayfadaki CSP ağ bağlantısını kapatır (yalnızca Google Fonts yazı tipi CSS'i hariç):
    sayfadaki "model bağlantısı" formu (harici API'ye anahtar gönderen kısım) çalışmaz,
    sohbet verisi sayfadan dışarı çıkamaz.
  - Mikrofon/kamera vb. tüm site izinleri reddedilir (ses Python tarafında yerel Whisper ile).
  - Köprüye sayfadan yalnızca şu işlevler açık: gonder, mikrofon, tema, hazir, miniKapat,
    maskotAyarGetir, maskotAyarKaydet; tüm girdiler tür/uzunluk denetiminden geçer.
"""

import base64
import json
import logging
import re
import time
from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QFileDialog, QVBoxLayout, QWidget
from PyQt6 import sip

from arayuz import maskot_etkilesim as maskot
from arayuz import tema as tm

logger = logging.getLogger("sohbet_penceresi")

SAYFA_YOLU = Path(__file__).resolve().parent / "gorseller" / "sohbet.html"
DEPO_YOLU = tm.AYAR_YOLU.parent / "sohbet_web"
VURGU_TEMA = {"coral": "gri", "blue": "lacivert", "sage": "yesil"}
_ID_DESENI = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAKS_MESAJ = 60000
EK_YOLU = tm.AYAR_YOLU.parent / "ekler"      # sohbete eklenen görsel/dosyalar buraya kaydedilir
MAKS_EK = 8
MAKS_EK_BAYT = 3 * 1024 * 1024
MINI_BOYUT = (420, 540)


class _GuvenliSayfa(QWebEnginePage):
    """Yalnızca kendi yerel sayfasına izin verir; açılır pencere ve gezinme yok."""

    def __init__(self, profil, ust, ana_url: QUrl):
        super().__init__(profil, ust)
        self._ana = ana_url.toString(QUrl.UrlFormattingOption.RemoveFragment)
        # Site izinlerini (mikrofon, kamera, konum...) tamamen reddet
        if hasattr(self, "permissionRequested"):                       # Qt 6.8+
            self.permissionRequested.connect(lambda izin: izin.deny())
        elif hasattr(self, "featurePermissionRequested"):              # eski Qt 6
            self.featurePermissionRequested.connect(
                lambda url, ozellik: self.setFeaturePermission(
                    url, ozellik, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser))

    def acceptNavigationRequest(self, url, tur, ana_cerceve):
        if not ana_cerceve:
            return True   # iframe (kod önizlemesi, kendi kum havuzunda)
        return url.toString(QUrl.UrlFormattingOption.RemoveFragment) == self._ana

    def createWindow(self, tur):
        return None       # window.open / target=_blank engelli

    def javaScriptConsoleMessage(self, seviye, mesaj, satir, kaynak):
        logger.debug("sayfa: %s (satır %s)", mesaj, satir)
        try:   # sayfa hatalarını dosyaya da yaz (Windows'ta sorun ararken lazım)
            DEPO_YOLU.mkdir(parents=True, exist_ok=True)
            with open(DEPO_YOLU.parent / "sohbet-sayfa.log", "a", encoding="utf-8") as f:
                f.write(f"[{seviye}] {mesaj} ({kaynak}:{satir})\n")
        except Exception:
            pass


class _Kopru(QObject):
    """Sayfa (JS) <-> Bubble. Sayfaya açılan tek nesne: bubbleKopru."""

    cevap = pyqtSignal(str, str, str)       # (mesaj id, metin, rol: bubble|hata)
    sesliMetin = pyqtSignal(str)            # sesle söylenen metin -> sayfada kullanıcı mesajı olur
    sesliCevap = pyqtSignal(str, str)       # (metin, rol) sesle sorulanın cevabı
    ac = pyqtSignal(str)                    # sayfaya "customize" gibi yönlendirme

    def __init__(self, pencere):
        super().__init__(pencere)
        self._pencere = pencere

    @pyqtSlot(str, str, str)
    def gonder(self, mesaj_id: str, metin: str, ekler_json: str) -> None:
        if not _ID_DESENI.match(mesaj_id or ""):
            return
        self._pencere._cekirdege_gonder(mesaj_id, (metin or "").strip()[:MAKS_MESAJ], ekler_json or "[]")

    @pyqtSlot()
    def mikrofon(self) -> None:
        self._pencere._mikrofon()

    @pyqtSlot(str, str)
    def tema(self, vurgu: str, mod: str) -> None:
        self._pencere._tema_degisti(vurgu)

    @pyqtSlot()
    def hazir(self) -> None:
        self._pencere._sayfa_hazir()

    @pyqtSlot()
    def miniKapat(self) -> None:
        kapat = getattr(self._pencere, "mini_kapat", None)
        if kapat is not None:
            kapat()

    @pyqtSlot(result=str)
    def maskotAyarGetir(self) -> str:
        return json.dumps(maskot.ayarlari_oku(), ensure_ascii=False)

    @pyqtSlot(str)
    def maskotAyarKaydet(self, ayar_json: str) -> None:
        if len(ayar_json or "") > 4000:
            return
        try:
            ham = json.loads(ayar_json)
        except ValueError:
            return
        maskot.ayarlari_yaz(ham)


class SohbetPenceresi(QWidget):
    tema_degisti = pyqtSignal()

    def __init__(self, paylasimli_yurutucu, yazi_ses=None, *, mini: bool = False, profil=None):
        super().__init__()
        self._paylasimli = paylasimli_yurutucu
        self._yazi_ses = yazi_ses
        self._hazir = False
        self._bekleyen_ac = None
        self._mini = mini

        self.setWindowTitle("Bubble")
        if mini:
            self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                                | Qt.WindowType.WindowStaysOnTopHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setFixedSize(*MINI_BOYUT)
            self.setStyleSheet("background:transparent;")
        else:
            self.resize(1100, 720)
            self.setMinimumSize(760, 480)
            self.setStyleSheet("background:#141414;")

        if not SAYFA_YOLU.exists():
            raise FileNotFoundError(f"Sohbet arayüzü bulunamadı: {SAYFA_YOLU} "
                                    "(sohbet.html'in arayuz/gorseller/ altında olduğundan emin ol)")

        if profil is not None:
            # Mini pencere: aynı yerel depolamayı görmek için ana pencerenin profilini kullanır
            # (aynı adla ikinci bir profil açılırsa depolama kilitlenir).
            self._profil = profil
        else:
            DEPO_YOLU.mkdir(parents=True, exist_ok=True)
            self._profil = QWebEngineProfile("bubble-sohbet", self)
            self._profil.setPersistentStoragePath(str(DEPO_YOLU))
            self._profil.setCachePath(str(DEPO_YOLU / "onbellek"))
            self._profil.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
            self._profil.downloadRequested.connect(self._indirme)   # profil geneli: bir kez bağlanır

        ana_url = QUrl.fromLocalFile(str(SAYFA_YOLU))
        if mini:
            ana_url.setFragment("mini")   # sayfa bunu görünce kompakt/mini düzene geçer
        self._sayfa = _GuvenliSayfa(self._profil, self, ana_url)
        ayar = self._sayfa.settings()
        ayar.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        ayar.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        # Yerel sayfa Google Fonts CSS'ini çekebilsin (CSP başka her şeyi zaten kapatıyor)
        ayar.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        ayar.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        ayar.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        self._sayfa.setBackgroundColor(QColor(0, 0, 0, 0) if mini else QColor("#141414"))

        self._kopru = _Kopru(self)
        self._kanal = QWebChannel(self._sayfa)
        self._kanal.registerObject("bubbleKopru", self._kopru)
        self._sayfa.setWebChannel(self._kanal)        # yüklemeden ÖNCE bağlanmalı

        self._gorunum = QWebEngineView(self)
        self._gorunum.setPage(self._sayfa)
        self._gorunum.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        if mini:
            self._gorunum.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self._gorunum.setStyleSheet("background: transparent;")
        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(0, 0, 0, 0)
        duzen.addWidget(self._gorunum)
        self._gorunum.load(ana_url)

        if yazi_ses is not None:
            self.ses_baglan(yazi_ses)
        QApplication.instance().aboutToQuit.connect(self._temizle)

    def _temizle(self) -> None:
        """Kapanırken sayfa profilden ÖNCE silinsin (Qt'nin 'profile still in use' uyarısı/çökmesi olmasın)."""
        try:
            sip.delete(self._gorunum)
            sip.delete(self._sayfa)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Sayfa -> Bubble

    @staticmethod
    def _ekleri_kaydet(mesaj_id: str, ekler_json: str) -> list:
        """Görsel/PDF gibi ekleri diske yazar, [(yol, tür, bayt)] döner. Sayfadan gelen
        her alan doğrulanır (ad temizlenir, boyut ve sayı sınırlıdır)."""
        sonuc = []
        if len(ekler_json) > 30 * 1024 * 1024:
            return sonuc
        try:
            liste = json.loads(ekler_json)
        except ValueError:
            return sonuc
        if not isinstance(liste, list):
            return sonuc
        EK_YOLU.mkdir(parents=True, exist_ok=True)
        for ek in liste[:MAKS_EK]:
            try:
                data = str(ek.get("data", ""))
                if not data.startswith("data:") or ";base64," not in data:
                    continue
                ham = base64.b64decode(data.split(";base64,", 1)[1], validate=False)
                if not ham or len(ham) > MAKS_EK_BAYT:
                    continue
                ad = re.sub(r"[^\w.\- ]", "_", Path(str(ek.get("ad", "dosya"))).name)[:80] or "dosya"
                yol = EK_YOLU / f"{time.strftime('%Y%m%d-%H%M%S')}_{mesaj_id[:8]}_{ad}"
                yol.write_bytes(ham)
                sonuc.append((yol, str(ek.get("tur", ""))[:60], len(ham)))
            except Exception:
                logger.warning("ek kaydedilemedi", exc_info=True)
        return sonuc

    def _cekirdege_gonder(self, mesaj_id: str, metin: str, ekler_json: str = "[]") -> None:
        kayitli = self._ekleri_kaydet(mesaj_id, ekler_json)
        if kayitli:
            satirlar = [f"- {yol} ({tur or 'dosya'}, {max(1, bayt // 1024)} KB)" for yol, tur, bayt in kayitli]
            metin = ((metin + "\n\n") if metin else "") + "Ekli dosyalar (diskte kayıtlı):\n" + "\n".join(satirlar)
        if not metin:
            self._kopru.cevap.emit(mesaj_id, "Boş mesaj aldım.", "hata")
            return

        def yanit(m):
            self._kopru.cevap.emit(mesaj_id, str(m), "bubble")

        def hata(h):
            self._kopru.cevap.emit(mesaj_id, str(h), "hata")

        kabul = self._paylasimli.mesaj_baslat(metin, yanit, hata, lambda: None)
        if not kabul:
            self._kopru.cevap.emit(mesaj_id, "Bubble çok yoğun, biraz sonra tekrar dene.", "hata")

    def _mikrofon(self) -> None:
        if self._yazi_ses is not None:
            self._yazi_ses.dinlemeyi_baslat()

    def _tema_degisti(self, vurgu: str) -> None:
        tema = VURGU_TEMA.get(vurgu)
        if tema is None:
            return
        tm.ayar_yaz(tema=tema, pet_renk=None)   # hologram dosyayı izleyip yenilenir
        self.tema_degisti.emit()                 # pet rengi bubble_baslat'tan güncellenir

    def _sayfa_hazir(self) -> None:
        self._hazir = True
        if self._bekleyen_ac:
            self._kopru.ac.emit(self._bekleyen_ac)
            self._bekleyen_ac = None

    # ------------------------------------------------------------------
    # Ses (YaziSes) -> sayfa

    def ses_baglan(self, yazi_ses) -> None:
        self._yazi_ses = yazi_ses
        yazi_ses.konusma_metni.connect(self._kopru.sesliMetin.emit)
        yazi_ses.cevap_metni.connect(lambda m: self._kopru.sesliCevap.emit(m, "bubble"))
        yazi_ses.hata_metni.connect(lambda m: self._kopru.sesliCevap.emit(m, "hata"))

    # ------------------------------------------------------------------

    def _indirme(self, indirme) -> None:
        """Sayfadaki 'yedeği indir' / 'dışa aktar' gibi işlemler için kaydetme penceresi."""
        ad = Path(indirme.downloadFileName() or "bubble-dosya").name
        yol, _ = QFileDialog.getSaveFileName(self, "Kaydet", str(Path.home() / ad))
        if not yol:
            indirme.cancel()
            return
        hedef = Path(yol)
        indirme.setDownloadDirectory(str(hedef.parent))
        indirme.setDownloadFileName(hedef.name)
        indirme.accept()

    def goster(self, ayarlar=False) -> None:
        """ayarlar: False | True (Customize > Görünüm) | "maskot" (Customize > Maskot)."""
        self.show()
        self.raise_()
        self.activateWindow()
        if ayarlar:
            hedef = "maskot" if ayarlar == "maskot" else "customize"
            if self._hazir:
                self._kopru.ac.emit(hedef)
            else:
                self._bekleyen_ac = hedef


class MiniSohbet(SohbetPenceresi):
    """Küçük Bubble'ın yanında açılan mini sohbet. Başka yere tıklanınca (pencere
    etkinliğini kaybedince) kendiliğinden kapanır. Ana pencerenin profilini paylaşır;
    sesli konuşma cevapları yalnızca ana pencerenin sayfasına yazılır, mini sayfa
    bunları storage olayıyla alır (iki sayfa aynı mesajı iki kez eklemesin)."""

    son_kapanis = 0.0   # pencere en son ne zaman kapandı (time.monotonic)

    def __init__(self, paylasimli_yurutucu, yazi_ses=None, *, ana: SohbetPenceresi):
        super().__init__(paylasimli_yurutucu, yazi_ses, mini=True, profil=ana._profil)

    def ses_baglan(self, yazi_ses) -> None:
        self._yazi_ses = yazi_ses       # mikrofon düğmesi çalışsın; sinyaller ana pencerede

    # ------------------------------------------------------------------

    def goster_yaninda(self, kucuk) -> None:
        g = kucuk.frameGeometry()
        ekran = kucuk.screen().availableGeometry()
        w, h = self.width(), self.height()
        x = g.left() + 12 - w                  # Bubble'ın sol üstünde, sağ alt köşesi Bubble'a değer
        y = g.top() + 30 - h
        if x < ekran.left():                   # soldaysa sağına aç
            x = g.right() - 12
        x = max(ekran.left(), min(x, ekran.right() - w))
        y = max(ekran.top(), min(y, ekran.bottom() - h))
        self.move(QPoint(x, y))
        self.show()
        self.raise_()
        self.activateWindow()
        self._odak_js()
        QTimer.singleShot(250, self._odak_dene)

    def mini_kapat(self) -> None:
        if self.isVisible():
            self.son_kapanis = time.monotonic()
            self.hide()

    def _odak_js(self) -> None:
        self._sayfa.runJavaScript("window.bubbleMiniGoster && window.bubbleMiniGoster();")

    def _odak_dene(self) -> None:
        if self.isVisible():
            if not self.isActiveWindow():
                self.activateWindow()
                if self.windowHandle() is not None:
                    self.windowHandle().requestActivate()
            self._odak_js()

    # Başka yere tıklandı mı? (pencere etkinliği gitti)
    def changeEvent(self, olay) -> None:
        super().changeEvent(olay)
        if olay.type() == QEvent.Type.ActivationChange and self.isVisible() and not self.isActiveWindow():
            QTimer.singleShot(160, self._odak_kontrol)

    def _odak_kontrol(self) -> None:
        if not self.isVisible() or self.isActiveWindow():
            return
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return                              # dosya seçici / açılır liste açık
        pencere = QApplication.activeWindow()
        while pencere is not None:              # kendi alt penceresi (ör. dosya seçici) etkinse kapatma
            if pencere is self:
                return
            pencere = pencere.parentWidget()
        self.mini_kapat()

    def keyPressEvent(self, olay) -> None:
        if olay.key() == Qt.Key.Key_Escape:
            self.mini_kapat()
            return
        super().keyPressEvent(olay)

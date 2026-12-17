"""
arayuz/kucuk_bubble.py

Ekranda her zaman duran küçük Bubble karakteri. Artık eski
draw_bubble_face() (QPainter, yarı saydam küre + timsah ağzı) yerine,
tamamen HTML/SVG/JS ile çizilen canlı maskotu (arayuz/gorseller/bubble_yuz.html)
bir QWebEngineView içinde gösteriyor: göz kırpan, imleci gözle takip
eden, tıklanınca pop/giggle/poke reaksiyonlarından biri oynayan,
tamamen transparan arkaplanlı bir gövde.

ÖNEMLİ DEĞİŞİKLİK (2026-09-23): Tıklama artık hologramı AÇMIYOR.
Hologram sadece Alt+Space ile açılıyor (bkz. bubble_baslat.py,
arayuz/kisayol.py - onlar değişmedi). Tıklama sadece mascotun kendi
JS reaksiyonunu tetikliyor; `tiklandi` sinyali hâlâ var (ileride
başka bir şey dinlemek isterse diye) ama bubble_baslat.py artık
onu hologram.ac'a BAĞLAMIYOR.

Sürükleme: QWebEngineView tüm pointer olaylarını kendi içinde
tükettiği için eski mousePressEvent/mouseMoveEvent tabanlı sürükleme
artık çalışmıyor. Bunun yerine bir QWebChannel köprüsü (KucukKopru)
var: JS pointerdown'da köprüye haber veriyor, köprü OS imlecinin
konumunu (QCursor.pos()) bir zamanlayıcıyla izleyip pencereyi
kendisi taşıyor - böylece web sayfası pointer olaylarını kesintisiz
almaya devam ediyor ve JS kendi tık/sürükleme eşiğine (8px) göre
karar verebiliyor (bkz. bubble_yuz.html, dragThresholdPx).

GÖZ TIKLAMA + TEKERLEK (2026-12-01): bubble_yuz.html / bubble_baloncuk.html
tıklanan gözü bulup köprüye `gozTiklandi("sol"|"sag"|"")` diyor, tekerlek
olayını da `tekerlek(delta)` ile yolluyor. Burada sadece `goz_tiklandi` ve
`tekerlek` sinyallerine çevriliyor; ne yapılacağına arayuz/maskot_etkilesim.py
karar veriyor.

konusuyor: hologram_sunucu.py / panel.py / whatsapp_koprusu.py,
çekirdek bir mesajı işlerken set_konusuyor(True/False) çağırıyor -
eskiden ağız/diş animasyonu tetiklerdi, artık mascotun nefes alma
hızını/genliğini artıran "talking" durumuna karşılık geliyor
(bkz. bubble_yuz.html: window.bubble.setTalking). Bu public metod
imzası DEĞİŞMEDİ, çağıran taraflarda hiçbir düzenleme gerekmiyor.
"""

import json
import math
import random
import time
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl, QObject, QPoint, QPointF, QRect, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QApplication, QMenu, QVBoxLayout, QWidget
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebChannel import QWebChannel

from arayuz import tema as _tema
from arayuz.ritim import RitimIzleyici

BOYUT = 100
YAKINLIK_ESIGI_PX = 130  # imleç pencere merkezine bu mesafenin içine girince mascot fark etsin;
# DAR tutulmalı - geniş tutulursa (ör. 380) imleç karakterden biraz uzaklaşınca bile
# hâlâ "yakın" sayılıp takip hiç bırakılmıyor, glance sistemi bir daha devreye giremiyordu
# (kullanıcı bunu "mouse'u çekince dik dik bakmaya devam ediyor" diye bildirdi).
# 130 ~ pencerenin kendi 100px'i + küçük bir yaklaşma payı.
GORSEL_KLASORU = Path(__file__).resolve().parent / "gorseller"
# Görünüm seçenekleri: ad -> html dosyası (ikisi de aynı davranış/API'ye sahip)
GORUNUMLER = {
    "turuncu": ("Turuncu", GORSEL_KLASORU / "bubble_yuz.html"),
    "baloncuk": ("Baloncuk (yarı saydam)", GORSEL_KLASORU / "bubble_baloncuk.html"),
}
VARSAYILAN_GORUNUM = "turuncu"
MAKS_KLON = 3
KLON_RENKLERI = ["#4fb0ff", "#6fd98f", "#c58bff"]
GORUNUM_AYAR_DOSYASI = Path.home() / ".config" / "bubble-gorunum.txt"


def gorunum_oku() -> str:
    """Kayıtlı görünümü okur; dosya/ad/html yoksa turuncuya düşer."""
    try:
        ad = GORUNUM_AYAR_DOSYASI.read_text(encoding="utf-8").strip()
    except Exception:
        ad = VARSAYILAN_GORUNUM
    if ad not in GORUNUMLER or not GORUNUMLER[ad][1].exists():
        ad = VARSAYILAN_GORUNUM
    return ad


def gorunum_yaz(ad: str) -> None:
    try:
        GORUNUM_AYAR_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
        GORUNUM_AYAR_DOSYASI.write_text(ad, encoding="utf-8")
    except Exception:
        pass


MASCOT_HTML_YOLU = GORUNUMLER[VARSAYILAN_GORUNUM][1]


class KucukKopru(QObject):
    """arayuz/gorseller/bubble_yuz.html'deki JS ile QWebChannel üzerinden
    konuşan köprü nesnesi. İki görevi var:

      1) Pencereyi sürüklenebilir yapmak (JS pointerdown -> basildi(),
         pointerup/cancel -> birakildi(); aradaki sürede OS imlecinin
         konumunu izleyip pencereyi taşıyoruz - `startSystemMove()`
         KULLANILMIYOR, çünkü o pencere yöneticisine imleci kaptırıp
         sayfadaki pointerup/pointercancel olaylarını iptal edebiliyor,
         bu da tek bir "tık"ın hiç reaksiyon vermemesine yol açar).

      2) Gerçek bir tıklamayı (sürükleme değil) Python tarafına
         iletmek: `tiklandi` sinyali, KucukBubble.tiklandi ile aynı adı
         taşıyan sinyale bağlanıp dışarı yansıtılıyor - JS zaten kendi
         reaksiyonunu (pop/giggle/poke) bağımsız oynatıyor, bu sinyal
         sadece Python tarafında dinleyen biri olursa diye.
    """

    tiklandiSinyali = pyqtSignal()
    gozSinyali = pyqtSignal(str)        # "sol" | "sag" | "" (gövde)
    tekerlekSinyali = pyqtSignal(float)  # ham kaydırma (1 çentik ~ 100, yukarı = negatif)

    def __init__(self, pencere: QWidget):
        super().__init__(pencere)
        self._pencere = pencere
        self._suruklemede = False
        self._baslangic_imlec = QPoint()
        self._baslangic_pencere = QPoint()

        self._zamanlayici = QTimer(self)
        self._zamanlayici.setInterval(16)  # ~60 fps
        self._zamanlayici.timeout.connect(self._konumu_guncelle)

    @pyqtSlot()
    def basildi(self) -> None:
        self._suruklemede = True
        self._baslangic_imlec = QCursor.pos()
        self._baslangic_pencere = self._pencere.pos()
        self._zamanlayici.start()

    @pyqtSlot()
    def birakildi(self) -> None:
        self._suruklemede = False
        self._zamanlayici.stop()

    @pyqtSlot()
    def tiklandi(self) -> None:
        self.tiklandiSinyali.emit()

    @pyqtSlot(str)
    def gozTiklandi(self, taraf: str) -> None:
        self.gozSinyali.emit(taraf if taraf in ("sol", "sag") else "")

    @pyqtSlot(float)
    def tekerlek(self, delta: float) -> None:
        self.tekerlekSinyali.emit(float(delta))

    def _konumu_guncelle(self) -> None:
        if not self._suruklemede:
            return
        fark = QCursor.pos() - self._baslangic_imlec
        self._pencere.move(self._baslangic_pencere + fark)


class KucukBubble(QWidget):
    tiklandi = pyqtSignal()
    goz_tiklandi = pyqtSignal(str)   # "sol" | "sag" | "" - bkz. arayuz/maskot_etkilesim.py
    tekerlek = pyqtSignal(float)     # imleç Bubble üstündeyken fare tekerleği
    gorunum_degisti = pyqtSignal(str)
    _menu_islevleri = {}   # menu_baglan() ile doldurulur
    _pet_renk = None

    def __init__(self):
        super().__init__()

        self.setFixedSize(BOYUT, BOYUT)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        ekran = self.screen().availableGeometry()
        self.move(ekran.width() - BOYUT - 40, ekran.height() - BOYUT - 120)

        # --- web view: mascotu yükle, arkaplanı gerçekten transparan yap ---
        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.page().setBackgroundColor(Qt.GlobalColor.transparent)
        self.view.setStyleSheet("background: transparent;")

        # Chromium'un varsayılan sağ-tık menüsünü (Geri/İleri/Yeniden Yükle...)
        # kapat, kendi "Çıkış" menümüzü göster.
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._sag_tik_menusu)

        # --- QWebChannel köprüsü (sürükleme + tıklama) ---
        self._kopru = KucukKopru(self)
        self._kopru.tiklandiSinyali.connect(self.tiklandi.emit)
        self._kopru.gozSinyali.connect(self.goz_tiklandi.emit)
        self._kopru.tekerlekSinyali.connect(self.tekerlek.emit)
        self._kanal = QWebChannel(self.view.page())
        self._kanal.registerObject("kucukKopru", self._kopru)
        self.view.page().setWebChannel(self._kanal)

        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(0, 0, 0, 0)
        duzen.addWidget(self.view)

        if not MASCOT_HTML_YOLU.exists():
            raise FileNotFoundError(
                f"Mascot HTML bulunamadı: {MASCOT_HTML_YOLU} "
                "(bubble_yuz.html'in arayuz/gorseller/ altında olduğundan emin ol)"
            )
        self._gorunum = gorunum_oku()
        self.view.loadFinished.connect(self._yuklendi)
        self.view.load(QUrl.fromLocalFile(str(GORUNUMLER[self._gorunum][1])))

        # --- masaüstündeyken imleç her zaman takip edilsin (mesafe farketmeden) ---
        # Pencerenin kendi pointermove'u sadece imleç doğrudan pencerenin
        # üzerindeyken çalışır (100x100 küçük bir alan); imleç yakına
        # gelince de fark etmesi için OS imlecinin global konumunu
        # periyodik izleyip window.bubble.lookAtPoint() ile besliyoruz
        # (bkz. bubble_yuz.html section 8, PUBLIC API).
        #
        # ÖNEMLİ: bubble_yuz.html'in kendi "manualMode" mantığı, Python
        # lookAtPoint gönderdiği SÜRECE kendi güzel rastgele-bakış
        # (glance) sistemini TAMAMEN kapatıyor (tickGlance: "if
        # (manualMode) return"). Sürekli/her zaman göndermek hem o canlı
        # rastgele bakışı öldürüyor hem de sürekli runJavaScript IPC
        # çağrısı gereksiz CPU/RAM yüküne yol açıyor - önceki sürümde
        # ikisi de oldu. Bu yüzden: (1) düşük frekans (12 Hz), (2) SADECE
        # imleç gerçekten yakınken gönder, uzaktayken hiç göndermeyip
        # releaseLook() ile bırak - o zaman glance sistemi kendi başına
        # çalışmaya devam ediyor, karakter çoğu zaman "canlı".
        self._imlec_yakinda = False
        self._yakinlik_zamanlayici = QTimer(self)
        self._yakinlik_zamanlayici.setInterval(80)  # ~12 Hz - göz atış için yeterli, ucuz
        self._yakinlik_zamanlayici.timeout.connect(self._imleci_takip_et)
        self._yakinlik_zamanlayici.start()

        # --- ritim modu: müzik çalarken kulaklık + vuruşa tepki (klonlarda yok) ---
        self._ritim = None
        if type(self) is KucukBubble:
            self._ritim = RitimIzleyici(self.view)
            self._ritim.baslat()

    def _imleci_takip_et(self) -> None:
        # NOT: burada bilerek self.isVisible() kontrolü YOK - frameless +
        # her zaman üstte + Tool tipi pencerelerde (özellikle Wayland/KDE'de)
        # bu bayrak bir süre sonra pencere hâlâ ekranda dururken bile
        # yanlışlıkla False dönebiliyor; öyle olunca zamanlayıcı sessizce
        # hiçbir şey yapmaz hale gelip mascot idle-wander'ın küçük merkezi
        # hareketine düşüyordu. runJavaScript zaten gizliyken de zararsız.
        try:
            imlec = QCursor.pos()
            merkez = self.pos() + QPoint(self.width() // 2, self.height() // 2)
            mesafe = (imlec - merkez)
            mesafe_px = (mesafe.x() ** 2 + mesafe.y() ** 2) ** 0.5

            if mesafe_px <= YAKINLIK_ESIGI_PX:
                self._imlec_yakinda = True
                goreli_x = imlec.x() - self.pos().x()
                goreli_y = imlec.y() - self.pos().y()
                self.view.page().runJavaScript(
                    f"window.bubble && window.bubble.lookAtPoint({goreli_x}, {goreli_y});"
                )
            elif self._imlec_yakinda:
                self._imlec_yakinda = False
                self.view.page().runJavaScript(
                    "window.bubble && window.bubble.releaseLook && window.bubble.releaseLook();"
                )
        except Exception:
            pass  # tek bir tık kaçırılsa bile zamanlayıcı asla durmamalı

    # ------------------------------------------------------------------
    # Eski API ile birebir aynı imza - hologram_sunucu.py / panel.py /
    # whatsapp_koprusu.py'de hiçbir değişiklik gerekmiyor.
    def set_konusuyor(self, deger: bool) -> None:
        durum = "true" if deger else "false"
        self.view.page().runJavaScript(
            f"window.bubble && window.bubble.setTalking({durum});"
        )

    # ------------------------------------------------------------------
    # Menü ve renk (maskotun görünümü/animasyonu değişmedi)

    def menu_baglan(self, **islevler) -> None:
        """sohbet_ac, hologram_ac, mikrofon, gorevler, ayarlar_ac işlevlerini bağlar."""
        self._menu_islevleri = islevler

    def renk_uygula(self, hex_renk: str) -> None:
        """Pet rengini değiştirir. Maskot sayfası window.bubble.setAccent(hex)
        sunuyorsa uygulanır; sunmuyorsa hiçbir şey olmaz (zararsız)."""
        self._pet_renk = hex_renk
        self.view.page().runJavaScript(
            "window.bubble && window.bubble.setAccent && "
            f"window.bubble.setAccent({json.dumps(hex_renk)});")

    def gorunum_degistir(self, ad: str) -> None:
        """Maskotun görünümünü değiştirir ve seçimi kaydeder (davranış aynı)."""
        if ad not in GORUNUMLER or ad == self._gorunum:
            return
        if not GORUNUMLER[ad][1].exists():
            return
        self._gorunum = ad
        gorunum_yaz(ad)
        self._imlec_yakinda = False
        self.view.load(QUrl.fromLocalFile(str(GORUNUMLER[ad][1])))
        self.gorunum_degisti.emit(ad)

    def _klon_yoneticisi(self) -> "KlonYoneticisi":
        if not hasattr(self, "_klonlar_y"):
            self._klonlar_y = KlonYoneticisi(self)
        return self._klonlar_y

    def gorunum_uygula(self, ayar=None) -> None:
        """Renk / saydamlık / kulaklık stili (sohbet > Customize > Maskot)."""
        try:
            if ayar is None:
                from arayuz import maskot_etkilesim
                ayar = maskot_etkilesim.ayarlari_oku()
            self.view.page().runJavaScript(
                "window.bubble && window.bubble.setAppearance && "
                f"window.bubble.setAppearance({json.dumps(ayar)});")
        except Exception:
            pass

    def _yuklendi(self, basarili: bool) -> None:
        if basarili:
            self.gorunum_uygula()
        if basarili and self._pet_renk:
            self.renk_uygula(self._pet_renk)
        # görünüm değişip sayfa yenilenirse kulaklık durumu kaybolmasın
        if basarili and getattr(self, "_ritim", None) and self._ritim._muzik:
            self._ritim._js_muzik(True)

    def _sag_tik_menusu(self, konum) -> None:
        f = self._menu_islevleri
        menu = QMenu(self)
        menu.setStyleSheet(_tema.qss_menu())

        def ekle(etiket, anahtar):
            eylem = menu.addAction(etiket)
            eylem.setEnabled(anahtar is None or anahtar in f)
            return eylem

        sohbet = ekle("Sohbeti aç", "sohbet_ac")
        holo = ekle("Derin çalışma (hologram)", "hologram_ac")
        mik = ekle("Mikrofonla konuş", "mikrofon")
        gorev = ekle("Çalışan görevler", "gorevler")
        menu.addSeparator()
        sessiz = menu.addAction("Sessize al")
        sessiz.setCheckable(True)
        sessiz.setChecked(bool(_tema.ayar_oku().get("sessiz")))
        gorunum_menusu = menu.addMenu("Görünüm")
        gorunum_eylemleri = {}
        for ad, (etiket, yol) in GORUNUMLER.items():
            e = gorunum_menusu.addAction(etiket)
            e.setCheckable(True)
            e.setChecked(ad == self._gorunum)
            e.setEnabled(yol.exists())
            gorunum_eylemleri[e] = ad
        ky = self._klon_yoneticisi()
        klon_ekle = menu.addAction(f"Klon ekle ({ky.sayi()}/{MAKS_KLON})")
        klon_ekle.setEnabled(ky.sayi() < MAKS_KLON)
        klon_kaldir = menu.addAction("Son klonu kaldır")
        klon_kaldir.setEnabled(ky.sayi() > 0)
        kovala = menu.addAction("Kovalamaca oyna")
        kovala.setCheckable(True)
        kovala.setChecked(ky.kovalamaca_acik)
        fare_oyun = menu.addAction("Fare kovalamacayı durdur" if ky.fare_oyunu.calisiyor()
                                   else "Fare kovalamaca oyununu başlat")
        ayar = ekle("Ayarlar / Tema…", "ayarlar_ac")
        maskot_ayar = ekle("Maskot ayarları (tekerlek, sağ göz)…", "maskot_ayarlari")
        menu.addSeparator()
        cikis = menu.addAction("Çıkış")

        secilen = menu.exec(self.view.mapToGlobal(konum))
        if secilen is None:
            return
        if secilen == cikis:
            QApplication.quit()
        elif secilen == klon_ekle:
            ky.ekle()
        elif secilen == klon_kaldir:
            ky.sonuncuyu_kaldir()
        elif secilen == fare_oyun:
            if ky.fare_oyunu.calisiyor():
                ky.fare_oyunu.durdur()
            else:
                ky.fare_oyunu.baslat()
        elif secilen == kovala:
            ky.kovalamaca_acik = kovala.isChecked()
        elif secilen in gorunum_eylemleri:
            self.gorunum_degistir(gorunum_eylemleri[secilen])
        elif secilen == sessiz:
            _tema.ayar_yaz(sessiz=sessiz.isChecked())
        else:
            anahtar = {sohbet: "sohbet_ac", holo: "hologram_ac", mik: "mikrofon",
                       gorev: "gorevler", ayar: "ayarlar_ac",
                       maskot_ayar: "maskot_ayarlari"}.get(secilen)
            islev = f.get(anahtar)
            if islev is not None:
                try:
                    islev()
                except Exception:
                    pass


# ----------------------------------------------------------------------
# KLONLAR: ekranda ek Bubble'lar. Birbirlerine bakarlar, masaüstünde
# gezinirler ve ara sıra kovalamaca (ele) oynarlar.
#
# ÖNEMLİ: pencereyi koddan taşımak (move) için Qt'nin xcb (XWayland)
# platformunda çalışması gerekir; native Wayland'da move() yok sayılır
# (bkz. bubble_baslat.py: QT_QPA_PLATFORM=xcb).

class KlonBubble(KucukBubble):
    """Ana Bubble ile aynı görünüm/davranış; sadece menüsü sade ve rengi farklı."""
    _klon_renk = None

    def __init__(self, yonetici, ana: "KucukBubble", renk: str):
        super().__init__()
        self._yonetici = yonetici
        self._klon_renk = renk
        self._gorunum = ana._gorunum
        ana.gorunum_degisti.connect(self._gorunumu_yukle)
        self._gorunumu_yukle(ana._gorunum)

    def _gorunumu_yukle(self, ad: str) -> None:
        if ad in GORUNUMLER and GORUNUMLER[ad][1].exists():
            self._gorunum = ad
            self.view.load(QUrl.fromLocalFile(str(GORUNUMLER[ad][1])))

    def _yuklendi(self, basarili: bool) -> None:
        if basarili and self._klon_renk:
            self.view.page().runJavaScript(
                f"window.bubble && window.bubble.setColor({json.dumps(self._klon_renk)});")

    def _sag_tik_menusu(self, konum) -> None:
        if self._yonetici.fare_oyunu.calisiyor():
            self._yonetici.fare_oyunu.durdur()
            return
        menu = QMenu(self)
        menu.setStyleSheet(_tema.qss_menu())
        bu = menu.addAction("Bu klonu kaldır")
        hepsi = menu.addAction("Tüm klonları kaldır")
        secilen = menu.exec(self.view.mapToGlobal(konum))
        if secilen == bu:
            self._yonetici.kaldir(self)
        elif secilen == hepsi:
            self._yonetici.hepsini_kaldir()


class KlonYoneticisi(QObject):
    def __init__(self, ana: KucukBubble):
        super().__init__(ana)
        self.ana = ana
        self.klonlar = []
        self.kovalamaca_acik = True
        self._d = {}          # bubble -> hareket durumu
        self._oyun = None
        self._ev = None       # ana Bubble oyuna katılırsa dönüş noktası
        self._sonraki_oyun = time.monotonic() + random.uniform(15, 30)
        self._son_t = time.monotonic()
        self._tik = 0
        self.fare_oyunu = FareOyunu(self)
        self._zaman = QTimer(self)
        self._zaman.setInterval(33)  # ~30 fps
        self._zaman.timeout.connect(self._adim)

    def sayi(self) -> int:
        return len(self.klonlar)

    def _hepsi(self):
        return [self.ana] + self.klonlar

    def _alan(self):
        g = self.ana.screen().availableGeometry()
        return g.x(), g.y(), g.x() + g.width() - BOYUT, g.y() + g.height() - BOYUT

    def ekle(self) -> None:
        if len(self.klonlar) >= MAKS_KLON:
            return
        k = KlonBubble(self, self.ana, KLON_RENKLERI[len(self.klonlar) % len(KLON_RENKLERI)])
        x0, y0, x1, y1 = self._alan()
        p = self.ana.pos() + QPoint(BOYUT + 10, 0)
        k.move(min(max(p.x(), x0), x1), min(max(p.y(), y0), y1))
        k.show()
        self.klonlar.append(k)
        self._d[k] = {"pos": QPointF(k.pos()), "son": k.pos(), "hedef": None,
                      "hiz": 0.0, "bekle": time.monotonic() + 1.0}
        if self.ana not in self._d:
            self._d[self.ana] = {"pos": QPointF(self.ana.pos()), "son": self.ana.pos(),
                                 "hedef": None, "hiz": 0.0, "bekle": 0.0}
        if not self._zaman.isActive():
            self._son_t = time.monotonic()
            self._zaman.start()

    def kaldir(self, k) -> None:
        if k not in self.klonlar:
            return
        self.klonlar.remove(k)
        self._d.pop(k, None)
        self._oyun = None
        try:
            k._yakinlik_zamanlayici.stop()
        except Exception:
            pass
        k.close()
        k.deleteLater()
        if not self.klonlar:
            self._zaman.stop()
            self._bakisi_birak(self.ana)

    def sonuncuyu_kaldir(self) -> None:
        if self.klonlar:
            self.kaldir(self.klonlar[-1])

    def hepsini_kaldir(self) -> None:
        for k in list(self.klonlar):
            self.kaldir(k)

    # --- yardımcılar --------------------------------------------------
    @staticmethod
    def _merkez(b) -> QPointF:
        p = b.pos()
        return QPointF(p.x() + BOYUT / 2, p.y() + BOYUT / 2)

    @staticmethod
    def _js(b, kod: str) -> None:
        try:
            b.view.page().runJavaScript(kod)
        except Exception:
            pass

    def _bakisi_birak(self, b) -> None:
        if getattr(b, "_baska_bakiyor", False):
            b._baska_bakiyor = False
            self._js(b, "window.bubble && window.bubble.releaseLook && window.bubble.releaseLook();")

    def _rastgele_nokta(self) -> QPointF:
        x0, y0, x1, y1 = self._alan()
        return QPointF(random.uniform(x0, x1), random.uniform(y0, y1))

    def _suruklemede(self, b) -> bool:
        return bool(getattr(getattr(b, "_kopru", None), "_suruklemede", False))

    # --- ana döngü ----------------------------------------------------
    def _adim(self) -> None:
        now = time.monotonic()
        dt = min(now - self._son_t, 0.1)
        self._son_t = now
        self._tik += 1
        if self.fare_oyunu.calisiyor():
            return  # fare oyunu klonları kendisi yönetiyor
        bs = self._hepsi()

        # kullanıcı sürüklediyse ya da pencere başka yoldan taşındıysa senkronla
        for b in bs:
            d = self._d.get(b)
            if d is None:
                continue
            g = b.pos()
            if self._suruklemede(b) or abs(g.x() - d["son"].x()) > 3 or abs(g.y() - d["son"].y()) > 3:
                d["pos"] = QPointF(g)
                d["son"] = g
                d["hedef"] = None
                d["bekle"] = now + 1.5

        # kovalamaca zamanlaması
        if self._oyun is None:
            if (self.kovalamaca_acik and len(bs) >= 2 and now >= self._sonraki_oyun
                    and not any(self._suruklemede(b) for b in bs)):
                self._oyun_baslat(now)
        else:
            self._oyun_adim(now)

        # gezinme (oyun dışında): sadece klonlar
        if self._oyun is None:
            for k in self.klonlar:
                d = self._d[k]
                if self._suruklemede(k) or now < d["bekle"]:
                    continue
                if d["hedef"] is None:
                    d["hedef"] = self._rastgele_nokta()
                    d["hiz"] = random.uniform(55, 95)

        # hareketi uygula
        x0, y0, x1, y1 = self._alan()
        for b in bs:
            d = self._d.get(b)
            if d is None or d["hedef"] is None or d["hiz"] <= 0 or self._suruklemede(b):
                continue
            vx = d["hedef"].x() - d["pos"].x()
            vy = d["hedef"].y() - d["pos"].y()
            mesafe = math.hypot(vx, vy)
            adim = d["hiz"] * dt
            if mesafe <= adim:
                d["pos"] = QPointF(d["hedef"])
                if self._oyun is None:
                    d["hedef"] = None
                    d["bekle"] = now + random.uniform(2, 6)
            else:
                d["pos"] = QPointF(d["pos"].x() + vx / mesafe * adim, d["pos"].y() + vy / mesafe * adim)
            d["pos"].setX(min(max(d["pos"].x(), x0), x1))
            d["pos"].setY(min(max(d["pos"].y(), y0), y1))
            ip = QPoint(round(d["pos"].x()), round(d["pos"].y()))
            if ip != b.pos():
                b.move(ip)
                d["son"] = ip

        # birbirlerine bakma (~10 Hz)
        if self._tik % 3 == 0:
            self._birbirine_bak(bs)

    def _birbirine_bak(self, bs) -> None:
        for b in bs:
            if getattr(b, "_imlec_yakinda", False):
                continue  # imleç yakındaysa imlece baksın
            mb = self._merkez(b)
            en_yakin, en_mesafe = None, 1e9
            for o in bs:
                if o is b:
                    continue
                mo = self._merkez(o)
                m = math.hypot(mo.x() - mb.x(), mo.y() - mb.y())
                if m < en_mesafe:
                    en_yakin, en_mesafe = mo, m
            if en_yakin is not None and en_mesafe < 450:
                gx = en_yakin.x() - b.pos().x()
                gy = en_yakin.y() - b.pos().y()
                b._baska_bakiyor = True
                self._js(b, f"window.bubble && window.bubble.lookAtPoint({gx:.0f}, {gy:.0f});")
            else:
                self._bakisi_birak(b)

    # --- kovalamaca ---------------------------------------------------
    def _oyun_baslat(self, now: float) -> None:
        bs = self._hepsi()
        kovalayan, kacan = random.sample(bs, 2)
        self._ev = QPointF(self.ana.pos()) if self.ana in (kovalayan, kacan) else None
        self._oyun = {"kovalayan": kovalayan, "kacan": kacan,
                      "bitis": now + random.uniform(9, 14), "bekle": now + 0.6}

    def _oyun_bitir(self, now: float) -> None:
        self._oyun = None
        self._sonraki_oyun = now + random.uniform(30, 70)
        for b in self._hepsi():
            d = self._d.get(b)
            if d:
                d["hedef"] = None
                d["bekle"] = now + random.uniform(1, 3)
        if self._ev is not None:  # ana Bubble eski yerine yürüsün
            d = self._d[self.ana]
            d["hedef"] = QPointF(self._ev)
            d["hiz"] = 140.0
            d["bekle"] = 0.0
            self._ev = None

    def _oyun_adim(self, now: float) -> None:
        o = self._oyun
        ch, kc = o["kovalayan"], o["kacan"]
        if (now >= o["bitis"] or self._suruklemede(ch) or self._suruklemede(kc)
                or ch not in self._d or kc not in self._d):
            self._oyun_bitir(now)
            return
        dc, dk = self._d[ch], self._d[kc]
        mc, mk = self._merkez(ch), self._merkez(kc)
        mesafe = math.hypot(mk.x() - mc.x(), mk.y() - mc.y())

        if now >= o["bekle"] and mesafe < BOYUT * 0.75:  # yakaladı -> roller değişir
            o["kovalayan"], o["kacan"] = kc, ch
            o["bekle"] = now + 0.8
            self._js(kc, "window.bubble && window.bubble.react && window.bubble.react('pop');")
            self._js(ch, "window.bubble && window.bubble.react && window.bubble.react('giggle');")
            return

        x0, y0, x1, y1 = self._alan()
        # kovalayan: kaçanın olduğu yere
        dc["hedef"] = QPointF(mk.x() - BOYUT / 2, mk.y() - BOYUT / 2)
        dc["hiz"] = 230.0 if now >= o["bekle"] else 0.0
        # kaçan: kovalayandan uzağa; köşeye sıkışırsa en uzak rastgele noktaya
        vx, vy = mk.x() - mc.x(), mk.y() - mc.y()
        n = math.hypot(vx, vy) or 1.0
        hx = min(max(mk.x() + vx / n * 220 - BOYUT / 2, x0), x1)
        hy = min(max(mk.y() + vy / n * 220 - BOYUT / 2, y0), y1)
        if math.hypot(hx + BOYUT / 2 - mk.x(), hy + BOYUT / 2 - mk.y()) < 90:
            adaylar = [self._rastgele_nokta() for _ in range(6)]
            en = max(adaylar, key=lambda p: math.hypot(p.x() - mc.x(), p.y() - mc.y()))
            hx, hy = en.x(), en.y()
        dk["hedef"] = QPointF(hx, hy)
        dk["hiz"] = 250.0


# ----------------------------------------------------------------------
# FARE KOVALAMACA OYUNU (Pac-Man / hayalet tarzı)
#
# Klonlar ekrana (neredeyse görünmez, tamamen saydam bir katman üzerine)
# basit bir labirent çizer, geri sayım olur, sonra klonlar farklı
# noktalardan çıkıp FARE'yi kovalar. Fare labirent çizgisine değerse
# "yanar", bir klona yakalanırsa kaybedersin; süreyi doldurursan kazanırsın.
# Başlatmak/durdurmak: Bubble'a sağ tık menüsü (oyun sırasında herhangi
# bir Bubble'a ya da ekrana sağ tık da oyunu bitirir).

HUCRE = 104          # labirent hücre boyu (px)
HAYALET_BOYUT = 64   # oyun sırasında klon pencere boyu
DUVAR_PX = 5         # çizilen çizgi kalınlığı
DUVAR_TEMAS = 5.0    # fare bu kadar yaklaşırsa "değdi" sayılır
OYUN_SURESI = 45.0   # hayatta kalma süresi (sn)
HAZIRLIK_SN = 1.5    # klonların yüklenmesini bekle
GERI_SAYIM_SN = 3.0
BASLANGIC_BEKLEME = 1.5  # "BAŞLA" sonrası hayaletler kıpırdamaz


class FareOyunuOverlay(QWidget):
    """Tüm ekranı kaplayan, görünmez (şeffaf) çizim katmanı. Sadece labirent
    çizgilerini ve yazıları çizer; fare konumunu güvenilir alabilmek için
    girdiyi yakalar (oyun bitince kapanır). Sağ tık = oyunu bitir."""

    def __init__(self, oyun, geom: QRect):
        super().__init__()
        self._oyun = oyun
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setGeometry(geom)

    def paintEvent(self, olay) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(olay.rect(), QColor(0, 0, 0, 2))  # ~görünmez ama girdiyi yakalar
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        try:
            self._oyun.ciz(p)
        except Exception:
            pass
        p.end()

    def mousePressEvent(self, olay) -> None:
        if olay.button() == Qt.MouseButton.RightButton:
            self._oyun.durdur()


class FareOyunu(QObject):
    def __init__(self, yonetici: "KlonYoneticisi"):
        super().__init__(yonetici)
        self.y = yonetici
        self.faz = None
        self.ov = None
        self._zaman = QTimer(self)
        self._zaman.setInterval(16)
        self._zaman.timeout.connect(self._adim)

    def calisiyor(self) -> bool:
        return self.faz is not None

    # --- başlat / durdur ----------------------------------------------
    def baslat(self) -> None:
        if self.faz is not None:
            return
        y = self.y
        y._oyun = None
        y._ev = None
        self._eklenen = []
        while y.sayi() < MAKS_KLON:
            y.ekle()
            self._eklenen.append(y.klonlar[-1])
        self.hayaletler = list(y.klonlar)
        self.geom = y.ana.screen().availableGeometry()
        self.C = max(4, min(8, int(self.geom.width() * 0.6) // HUCRE))
        self.R = max(3, min(5, int(self.geom.height() * 0.6) // HUCRE))
        self.W = self.C * HUCRE
        self.H = self.R * HUCRE
        self.ox = (self.geom.width() - self.W) // 2
        self.oy = (self.geom.height() - self.H) // 2
        self._guncelle_rect = QRect(self.ox - 170, self.oy - 170, self.W + 340, self.H + 340)
        self._labirent_uret()

        self.ov = FareOyunuOverlay(self, self.geom)
        self.ov.show()
        for b in self.hayaletler:
            try:
                b._yakinlik_zamanlayici.stop()   # kendi imleç takibi dursun
            except Exception:
                pass
            b.setFixedSize(HAYALET_BOYUT, HAYALET_BOYUT)
        self._one_getir()

        self.gs = []
        for b in self.hayaletler:
            self.gs.append({"b": b, "p": self._pencere_merkezi(b), "hedef": None, "seg": None,
                            "asama": None, "ayni": False, "spawn": None})
        self.ilerleme = [0.0] * len(self.segler)
        self.yanan_seg = None
        self.fare_hiz = QPointF(0, 0)
        self._onceki_fare = None
        self.sonuc = None
        self.faz = "hazirlan"
        self.faz_t = time.monotonic()
        self.son_t = self.faz_t
        self.son_one = self.faz_t
        self.son_bak = 0.0
        self._zaman.start()

    def durdur(self) -> None:
        if self.faz is None:
            return
        self._zaman.stop()
        self.faz = None
        if self.ov is not None:
            self.ov.close()
            self.ov.deleteLater()
            self.ov = None
        y = self.y
        for g in getattr(self, "gs", []):
            b = g["b"]
            try:
                b.setFixedSize(BOYUT, BOYUT)
                b._baska_bakiyor = False
                self._js(b, "window.bubble && window.bubble.releaseLook && window.bubble.releaseLook();")
                b._yakinlik_zamanlayici.start()
            except Exception:
                pass
        for k in list(self._eklenen):
            y.kaldir(k)
        now = time.monotonic()
        for b in y._hepsi():
            d = y._d.get(b)
            if d is not None:
                d["pos"] = QPointF(b.pos())
                d["son"] = b.pos()
                d["hedef"] = None
                d["bekle"] = now + 2.0
        y._sonraki_oyun = now + random.uniform(40, 80)
        self.gs = []

    # --- yardımcılar ---------------------------------------------------
    @staticmethod
    def _js(b, kod: str) -> None:
        KlonYoneticisi._js(b, kod)

    def _one_getir(self) -> None:
        for b in self.hayaletler:
            b.raise_()
        self.y.ana.raise_()

    def _pencere_merkezi(self, b) -> QPointF:
        p = b.pos()
        return QPointF(p.x() + b.width() / 2 - self.geom.x() - self.ox,
                       p.y() + b.height() / 2 - self.geom.y() - self.oy)

    def _pencereyi_koy(self, b, p: QPointF) -> None:
        b.move(QPoint(round(self.geom.x() + self.ox + p.x() - b.width() / 2),
                      round(self.geom.y() + self.oy + p.y() - b.height() / 2)))

    def _fare(self) -> QPointF:
        g = QCursor.pos()
        return QPointF(g.x() - self.geom.x() - self.ox, g.y() - self.geom.y() - self.oy)

    @staticmethod
    def _git(p: QPointF, hedef: QPointF, hiz: float, dt: float) -> bool:
        """p'yi hedefe doğru hiz*dt kadar ilerletir (yerinde değiştirir); vardıysa True."""
        vx, vy = hedef.x() - p.x(), hedef.y() - p.y()
        m = math.hypot(vx, vy)
        adim = hiz * dt
        if m <= adim:
            p.setX(hedef.x())
            p.setY(hedef.y())
            return True
        p.setX(p.x() + vx / m * adim)
        p.setY(p.y() + vy / m * adim)
        return False

    # --- labirent ------------------------------------------------------
    def _labirent_uret(self) -> None:
        C, R = self.C, self.R
        h = [[True] * C for _ in range(R + 1)]        # h[r][c]: (r,c) hücresinin üst duvarı
        v = [[True] * (C + 1) for _ in range(R)]      # v[r][c]: (r,c) hücresinin sol duvarı
        ziyaret = {(0, 0)}
        yigin = [(0, 0)]
        while yigin:
            r, c = yigin[-1]
            komsu = [(r + dr, c + dc) for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))
                     if 0 <= r + dr < R and 0 <= c + dc < C and (r + dr, c + dc) not in ziyaret]
            if not komsu:
                yigin.pop()
                continue
            nr, nc = random.choice(komsu)
            if nr == r + 1:
                h[r + 1][c] = False
            elif nr == r - 1:
                h[r][c] = False
            elif nc == c + 1:
                v[r][c + 1] = False
            else:
                v[r][c] = False
            ziyaret.add((nr, nc))
            yigin.append((nr, nc))
        # döngüler aç: birden fazla yol/çıkış olsun
        ic = [("h", r, c) for r in range(1, R) for c in range(C) if h[r][c]]
        ic += [("v", r, c) for r in range(R) for c in range(1, C) if v[r][c]]
        random.shuffle(ic)
        for t, r, c in ic[:int(len(ic) * 0.28)]:
            (h if t == "h" else v)[r][c] = False
        self.h, self.v = h, v

        segler = []   # (x0, y0, x1, y1, kenar_mi)
        for r in range(R + 1):
            c = 0
            while c < C:
                if h[r][c]:
                    c0 = c
                    while c < C and h[r][c]:
                        c += 1
                    segler.append((c0 * HUCRE, r * HUCRE, c * HUCRE, r * HUCRE, r in (0, R)))
                else:
                    c += 1
        for c in range(C + 1):
            r = 0
            while r < R:
                if v[r][c]:
                    r0 = r
                    while r < R and v[r][c]:
                        r += 1
                    segler.append((c * HUCRE, r0 * HUCRE, c * HUCRE, r * HUCRE, c in (0, C)))
                else:
                    r += 1
        kenar = [s_ for s_ in segler if s_[4]]
        ic_s = [s_ for s_ in segler if not s_[4]]
        random.shuffle(ic_s)
        self.segler = []
        for x0, y0, x1, y1, _ in kenar + ic_s:
            if random.random() < 0.5:
                x0, y0, x1, y1 = x1, y1, x0, y0   # çizim yönü rastgele
            self.segler.append((float(x0), float(y0), float(x1), float(y1)))
        self.kuyruk = list(range(len(self.segler)))

    def _acik(self, r: int, c: int, dr: int, dc: int) -> bool:
        if dr == 1:
            return not self.h[r + 1][c]
        if dr == -1:
            return not self.h[r][c]
        if dc == 1:
            return not self.v[r][c + 1]
        return not self.v[r][c]

    def _komsular(self, r: int, c: int):
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < self.R and 0 <= nc < self.C and self._acik(r, c, dr, dc):
                yield nr, nc

    def _hucre(self, p: QPointF):
        c = min(max(int(p.x() // HUCRE), 0), self.C - 1)
        r = min(max(int(p.y() // HUCRE), 0), self.R - 1)
        return r, c

    @staticmethod
    def _hucre_merkezi(r: int, c: int) -> QPointF:
        return QPointF((c + 0.5) * HUCRE, (r + 0.5) * HUCRE)

    def _sonraki(self, bas, hedef):
        """bas -> hedef en kısa yol üzerindeki bir sonraki hücre (BFS)."""
        if bas == hedef:
            return bas
        mesafe = {hedef: 0}
        kuyruk = [hedef]
        i = 0
        while i < len(kuyruk):
            cur = kuyruk[i]
            i += 1
            for n in self._komsular(*cur):
                if n not in mesafe:
                    mesafe[n] = mesafe[cur] + 1
                    kuyruk.append(n)
        en = min(self._komsular(*bas), key=lambda n: mesafe.get(n, 1e9), default=bas)
        return en

    @staticmethod
    def _nokta_dogru_mesafe(px, py, x0, y0, x1, y1) -> float:
        dx, dy = x1 - x0, y1 - y0
        uz = dx * dx + dy * dy
        t = 0.0 if uz == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / uz))
        return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))

    def _duvara_degdi(self, m: QPointF):
        """Dönüş: değen segment indeksi, labirent dışındaysa -2, değmiyorsa None."""
        if m.x() < 0 or m.y() < 0 or m.x() > self.W or m.y() > self.H:
            return -2
        for i, (x0, y0, x1, y1) in enumerate(self.segler):
            if self._nokta_dogru_mesafe(m.x(), m.y(), x0, y0, x1, y1) <= DUVAR_TEMAS:
                return i
        return None

    # --- ana döngü -----------------------------------------------------
    def _adim(self) -> None:
        now = time.monotonic()
        dt = min(now - self.son_t, 0.05)
        self.son_t = now
        m = self._fare()
        if self._onceki_fare is not None and dt > 0:
            vx = (m.x() - self._onceki_fare.x()) / dt
            vy = (m.y() - self._onceki_fare.y()) / dt
            self.fare_hiz = QPointF(self.fare_hiz.x() * 0.85 + vx * 0.15,
                                    self.fare_hiz.y() * 0.85 + vy * 0.15)
        self._onceki_fare = m
        if now - self.son_one > 0.3:
            self._one_getir()
            self.son_one = now

        if self.faz == "hazirlan":
            if now - self.faz_t > HAZIRLIK_SN:
                self.faz, self.faz_t = "ciz", now
        elif self.faz == "ciz":
            self._ciz_adim(dt, now)
        elif self.faz in ("say", "bekle"):
            self._say_adim(dt, now, m)
        elif self.faz == "oyun":
            self._oyun_adim(dt, now, m)
        elif self.faz == "bitti":
            if now - self.faz_t > 2.8:
                self.durdur()
                return

        for g in self.gs:
            self._pencereyi_koy(g["b"], g["p"])
        if now - self.son_bak > 0.1:
            self.son_bak = now
            self._bak(m)
        if self.ov is not None:
            self.ov.update(self._guncelle_rect)

    def _bak(self, m: QPointF) -> None:
        for g in self.gs:
            b = g["b"]
            gx = m.x() + self.geom.x() + self.ox - b.pos().x()
            gy = m.y() + self.geom.y() + self.oy - b.pos().y()
            self._js(b, f"window.bubble && window.bubble.lookAtPoint({gx:.0f}, {gy:.0f});")

    def _ciz_adim(self, dt: float, now: float) -> None:
        for g in self.gs:
            if g["seg"] is None and self.kuyruk:
                g["seg"] = self.kuyruk.pop(0)
                g["asama"] = "git"
            if g["seg"] is None:
                continue
            x0, y0, x1, y1 = self.segler[g["seg"]]
            if g["asama"] == "git":
                if self._git(g["p"], QPointF(x0, y0), 800.0, dt):
                    g["asama"] = "ciz"
            else:
                uz = math.hypot(x1 - x0, y1 - y0) or 1.0
                t = min(1.0, self.ilerleme[g["seg"]] + 560.0 * dt / uz)
                self.ilerleme[g["seg"]] = t
                g["p"] = QPointF(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
                if t >= 1.0:
                    g["seg"] = None
        if not self.kuyruk and all(g["seg"] is None for g in self.gs):
            kose = [(0, 0), (0, self.C - 1), (self.R - 1, 0), (self.R - 1, self.C - 1)]
            random.shuffle(kose)
            for g, (r, c) in zip(self.gs, kose):
                g["spawn"] = self._hucre_merkezi(r, c)
            self.faz, self.faz_t = "say", now

    def _say_adim(self, dt: float, now: float, m: QPointF) -> None:
        for g in self.gs:
            if g["spawn"] is not None:
                self._git(g["p"], g["spawn"], 650.0, dt)
        if self.faz == "say":
            if now - self.faz_t >= GERI_SAYIM_SN:
                self.faz, self.faz_t = "bekle", now
        else:  # fare labirentin içine girip duvardan uzak olunca başla
            if self._duvara_degdi(m) is None:
                self.faz, self.oyun_t0 = "oyun", now

    def _strateji(self, i: int, mc, m: QPointF):
        if i == 1:
            tx = min(max(m.x() + self.fare_hiz.x() * 1.0, 0), self.W - 1)
            ty = min(max(m.y() + self.fare_hiz.y() * 1.0, 0), self.H - 1)
            return self._hucre(QPointF(tx, ty))
        if i == 2:
            g0 = self._hucre(self.gs[0]["p"])
            r = min(max(2 * mc[0] - g0[0], 0), self.R - 1)
            c = min(max(2 * mc[1] - g0[1], 0), self.C - 1)
            return (r, c)
        return mc

    def _oyun_adim(self, dt: float, now: float, m: QPointF) -> None:
        t = now - self.oyun_t0
        dokunan = self._duvara_degdi(m)
        if dokunan is not None:
            self.yanan_seg = dokunan if dokunan >= 0 else None
            self._bitir("yandi", now, m)
            return
        if t >= OYUN_SURESI:
            self._bitir("kazandi", now, m)
            return
        if t < BASLANGIC_BEKLEME:
            return
        hiz = 105.0 + 55.0 * min(1.0, t / OYUN_SURESI)
        mc = self._hucre(m)
        for i, g in enumerate(self.gs):
            cur = self._hucre(g["p"])
            tgt = self._strateji(i, mc, m)
            if cur == tgt:
                mar = 22.0
                x0, y0 = cur[1] * HUCRE + mar, cur[0] * HUCRE + mar
                hedef = QPointF(min(max(m.x(), x0), x0 + HUCRE - 2 * mar),
                                min(max(m.y(), y0), y0 + HUCRE - 2 * mar))
                g["hedef"] = hedef
                g["ayni"] = True
                self._git(g["p"], hedef, hiz, dt)
            else:
                if g["hedef"] is None or g["ayni"]:
                    nxt = self._sonraki(cur, tgt)
                    g["hedef"] = self._hucre_merkezi(*nxt)
                    g["ayni"] = False
                if self._git(g["p"], g["hedef"], hiz, dt):
                    g["hedef"] = None
            if math.hypot(g["p"].x() - m.x(), g["p"].y() - m.y()) < HAYALET_BOYUT * 0.45:
                self._bitir("yakalandi", now, m)
                return

    def _bitir(self, sonuc: str, now: float, m: QPointF) -> None:
        self.faz, self.faz_t, self.sonuc, self.son_fare = "bitti", now, sonuc, QPointF(m)
        tepki = "giggle" if sonuc in ("yandi", "yakalandi") else "pop"
        for g in self.gs:
            self._js(g["b"], f"window.bubble && window.bubble.react && window.bubble.react('{tepki}');")

    # --- çizim ---------------------------------------------------------
    def _yazi(self, p: QPainter, metin: str, merkez: QPointF, punto: int, renk: QColor) -> None:
        f = QFont("Sans", punto)
        f.setBold(True)
        p.setFont(f)
        kutu = QRect(int(merkez.x() - 400), int(merkez.y() - 60), 800, 120)
        p.setPen(QColor(0, 0, 0, 200))
        p.drawText(kutu.translated(2, 2), Qt.AlignmentFlag.AlignCenter, metin)
        p.setPen(renk)
        p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, metin)

    def ciz(self, p: QPainter) -> None:
        if self.faz is None:
            return
        p.translate(self.ox, self.oy)
        p.fillRect(QRect(0, 0, self.W, self.H), QColor(5, 8, 20, 40))   # hafif karartma
        for i, (x0, y0, x1, y1) in enumerate(self.segler):
            t = self.ilerleme[i]
            if t <= 0:
                continue
            a = QPointF(x0, y0)
            b = QPointF(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            yanik = (self.sonuc == "yandi" and i == self.yanan_seg)
            glow = QColor(255, 60, 40, 120) if yanik else QColor(80, 200, 255, 70)
            core = QColor(255, 120, 90, 255) if yanik else QColor(150, 235, 255, 235)
            kalem = QPen(glow, DUVAR_PX + 8)
            kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(kalem)
            p.drawLine(a, b)
            kalem = QPen(core, DUVAR_PX - 1)
            kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(kalem)
            p.drawLine(a, b)

        orta = QPointF(self.W / 2, self.H / 2)
        ust = QPointF(self.W / 2, -26)
        beyaz = QColor(255, 255, 255)
        if self.faz == "hazirlan":
            self._yazi(p, "Hazırlanıyor…", orta, 20, beyaz)
        elif self.faz == "ciz":
            self._yazi(p, "Labirent çiziliyor…", ust, 16, beyaz)
        elif self.faz == "say":
            kalan = max(1, GERI_SAYIM_SN - (time.monotonic() - self.faz_t))
            self._yazi(p, str(int(math.ceil(kalan))), orta, 72, QColor(255, 220, 90))
        elif self.faz == "bekle":
            self._yazi(p, "Fareni labirentin içine getir (duvara değme!)", orta, 18, QColor(255, 220, 90))
        elif self.faz == "oyun":
            t = time.monotonic() - self.oyun_t0
            if t < BASLANGIC_BEKLEME:
                self._yazi(p, "BAŞLA!", orta, 64, QColor(120, 255, 140))
            kalan = max(0.0, OYUN_SURESI - t)
            self._yazi(p, f"Hayatta kal: {kalan:0.0f} sn", ust, 16, beyaz)
        elif self.faz == "bitti":
            gec = time.monotonic() - self.faz_t
            if self.sonuc == "yandi":
                r = 30 + gec * 90
                alfa = int(max(0, 200 - gec * 70))
                g = QRadialGradient(self.son_fare, r)
                g.setColorAt(0.0, QColor(255, 230, 120, alfa))
                g.setColorAt(0.5, QColor(255, 80, 30, int(alfa * 0.8)))
                g.setColorAt(1.0, QColor(255, 0, 0, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(self.son_fare, r, r)
                self._yazi(p, "YANDIN!", orta, 54, QColor(255, 90, 60))
            elif self.sonuc == "yakalandi":
                self._yazi(p, "YAKALANDIN!", orta, 54, QColor(255, 90, 60))
            else:
                self._yazi(p, "KAZANDIN!", orta, 54, QColor(120, 255, 140))

"""
arayuz/el_sallama.py

"Bana bak" + el sallama:

  1) Kısayol (varsayılan Ctrl+Alt+B) ya da sohbetten "bana bak" -> Bubble sana
     bakar, kamera KISA süre (OTURUM_SN) açılır.
  2) Kamerada el sallama algılanırsa (ekstra kütüphane YOK, sadece OpenCV
     hareket analizi) ana Bubble sevinip sallanır.
  3) Ekranda klonlardan oluşan bir el belirir, el sallar, sonra hepsi yok olur.
     El ya "bubble" (yüzlü, renkli baloncuklar) ya da "sekil" (yüzlerce rastgele
     renkli şekil) olur - seçimi Bubble rastgele yapar.

Kamera sadece oturum süresince açık (guvenlik/kamera.py'deki KameraOturumu),
sürekli dinleme YOK. Oturum: el sallanınca, süre dolunca ya da kısayola tekrar
basılınca kapanır.

Klon el, gerçek klon pencereleri DEĞİL: tek bir şeffaf, tıklamayı geçiren
katmanda çizilen küçük sprite'lar (onlarca/yüzlerce QWebEngine açmak ağır olurdu).
Orijinal Bubble ele katılmaz.

Dışarıdan kullanım:
    el_sallama.kur(kucuk_bubble, kisayol_dinleyici)   # bir kere, açılışta
    el_sallama.bana_bak_iste()                         # her thread'den güvenli
    el_sallama.el_goster_iste("bubble" | "sekil" | "") # sadece eli göster
"""

import math
import random
import sys
import time
from collections import deque

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap,
                         QPolygonF, QRadialGradient)
from PyQt6.QtWidgets import QWidget

# ----------------------------------------------------------------------
# Ayarlar

OTURUM_SN = 20.0          # "bana bak" sonrası kameranın açık kalacağı en uzun süre
ISINMA_SN = 1.0           # kamera açıldıktan sonra bu kadar süre hareket yok sayılır
BAKIS_NOKTASI = (50, 50)  # maskot penceresinde "karşıya/kameraya bak" noktası (100x100'ün ortası)

GEL_SN = 1.6              # klonların uçup ele dönüştüğü süre
SALLA_SN = 3.8            # el sallama süresi
YOK_SN = 1.1              # dağılma süresi
SALLA_FREK = 1.7          # Hz
SALLA_GENLIK = 0.42       # radyan (~24 derece)
PARMAK_GENLIK = 0.16      # parmak ucu ekstra sallanma

PALET = ["#ff6b35", "#4fb0ff", "#6fd98f", "#c58bff", "#ffd23f",
         "#ff5d8f", "#2ec4b6", "#ff9f1c", "#8ecae6", "#e76f51"]

# ----------------------------------------------------------------------
# El şekli (birim: S = el ölçeği; bilek merkezi (0, 0), parmaklar yukarı = -y)

_PARMAKLAR = [  # x0, y0, x1, y1, yarıçap
    (-0.210, -0.50, -0.235, -0.92, 0.056),   # işaret
    (-0.070, -0.52, -0.075, -1.00, 0.058),   # orta
    (0.070, -0.50, 0.085, -0.94, 0.056),     # yüzük
    (0.205, -0.45, 0.235, -0.78, 0.050),     # serçe
    (-0.220, -0.16, -0.520, -0.44, 0.062),   # baş parmak
    (0.0, 0.00, 0.0, 0.20, 0.150),           # bilek
]
_AVUC = (0.0, -0.27, 0.28, 0.28, 0.13)       # cx, cy, yarı genişlik, yarı yükseklik, köşe
_PIVOT = (0.0, 0.12)                          # sallanma ekseni (bilek)
_PARMAK_TABAN_Y = -0.45


def _elde_mi(x: float, y: float) -> bool:
    cx, cy, hw, hh, rr = _AVUC
    dx = max(abs(x - cx) - (hw - rr), 0.0)
    dy = max(abs(y - cy) - (hh - rr), 0.0)
    if math.hypot(dx, dy) <= rr:
        return True
    for x0, y0, x1, y1, r in _PARMAKLAR:
        vx, vy = x1 - x0, y1 - y0
        t = ((x - x0) * vx + (y - y0) * vy) / (vx * vx + vy * vy)
        t = max(0.0, min(1.0, t))
        if math.hypot(x - (x0 + t * vx), y - (y0 + t * vy)) <= r:
            return True
    return False


def el_noktalari(aralik: float):
    """Elin içini sarsıntılı ızgarayla doldurur (hızlı, üst üste binmeyen dağılım)."""
    nokta = []
    x_ = -0.62
    while x_ < 0.40:
        y_ = -1.10
        while y_ < 0.25:
            x = x_ + random.uniform(-0.35, 0.35) * aralik
            y = y_ + random.uniform(-0.35, 0.35) * aralik
            if _elde_mi(x, y):
                nokta.append((x, y))
            y_ += aralik
        x_ += aralik
    return nokta


# ----------------------------------------------------------------------
# Sprite'lar

def _yildiz(r, ic=0.45):
    p = QPolygonF()
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * ic
        p.append(QPointF(rr * math.cos(a), rr * math.sin(a)))
    return p


def _sekil_yolu(ad: str, r: float) -> QPainterPath:
    y = QPainterPath()
    if ad == "daire":
        y.addEllipse(QPointF(0, 0), r, r)
    elif ad == "kare":
        y.addRoundedRect(QRectF(-r * .8, -r * .8, r * 1.6, r * 1.6), r * .25, r * .25)
    elif ad == "ucgen":
        y.addPolygon(QPolygonF([QPointF(0, -r), QPointF(r * .95, r * .75), QPointF(-r * .95, r * .75)]))
        y.closeSubpath()
    elif ad == "yildiz":
        y.addPolygon(_yildiz(r))
        y.closeSubpath()
    elif ad == "baklava":
        y.addPolygon(QPolygonF([QPointF(0, -r), QPointF(r * .75, 0), QPointF(0, r), QPointF(-r * .75, 0)]))
        y.closeSubpath()
    elif ad == "altigen":
        p = QPolygonF()
        for k in range(6):
            a = k * math.pi / 3
            p.append(QPointF(r * math.cos(a), r * math.sin(a)))
        y.addPolygon(p)
        y.closeSubpath()
    else:  # kalp
        y.moveTo(0, r * .8)
        y.cubicTo(-r * 1.3, -r * .1, -r * .6, -r * 1.0, 0, -r * .3)
        y.cubicTo(r * .6, -r * 1.0, r * 1.3, -r * .1, 0, r * .8)
        y.closeSubpath()
    return y


SEKILER = ["daire", "kare", "ucgen", "yildiz", "baklava", "altigen", "kalp"]


def _sprite_yap(sekil: str, renk: QColor, r: float, saydam: bool) -> QPixmap:
    kenar = int(math.ceil(r * 2)) + 8
    pm = QPixmap(kenar, kenar)
    pm.fill(Qt.GlobalColor.transparent)
    q = QPainter(pm)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = kenar / 2
    if sekil == "bubble":
        rr = r - 1
        if saydam:
            g = QRadialGradient(c, c, rr)
            g.setColorAt(0.0, QColor(renk.red(), renk.green(), renk.blue(), 35))
            g.setColorAt(0.7, QColor(renk.red(), renk.green(), renk.blue(), 90))
            g.setColorAt(1.0, QColor(renk.red(), renk.green(), renk.blue(), 200))
            q.setBrush(QBrush(g))
            q.setPen(QPen(renk.lighter(140), 1.4))
        else:
            g = QRadialGradient(c - rr * .3, c - rr * .35, rr * 1.4)
            g.setColorAt(0.0, renk.lighter(135))
            g.setColorAt(1.0, renk)
            q.setBrush(QBrush(g))
            q.setPen(QPen(renk.darker(140), 1.2))
        q.drawEllipse(QPointF(c, c), rr, rr)
        # parlama
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(255, 255, 255, 170))
        q.drawEllipse(QPointF(c - rr * .42, c - rr * .5), rr * .2, rr * .13)
        # Bubble'ın dikey, yuvarlak köşeli gözleri
        q.setBrush(QColor(21, 21, 28, 235))
        gw, gh = max(2.0, rr * .30), max(4.0, rr * .62)
        for dx in (-0.36, 0.36):
            q.drawRoundedRect(QRectF(c + dx * rr - gw / 2, c - gh / 2 - rr * .05, gw, gh), gw / 2, gw / 2)
    else:
        q.translate(c, c)
        q.setBrush(renk)
        q.setPen(QPen(renk.darker(135), 1.2))
        q.drawPath(_sekil_yolu(sekil, r - 2))
    q.end()
    return pm


# ----------------------------------------------------------------------
# Animasyon

def _smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


class _Par:
    __slots__ = ("hx", "hy", "r", "renk", "sekil", "aci", "don", "bx", "by",
                 "gec", "sure", "yok", "sw")


class _ElKatmani(QWidget):
    """Tüm ekranı kaplayan, görünmez ve tıklamayı altına geçiren çizim katmanı."""

    def __init__(self, anim, geom):
        super().__init__()
        self._anim = anim
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setGeometry(geom)

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:
            self._anim.ciz(p)
        except Exception as hata:
            print(f"[el_sallama] çizim hatası: {hata}", file=sys.stderr)
        p.end()


class ElAnimasyonu(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ov = None
        self.par = []
        self._cache = {}
        self._t0 = 0.0
        self._t_zorla = None
        self._zaman = QTimer(self)
        self._zaman.setInterval(16)
        self._zaman.timeout.connect(self._tik)

    def calisiyor(self) -> bool:
        return self.ov is not None

    # --- hazırlık (testte de kullanılır) ----------------------------------
    def hazirla(self, genislik: int, yukseklik: int, mod: str, saydam: bool, ax_oran: float = None):
        self.mod, self.saydam = mod, saydam
        self.W, self.H = genislik, yukseklik
        self.S = min(yukseklik * 0.5, genislik * 0.45)
        ax_oran = ax_oran if ax_oran is not None else random.uniform(0.38, 0.62)
        self.ax, self.ay = genislik * ax_oran, yukseklik * 0.80
        self.toplam = GEL_SN + SALLA_SN + YOK_SN
        self.yok_bas = GEL_SN + SALLA_SN
        self._cache = {}
        aralik = 0.050 if mod == "bubble" else 0.036
        self.par = []
        for hx, hy in el_noktalari(aralik):
            q = _Par()
            q.hx, q.hy = hx, hy
            temel = aralik * self.S * (0.60 if mod == "bubble" else 0.62)
            q.r = temel * random.uniform(0.85, 1.12)
            q.renk = QColor(random.choice(PALET))
            if mod == "sekil":
                q.renk = q.renk.lighter(random.randint(90, 125))
            q.sekil = "bubble" if mod == "bubble" else random.choice(SEKILER)
            q.aci = random.uniform(0, 360)
            q.don = random.uniform(-220, 220)
            kenar = random.choice((0, 1, 2, 3))
            if kenar == 0:
                q.bx, q.by = random.uniform(0, genislik), -60
            elif kenar == 1:
                q.bx, q.by = random.uniform(0, genislik), yukseklik + 60
            elif kenar == 2:
                q.bx, q.by = -60, random.uniform(0, yukseklik)
            else:
                q.bx, q.by = genislik + 60, random.uniform(0, yukseklik)
            q.gec = random.uniform(0, GEL_SN - 1.0)
            q.sure = random.uniform(0.7, 1.0)
            q.yok = random.uniform(0, 0.55)
            q.sw = random.uniform(-90, 90)
            self.par.append(q)

    # --- başlat / durdur ---------------------------------------------------
    def baslat(self, ana, mod: str = None) -> bool:
        if self.ov is not None:
            return False
        geom = ana.screen().availableGeometry()
        mod = mod if mod in ("bubble", "sekil") else random.choice(("bubble", "sekil"))
        saydam = getattr(ana, "_gorunum", "") == "baloncuk"
        self.hazirla(geom.width(), geom.height(), mod, saydam)
        self.ov = _ElKatmani(self, geom)
        self._t0 = time.monotonic()
        self.ov.show()
        self._zaman.start()
        return True

    def durdur(self) -> None:
        self._zaman.stop()
        if self.ov is not None:
            self.ov.close()
            self.ov.deleteLater()
            self.ov = None
        self.par = []
        self._cache = {}

    def _tik(self) -> None:
        if self.ov is None:
            return
        if time.monotonic() - self._t0 >= self.toplam:
            self.durdur()
            return
        self.ov.update()

    # --- çizim -------------------------------------------------------------
    def _sprite(self, q: _Par) -> QPixmap:
        anahtar = (q.sekil, q.renk.rgb(), int(q.r), self.saydam)
        pm = self._cache.get(anahtar)
        if pm is None:
            pm = self._cache[anahtar] = _sprite_yap(q.sekil, q.renk, int(q.r), self.saydam)
        return pm

    def ciz(self, p: QPainter) -> None:
        t = self._t_zorla if self._t_zorla is not None else time.monotonic() - self._t0
        wt = t - GEL_SN
        zarf = _smooth(wt / 0.6) * (1.0 - _smooth((t - self.yok_bas + 0.35) / 0.35))
        faz = 2 * math.pi * SALLA_FREK * max(0.0, wt)
        th = SALLA_GENLIK * zarf * math.sin(faz)
        fl = PARMAK_GENLIK * zarf * math.sin(faz + 0.9)
        c, s = math.cos(th), math.sin(th)
        px, py = _PIVOT
        S = self.S
        merkez_x = self.ax
        merkez_y = self.ay - 0.5 * S

        for q in self.par:
            x, y = q.hx, q.hy
            if y < _PARMAK_TABAN_Y and fl:
                f = min(1.0, (_PARMAK_TABAN_Y - y) / 0.45)
                ca, sa = math.cos(fl * f), math.sin(fl * f)
                dx, dy = x, y - _PARMAK_TABAN_Y
                x = dx * ca - dy * sa
                y = _PARMAK_TABAN_Y + dx * sa + dy * ca
            dx, dy = x - px, y - py
            hedef_x = self.ax + S * (dx * c - dy * s)
            hedef_y = self.ay + S * (dx * s + dy * c)

            sx, sy, olcek, alfa, aci = hedef_x, hedef_y, 1.0, 1.0, q.aci
            ring = 0.0

            u = (t - q.gec) / q.sure
            if u < 1.0:
                if u <= 0.0:
                    continue
                e = 1.0 - (1.0 - u) ** 3
                sw = math.sin(math.pi * u) * q.sw
                sx = q.bx + (hedef_x - q.bx) * e + sw
                sy = q.by + (hedef_y - q.by) * e - sw * 0.5
                olcek = _smooth(u * 1.5)
                alfa = min(1.0, u * 3.0)
                aci = q.aci + q.don * (1 - u)
            else:
                aci = q.aci + q.don * 0.15 * max(0.0, wt) if self.mod == "sekil" else q.aci
                v = (t - self.yok_bas - q.yok) / 0.45
                if v > 0.0:
                    if v >= 1.0:
                        continue
                    alfa = 1.0 - v
                    if self.mod == "bubble":
                        olcek = 1.0 + 0.5 * v
                        ring = v
                    else:
                        olcek = 1.0 - 0.7 * v
                        mx, my = sx - merkez_x, sy - merkez_y
                        m = math.hypot(mx, my) or 1.0
                        sx += mx / m * v * 80
                        sy += my / m * v * 80 - v * 40
                        aci += v * 160

            pm = self._sprite(q)
            p.save()
            p.translate(sx, sy)
            if self.mod == "sekil":
                p.rotate(aci)
            p.scale(olcek, olcek)
            p.setOpacity(max(0.0, min(1.0, alfa)))
            p.drawPixmap(int(-pm.width() / 2), int(-pm.height() / 2), pm)
            if ring:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(q.renk.red(), q.renk.green(), q.renk.blue(), 200), 2))
                p.setOpacity(max(0.0, 0.9 - ring))
                rr = q.r * (1.0 + 0.9 * ring)
                p.drawEllipse(QPointF(0, 0), rr, rr)
            p.restore()


# ----------------------------------------------------------------------
# El sallama algılama (OpenCV hareket analizi, ekstra kütüphane yok)

class SallamaAlgilayici:
    """Karelerden 'yatay, tekrarlı el hareketi' arar: hareket merkezinin x'i
    kısa sürede en az `min_donus` kez yön değiştirirse = sallama."""

    def __init__(self, pencere_sn=2.0, min_donus=3, esik=0.03, min_genlik=0.07,
                 min_alan=0.004, max_alan=0.40):
        import cv2
        import numpy as np
        self._cv2, self._np = cv2, np
        self.pencere_sn, self.min_donus = pencere_sn, min_donus
        self.esik, self.min_genlik = esik, min_genlik
        self.min_alan, self.max_alan = min_alan, max_alan
        self.sifirla()

    def sifirla(self):
        self._onceki = None
        self._iz = deque()

    def isle(self, kare, t=None) -> bool:
        cv2, np = self._cv2, self._np
        t = time.monotonic() if t is None else t
        k = cv2.resize(kare, (160, 120))
        g = cv2.GaussianBlur(cv2.cvtColor(k, cv2.COLOR_BGR2GRAY), (9, 9), 0)
        if self._onceki is None:
            self._onceki = g
            return False
        fark = cv2.absdiff(self._onceki, g)
        self._onceki = g
        _, m = cv2.threshold(fark, 22, 255, cv2.THRESH_BINARY)
        m = cv2.dilate(m, None, iterations=2)
        alan = cv2.countNonZero(m) / m.size
        while self._iz and t - self._iz[0][0] > self.pencere_sn:
            self._iz.popleft()
        if alan < self.min_alan:
            return False
        if alan > self.max_alan:          # kamera sarsıldı / ışık değişti
            self._iz.clear()
            return False
        ys, xs = np.nonzero(m)
        self._iz.append((t, float(xs.mean()) / 160.0, float(ys.mean()) / 120.0))
        return self._kontrol()

    def _kontrol(self) -> bool:
        if len(self._iz) < 8:
            return False
        xs = [p[1] for p in self._iz]
        ys = [p[2] for p in self._iz]
        # hafif yumuşatma
        xs = [sum(xs[max(0, i - 1):i + 2]) / len(xs[max(0, i - 1):i + 2]) for i in range(len(xs))]
        if max(xs) - min(xs) < self.min_genlik:
            return False
        if (max(xs) - min(xs)) < 1.2 * (max(ys) - min(ys)):   # dikey ağırlıklı (baş sallama vb.)
            return False
        donus, yon, uc = 0, 0, xs[0]
        for x in xs[1:]:
            if yon >= 0 and x > uc:
                uc = x
                yon = 1 if yon == 0 and x - xs[0] > self.esik else yon
            if yon == 1:
                if x > uc:
                    uc = x
                elif uc - x > self.esik:
                    donus += 1
                    yon, uc = -1, x
            elif yon == -1:
                if x < uc:
                    uc = x
                elif x - uc > self.esik:
                    donus += 1
                    yon, uc = 1, x
            else:
                if xs[0] - x > self.esik:
                    yon, uc = -1, x
        return donus >= self.min_donus


class KameraIsci(QThread):
    sallandi = pyqtSignal()
    bitti = pyqtSignal(str)       # "sallandi" | "zaman" | "iptal" | "kamera"

    def __init__(self, sure: float = OTURUM_SN, parent=None):
        super().__init__(parent)
        self._sure = sure
        self._dur = False

    def iptal(self) -> None:
        self._dur = True

    def run(self) -> None:
        sonuc = "zaman"
        kamera = None
        try:
            from guvenlik.kamera import KameraOturumu
            kamera = KameraOturumu()
            if not kamera.ac():
                self.bitti.emit("kamera")
                return
            alg = SallamaAlgilayici()
            bas = time.monotonic()
            sifirlandi = False
            while not self._dur and time.monotonic() - bas < self._sure:
                kare = kamera.kare()
                if kare is None:
                    time.sleep(0.05)
                    continue
                gecen = time.monotonic() - bas
                if gecen < ISINMA_SN:
                    alg.isle(kare)           # pozlama oturana kadar sadece besle
                    continue
                if not sifirlandi:
                    alg.sifirla()
                    sifirlandi = True
                    continue
                if alg.isle(kare):
                    sonuc = "sallandi"
                    break
                time.sleep(0.03)
            else:
                sonuc = "iptal" if self._dur else "zaman"
        except Exception as hata:
            print(f"[el_sallama] kamera hatası: {hata}", file=sys.stderr)
            sonuc = "kamera"
        finally:
            if kamera is not None:
                kamera.kapat()
        if sonuc == "sallandi":
            self.sallandi.emit()
        self.bitti.emit(sonuc)


# ----------------------------------------------------------------------
# Yönetici

class ElSallamaYoneticisi(QObject):
    _iste = pyqtSignal()
    _el_iste = pyqtSignal(str)

    def __init__(self, ana):
        super().__init__(ana)
        self.ana = ana
        self.anim = ElAnimasyonu(self)
        self._isci = None
        self._bakis = QTimer(self)
        self._bakis.setInterval(100)
        self._bakis.timeout.connect(self._bak)
        self._sev = QTimer(self)
        self._sev.setInterval(16)
        self._sev.timeout.connect(self._sev_adim)
        self._sev_t0 = 0.0
        self._sev_yer = None
        self._iste.connect(lambda: self.bana_bak(False))   # sohbetten gelen tekrar komut iptal ETMEZ
        self._el_iste.connect(self.el_goster)

    # --- yardımcılar --------------------------------------------------------
    def _js(self, kod: str) -> None:
        try:
            self.ana.view.page().runJavaScript(kod)
        except Exception:
            pass

    def _meshgul(self) -> bool:
        try:
            ky = getattr(self.ana, "_klonlar_y", None)
            if ky is not None and ky.fare_oyunu.calisiyor():
                return True
        except Exception:
            pass
        return self.anim.calisiyor()

    # --- bana bak -----------------------------------------------------------
    def bana_bak(self, iptal_edebilir: bool = True) -> None:
        if self._isci is not None and self._isci.isRunning():
            if iptal_edebilir:
                self._isci.iptal()        # kısayola tekrar basmak = iptal
            return
        if self._meshgul():
            return
        self.ana._imlec_yakinda = False
        self._bakis.start()
        self._bak()
        self._isci = KameraIsci(OTURUM_SN, self)
        self._isci.sallandi.connect(self._sallandi)
        self._isci.bitti.connect(self._bitti)
        self._isci.finished.connect(self._isci.deleteLater)
        self._isci.start()

    def _bak(self) -> None:
        x, y = BAKIS_NOKTASI
        self._js(f"window.bubble && window.bubble.lookAtPoint({x}, {y});")

    def _bitti(self, sebep: str) -> None:
        self._bakis.stop()
        self._js("window.bubble && window.bubble.releaseLook && window.bubble.releaseLook();")
        if sebep == "kamera":
            print("[el_sallama] kamera açılamadı", file=sys.stderr)
            self._js("window.bubble && window.bubble.react && window.bubble.react('poke');")
        self._isci = None

    # --- sevinç + el --------------------------------------------------------
    def _sallandi(self) -> None:
        self._js("window.bubble && window.bubble.react && window.bubble.react('giggle');")
        self._sev_t0 = time.monotonic()
        self._sev_yer = self.ana.pos()
        self._sev.start()
        QTimer.singleShot(350, lambda: self.el_goster(""))

    def _sev_adim(self) -> None:
        t = time.monotonic() - self._sev_t0
        sure = 1.4
        if t >= sure:
            self._sev.stop()
            self.ana.move(self._sev_yer)
            return
        k = 1.0 - t / sure
        dx = 9 * math.sin(t * 26) * k
        dy = -14 * abs(math.sin(t * 13)) * k
        self.ana.move(self._sev_yer.x() + int(dx), self._sev_yer.y() + int(dy))

    def el_goster(self, mod: str = "") -> None:
        if self.anim.calisiyor():
            return
        try:
            ky = getattr(self.ana, "_klonlar_y", None)
            if ky is not None and ky.fare_oyunu.calisiyor():
                return
        except Exception:
            pass
        self.anim.baslat(self.ana, mod or None)


# ----------------------------------------------------------------------
# Dışarıya açılan kapı

_yonetici = None


def kur(ana, kisayol=None):
    """Açılışta bir kere: kur(kucuk_bubble, kisayol_dinleyici)."""
    global _yonetici
    _yonetici = ElSallamaYoneticisi(ana)
    if kisayol is not None and hasattr(kisayol, "bana_bak_tetiklendi"):
        kisayol.bana_bak_tetiklendi.connect(lambda: _yonetici.bana_bak(True))
    return _yonetici


def bana_bak_iste() -> bool:
    """Herhangi bir thread'den güvenli (sohbet yeteneği buradan çağırır)."""
    if _yonetici is None:
        return False
    _yonetici._iste.emit()
    return True


def el_goster_iste(mod: str = "") -> bool:
    if _yonetici is None:
        return False
    _yonetici._el_iste.emit(mod)
    return True

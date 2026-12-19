"""Turuncu imleç parıltısı: saydam, tıklamayı geçiren küçük pencere (XWayland/xcb).
Ayrı süreç olarak çalışır; stdin'den 'x y' (0..1 ekran oranı) satırları okur."""
import os, sys, math, time, random
if os.name != "nt":
    os.environ["QT_QPA_PLATFORM"] = "xcb"
from PyQt6.QtCore import Qt, QTimer, QSocketNotifier, QRectF, QPointF
from PyQt6.QtGui import QPainter, QColor, QRadialGradient, QLinearGradient, QPen
from PyQt6.QtWidgets import QApplication, QWidget

BOY = 120
PEEK, UZUN, YAR = 64, 200, 75      # görünen kalınlık, kenar boyunca genişlik, gövde yarıçapı
ACILAR = {"alt": 0, "ust": 180, "sag": -90, "sol": 90}


def ortak(w):
    w.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                     | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                     | (Qt.WindowType.Widget if os.name == "nt" else Qt.WindowType.X11BypassWindowManagerHint))
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def yumusat(t):
    t = min(max(t, 0), 1)
    return t * t * (3 - 2 * t)


class Katman(QWidget):
    def __init__(self):
        super().__init__()
        ortak(self)
        self.resize(BOY, BOY)
        self.t0 = time.time()
        zm = QTimer(self)
        zm.timeout.connect(self.update)
        zm.start(33)

    def konumla(self, x, y):
        g = QApplication.primaryScreen().geometry()
        self.move(int(g.x() + x * g.width() - BOY / 2), int(g.y() + y * g.height() - BOY / 2))
        if not self.isVisible():
            self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = BOY / 2
        nabiz = 0.5 + 0.5 * math.sin((time.time() - self.t0) * 4)
        g = QRadialGradient(c, c, 46)
        g.setColorAt(0, QColor(255, 140, 20, 150))
        g.setColorAt(0.6, QColor(255, 120, 0, int(50 + 40 * nabiz)))
        g.setColorAt(1, QColor(255, 120, 0, 0))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(int(c - 46), int(c - 46), 92, 92)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 150, 30, 230), 2.5))
        r = 16 + 3 * nabiz
        p.drawEllipse(int(c - r), int(c - r), int(2 * r), int(2 * r))


class Gozcu(QWidget):
    """Ekran kenarından sadece gözleri/üst kısmı görünen Bubble. Arada imlece, arada 'sana' bakar."""
    def __init__(self, kenar):
        super().__init__()
        ortak(self)
        self.kenar = kenar if kenar in ACILAR else "sag"
        self.aci = ACILAR[self.kenar]
        yatay = self.kenar in ("alt", "ust")
        self.resize(UZUN if yatay else PEEK, PEEK if yatay else UZUN)
        self.vis = 0.0
        self.imlec = None
        self.bakis = [0.0, 0.0]
        self.karsiBitis = 0
        self.sonrakiKarsi = time.time() + random.uniform(4, 8)
        self.kirpBas, self.sonrakiKirp, self.kirp = 0, time.time() + 3, 0.0
        self.gecis("bekle", random.uniform(2, 5))
        zm = QTimer(self)
        zm.timeout.connect(self.tick)
        zm.start(33)

    def gecis(self, durum, sure):
        self.durum, self.sure, self.tDurum = durum, sure, time.time()

    def yerlestir(self):
        g = QApplication.primaryScreen().geometry()
        f = random.uniform(0.2, 0.8)
        if self.kenar == "alt":
            self.move(int(g.x() + f * g.width() - UZUN / 2), g.y() + g.height() - PEEK)
        elif self.kenar == "ust":
            self.move(int(g.x() + f * g.width() - UZUN / 2), g.y())
        elif self.kenar == "sag":
            self.move(g.x() + g.width() - PEEK, int(g.y() + f * g.height() - UZUN / 2))
        else:
            self.move(g.x(), int(g.y() + f * g.height() - UZUN / 2))

    def tick(self):
        simdi = time.time()
        gec = simdi - self.tDurum
        d = self.durum
        if d == "bekle" and gec > self.sure:
            self.yerlestir()
            self.gecis("cik", 0.7)
        elif d == "cik":
            self.vis = PEEK * yumusat(gec / self.sure)
            if gec >= self.sure:
                self.gecis("dur", random.uniform(5, 12))
        elif d == "dur":
            self.vis = PEEK
            if gec >= self.sure:
                self.gecis("gir", 0.5)
        elif d == "gir":
            self.vis = PEEK * (1 - yumusat(gec / self.sure))
            if gec >= self.sure:
                self.vis = 0
                self.hide()
                self.gecis("bekle", random.uniform(8, 25))
        if self.vis > 0.5 and not self.isVisible():
            self.show()
        if simdi > self.sonrakiKarsi:
            self.karsiBitis = simdi + 1.5
            self.sonrakiKarsi = simdi + random.uniform(6, 12)
        if simdi > self.sonrakiKirp:
            self.kirpBas = simdi
            self.sonrakiKirp = simdi + random.uniform(2.5, 6)
        t = simdi - self.kirpBas
        self.kirp = math.sin(math.pi * t / 0.16) if 0 <= t < 0.16 else 0.0
        hx = hy = 0.0
        if simdi > self.karsiBitis and self.imlec:
            vx = self.imlec[0] - (self.x() + self.width() / 2)
            vy = self.imlec[1] - (self.y() + self.height() / 2)
            m = math.hypot(vx, vy)
            if m > 1:
                th = math.radians(-self.aci)
                ux, uy = vx / m, vy / m
                k = min(1, m / 400)
                hx = (ux * math.cos(th) - uy * math.sin(th)) * k
                hy = (ux * math.sin(th) + uy * math.cos(th)) * k
        self.bakis[0] += (hx - self.bakis[0]) * 0.18
        self.bakis[1] += (hy - self.bakis[1]) * 0.18
        if self.isVisible():
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = UZUN, PEEK
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self.aci)
        p.translate(-W / 2, -H / 2)
        top = H - self.vis
        cy = top + YAR
        g = QLinearGradient(W / 2 - YAR, cy - YAR, W / 2 + YAR, cy + YAR)
        g.setColorAt(0, QColor("#FF8A57"))
        g.setColorAt(0.48, QColor("#FF6B35"))
        g.setColorAt(1, QColor("#EE4F14"))
        p.setBrush(g)
        p.setPen(QPen(QColor(161, 38, 7, 90), 2))
        p.drawEllipse(QPointF(W / 2, cy), YAR, YAR)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(21, 21, 28))
        k = max(0.1, 1 - 0.9 * self.kirp)
        for sx in (-1, 1):
            ex = W / 2 + sx * 24 + self.bakis[0] * 7
            ey = top + 34 + self.bakis[1] * 6
            p.drawRoundedRect(QRectF(ex - 10, ey - 17 * k, 20, 34 * k), 10, 10)


app = QApplication(sys.argv)
k = Katman()
goz = Gozcu(sys.argv[1] if len(sys.argv) > 1 else "sag")


def oku():
    satir = sys.stdin.readline()
    if not satir:
        app.quit()
        return
    try:
        a, b = satir.split()
        x, y = float(a), float(b)
        k.konumla(x, y)
        g = QApplication.primaryScreen().geometry()
        goz.imlec = (g.x() + x * g.width(), g.y() + y * g.height())
    except ValueError:
        pass


bildirici = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Type.Read)
bildirici.activated.connect(oku)
app.exec()

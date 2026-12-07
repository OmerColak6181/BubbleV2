"""Bubble'ın çizim penceresi (küçük bir piksel-çizim programı). Fareyi gosteri.py sürer.
Resim: Openverse'ten (CC0/kamu malı) rastgele konu, olmazsa Bubble'ın kendi çizimleri.
64x64'e indirir, 12 renge kadar düşürür; Bubble fareyle paletten renk seçip sürükleyerek boyar.
Stdout protokolü: KONU ad | KAL x y | HAZIR | RENK i x y | CIZGI i x0 y0 x1 y1 | SON | KAYIT dosya | HATA mesaj"""
import json, os, random, sys, time, urllib.parse, urllib.request
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt6.QtGui import QPainter, QColor, QImage, QPen, QFont, QPolygonF
from PyQt6.QtWidgets import QApplication, QWidget

N, H = 64, 7                        # ızgara, hücre piksel boyu
PW, PH = 640, 540
CX0, CY0 = 150, 56                  # tuval sol-üst (pencere içi)
SW = 34
GALERI = os.path.expanduser("~/bubble/yokluk/galeri")
UA = "BubbleYokluk/1.0 (kisisel masaustu asistani)"
KONULAR = [("cat", "kedi"), ("dog", "köpek"), ("mountain", "dağ"), ("flower", "çiçek"), ("house", "ev"),
           ("fish", "balık"), ("tree", "ağaç"), ("boat", "tekne"), ("bird", "kuş"), ("sunset", "gün batımı"),
           ("apple", "elma"), ("moon", "ay"), ("lighthouse", "deniz feneri"), ("butterfly", "kelebek")]


def yaz(*a):
    try:
        print(*a, flush=True)
    except (BrokenPipeError, OSError):
        QApplication.quit()


def indir(q):
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": q, "license": "cc0,pdm", "mature": "false", "extension": "jpg", "page_size": 20})
    veri = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=8))
    sonuc = veri.get("results", [])
    random.shuffle(sonuc)
    for s in sonuc[:4]:
        for u in (s.get("thumbnail"), s.get("url")):
            if not u:
                continue
            try:
                b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=8).read(3_000_000)
                im = QImage()
                if im.loadFromData(b) and im.width() >= 64 and im.height() >= 64:
                    return im
            except Exception:
                continue
    return None


def ornek(ad):
    im = QImage(64, 64, QImage.Format.Format_RGB32)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    if ad == "Bubble":
        p.fillRect(im.rect(), QColor("#1b1b24"))
        p.setBrush(QColor("#FF6B35"))
        p.drawEllipse(QPointF(32, 34), 22, 22)
        p.setBrush(QColor("#15151c"))
        p.drawRoundedRect(QRectF(22, 26, 7, 14), 3.5, 3.5)
        p.drawRoundedRect(QRectF(36, 26, 7, 14), 3.5, 3.5)
    elif ad == "kalp":
        p.fillRect(im.rect(), QColor("#fff1e6"))
        p.setBrush(QColor("#e0245e"))
        p.drawEllipse(QPointF(24, 26), 12, 12)
        p.drawEllipse(QPointF(40, 26), 12, 12)
        p.drawPolygon(QPolygonF([QPointF(13, 31), QPointF(51, 31), QPointF(32, 54)]))
    elif ad == "ev":
        p.fillRect(im.rect(), QColor("#bfe3ff"))
        p.fillRect(0, 48, 64, 16, QColor("#5aa845"))
        p.fillRect(16, 30, 32, 24, QColor("#e8c58a"))
        p.setBrush(QColor("#c0392b"))
        p.drawPolygon(QPolygonF([QPointF(12, 31), QPointF(52, 31), QPointF(32, 14)]))
        p.fillRect(28, 40, 8, 14, QColor("#6b4423"))
        p.fillRect(19, 35, 7, 7, QColor("#8fd0ff"))
    else:
        p.fillRect(im.rect(), QColor("#7ec8ff"))
        p.setBrush(QColor("#ffd23f"))
        p.drawEllipse(QPointF(32, 32), 14, 14)
        p.setPen(QPen(QColor("#ffb703"), 3))
        for k in range(8):
            import math
            a = k * math.pi / 4
            p.drawLine(QPointF(32 + 19 * math.cos(a), 32 + 19 * math.sin(a)),
                       QPointF(32 + 26 * math.cos(a), 32 + 26 * math.sin(a)))
    p.end()
    return im


def hazirla(im, K, esik=6):
    im = im.scaled(N, N, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    im = im.copy((im.width() - N) // 2, (im.height() - N) // 2, N, N).convertToFormat(QImage.Format.Format_RGB32)
    px = []
    for j in range(N):
        for i in range(N):
            c = QColor(im.pixel(i, j))
            px.append((c.red(), c.green(), c.blue()))
    uniq = list(set(px))
    K = min(K, len(uniq))
    merkez = random.sample(uniq, K)

    def en(c):
        return min(range(K), key=lambda k: sum((c[t] - merkez[k][t]) ** 2 for t in range(3)))
    for _ in range(8):
        gr = [[] for _ in range(K)]
        for c in px:
            gr[en(c)].append(c)
        merkez = [tuple(sum(c[t] for c in g) // len(g) for t in range(3)) if g else merkez[k]
                  for k, g in enumerate(gr)]
    et = [en(c) for c in px]
    et2 = et[:]
    for j in range(N):                       # 3x3 çoğunluk filtresi: tek tük pikselleri temizle
        for i in range(N):
            say = {}
            for dj in (-1, 0, 1):
                for di in (-1, 0, 1):
                    ii, jj = i + di, j + dj
                    if 0 <= ii < N and 0 <= jj < N:
                        say[et[jj * N + ii]] = say.get(et[jj * N + ii], 0) + 1
            k, n = max(say.items(), key=lambda kv: kv[1])
            if n >= esik:
                et2[j * N + i] = k
    say = {}
    for k in et2:
        say[k] = say.get(k, 0) + 1
    sira = sorted(say, key=lambda k: -say[k])
    yeni = {k: n for n, k in enumerate(sira)}
    return [QColor(*merkez[k]) for k in sira], [yeni[k] for k in et2]


class Cizim(QWidget):
    def __init__(self, konu, renkler, hedef):
        super().__init__()
        self.konu, self.renkler, self.hedef = konu, renkler, hedef
        self.tuval = [-1] * (N * N)
        self.renk, self.basili, self.son = None, False, None
        self.degisti, self.tamam = False, 0
        self.sonOlay, self.kalBekle, self.orijin = None, False, None
        os.makedirs(GALERI, exist_ok=True)
        self.dosya = os.path.join(GALERI, time.strftime("cizim-%Y%m%d-%H%M%S.png"))
        self.setMouseTracking(True)
        self.setFixedSize(PW, PH)
        self.setWindowTitle("Bubble Çizim")
        zm = QTimer(self)
        zm.timeout.connect(self.kontrol)
        zm.start(250)
        QTimer.singleShot(1800, self.kalibre)
        self.show()

    # ---- yerleşim ----
    def swatch(self, i):
        return QRectF(20 + (i % 2) * (SW + 10), 70 + (i // 2) * (SW + 10), SW, SW)

    def hucre(self, x, y):
        i, j = int((x - CX0) // H), int((y - CY0) // H)
        return (i, j) if 0 <= i < N and 0 <= j < N else None

    # ---- kalibrasyon: imleci tuval ortasına götürtüp pencerenin gerçek yerini öğren ----
    def kalibre(self):
        g = QApplication.primaryScreen().geometry()
        self.ekran = (g.width(), g.height())
        tahmin = ((g.width() - PW) / 2, (g.height() - PH) / 2)
        yx, yy = CX0 + N * H / 2, CY0 + N * H / 2
        self.kalHedef = (tahmin[0] + yx, tahmin[1] + yy)
        self.tahmin = tahmin
        self.kalBekle, self.kalZaman = True, time.time()
        yaz("KONU", self.konu)
        yaz("KAL", f"{self.kalHedef[0] / g.width():.5f}", f"{self.kalHedef[1] / g.height():.5f}")

    def kontrol(self):
        simdi = time.time()
        if self.kalBekle:
            if self.sonOlay and simdi - self.sonOlay[2] > 0.6:
                self.orijin = (self.kalHedef[0] - self.sonOlay[0], self.kalHedef[1] - self.sonOlay[1])
                self.kalBekle = False
                self.planla()
            elif simdi - self.kalZaman > 10:
                yaz("HATA", "pencere imleci almadi")
                QApplication.quit()
            return
        if self.degisti:
            self.kaydet()
            self.degisti = False
        if self.tuval == self.hedef:
            self.tamam = self.tamam or simdi
            if simdi - self.tamam > 2.5:
                self.kaydet()
                QApplication.quit()

    def norm(self, lx, ly):
        return (self.orijin[0] + lx) / self.ekran[0], (self.orijin[1] + ly) / self.ekran[1]

    def planla(self):
        for i in range(len(self.renkler)):
            r = self.swatch(i)
            x, y = self.norm(r.center().x(), r.center().y())
            yaz("RENK", i, f"{x:.5f}", f"{y:.5f}")
            for j in range(N):
                kosu, a = [], 0
                while a < N:
                    if self.hedef[j * N + a] != i:
                        a += 1
                        continue
                    b = a
                    while b + 1 < N and self.hedef[j * N + b + 1] == i:
                        b += 1
                    kosu.append((a, b))
                    a = b + 1
                if j % 2:                    # serpantin: tek satırlar sağdan sola (kısa yol)
                    kosu = [(b, a) for a, b in reversed(kosu)]
                for a, b in kosu:
                    x0, y0 = self.norm(CX0 + (a + .5) * H, CY0 + (j + .5) * H)
                    x1, y1 = self.norm(CX0 + (b + .5) * H, CY0 + (j + .5) * H)
                    yaz("CIZGI", i, f"{x0:.5f}", f"{y0:.5f}", f"{x1:.5f}", f"{y1:.5f}", abs(b - a) + 1)
        yaz("SON")

    # ---- fare ----
    def mouseMoveEvent(self, e):
        p = e.position()
        self.sonOlay = (p.x(), p.y(), time.time())
        if self.basili:
            self.boya(self.son, (p.x(), p.y()))
            self.son = (p.x(), p.y())

    def mousePressEvent(self, e):
        p = e.position()
        for i in range(len(self.renkler)):
            if self.swatch(i).contains(p):
                self.renk = i
                self.update()
                return
        self.basili, self.son = True, (p.x(), p.y())
        self.boya(self.son, self.son)

    def mouseReleaseEvent(self, e):
        self.basili = False

    def boya(self, a, b):
        if self.renk is None:
            return
        n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 4) + 1
        for t in range(n + 1):
            c = self.hucre(a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n)
            if c and self.tuval[c[1] * N + c[0]] != self.renk:
                self.tuval[c[1] * N + c[0]] = self.renk
                self.degisti = True
        self.update()

    def kaydet(self):
        im = QImage(N, N, QImage.Format.Format_RGB32)
        for j in range(N):
            for i in range(N):
                k = self.tuval[j * N + i]
                im.setPixelColor(i, j, self.renkler[k] if k >= 0 else QColor("white"))
        im.scaled(N * 8, N * 8, Qt.AspectRatioMode.IgnoreAspectRatio,
                  Qt.TransformationMode.FastTransformation).save(self.dosya)
        yaz("KAYIT", self.dosya)

    # ---- çizim ----
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#2b2b36"))
        p.fillRect(0, 0, PW, 40, QColor("#FF6B35"))
        p.setPen(QColor("#1b1b24"))
        p.setFont(QFont("Sans", 12, QFont.Weight.Bold))
        p.drawText(16, 27, f"Bubble Çizim  —  {self.konu}")
        p.setPen(QColor("#bbbbc8"))
        p.setFont(QFont("Sans", 9))
        p.drawText(20, 62, "Renkler")
        for i, c in enumerate(self.renkler):
            r = self.swatch(i)
            p.fillRect(r, c)
            p.setPen(QPen(QColor("#ffffff") if i == self.renk else QColor("#55556a"), 3 if i == self.renk else 1))
            p.drawRect(r)
        p.fillRect(QRectF(CX0, CY0, N * H, N * H), QColor("white"))
        p.setPen(Qt.PenStyle.NoPen)
        for j in range(N):
            for i in range(N):
                k = self.tuval[j * N + i]
                if k >= 0:
                    p.fillRect(QRectF(CX0 + i * H, CY0 + j * H, H, H), self.renkler[k])


def sayRun(hedef):
    return sum(1 + sum(1 for t in range(1, N) if hedef[j * N + t] != hedef[j * N + t - 1]) for j in range(N))


def main():
    app = QApplication(sys.argv)
    app.setDesktopFileName("bubblecizim")
    im, konu, ks = None, None, (12, 10, 8, 6)
    q, ad = random.choice(KONULAR)
    try:
        im, konu = indir(q), ad
    except Exception:
        im = None
    if im is None:
        konu = random.choice(["Bubble", "kalp", "ev", "güneş"])
        im, ks = ornek(konu), (8,)
    for K in ks:                              # çok çizgi gerekiyorsa renk sayısını düşür (süre)
        renkler, hedef = hazirla(im, K)
        if sayRun(hedef) <= 650:
            break
    pencere = Cizim(konu, renkler, hedef)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

"""Klonlarla kovalamaca + labirent.
  python3 oyun.py sen                          -> sen oynarsın (fare = kaçan), ESC çıkar
  python3 oyun.py bubble [saniye] [x] [y]      -> Bubble gerçek fareyi sürerek kaçar
Stdout: 'P x y' (fare konumu 0..1), 'SKOR ...' (bitince)."""
import math, os, random, sys, time
from collections import deque
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF
from PyQt6.QtGui import QPainter, QColor, QPixmap, QPen, QLinearGradient
from PyQt6.QtWidgets import QApplication, QWidget

YONLER = [(1, 0), (-1, 0), (0, 1), (0, -1)]
# (isim, renk, kişilik, hız hücre/sn). Kendi klon sisteminden liste verilecekse burası değişir.
KLONLAR = [("Mavi", "#4aa3ff", "kovalayan", 3.2), ("Pembe", "#ff5fa8", "pusucu", 3.0),
           ("Yesil", "#5be38c", "gezgin", 2.7), ("Mor", "#b48cff", "cekingen", 2.9)]
OYUNCU_HIZ = 4.6
FARE_HIZ = 5.6


class Labirent:
    def __init__(self, k, s):
        self.k, self.s = k, s
        self.acik = {(x, y): set() for x in range(k) for y in range(s)}
        self.onbellek = {}
        gez, yigin = {(0, 0)}, [(0, 0)]
        while yigin:
            x, y = yigin[-1]
            ad = [(x + dx, y + dy) for dx, dy in YONLER
                  if 0 <= x + dx < k and 0 <= y + dy < s and (x + dx, y + dy) not in gez]
            if ad:
                n = random.choice(ad)
                self.acik[(x, y)].add(n)
                self.acik[n].add((x, y))
                gez.add(n)
                yigin.append(n)
            else:
                yigin.pop()
        for _ in range(k * s // 6):          # örgü: çıkmaz sokakları azalt
            x, y = random.randrange(k), random.randrange(s)
            dx, dy = random.choice(YONLER)
            n = (x + dx, y + dy)
            if n in self.acik:
                self.acik[(x, y)].add(n)
                self.acik[n].add((x, y))

    def bfs(self, bas):
        if bas in self.onbellek:
            return self.onbellek[bas]
        d, q = {bas: 0}, deque([bas])
        while q:
            c = q.popleft()
            for n in self.acik[c]:
                if n not in d:
                    d[n] = d[c] + 1
                    q.append(n)
        self.onbellek[bas] = d
        return d

    def sonraki(self, c, hedef):
        if c == hedef:
            return None
        d = self.bfs(hedef)
        en = min(self.acik[c], key=lambda n: d[n] + random.random() * 0.1)
        return en if d[en] < d[c] else None


class Varlik:
    def __init__(self, hucre, hiz, renk, tip=None, kose=None):
        self.hucre, self.hiz, self.renk, self.tip, self.kose = hucre, hiz, renk, tip, kose
        self.x, self.y = hucre[0] + .5, hucre[1] + .5
        self.sonraki, self.yon, self.onceki = None, (0, 0), None

    def adim(self, dt, nereye):
        kalan = self.hiz * dt
        for _ in range(6):
            if kalan <= 1e-6:
                break
            if self.sonraki is None:
                self.sonraki = nereye(self.hucre)
                if self.sonraki is None:
                    return
                self.yon = (self.sonraki[0] - self.hucre[0], self.sonraki[1] - self.hucre[1])
            hx, hy = self.sonraki[0] + .5, self.sonraki[1] + .5
            dx, dy = hx - self.x, hy - self.y
            d = math.hypot(dx, dy)
            if d <= kalan:
                self.x, self.y, self.hucre, self.sonraki = hx, hy, self.sonraki, None
                kalan -= d
            else:
                self.x += dx / d * kalan
                self.y += dy / d * kalan
                kalan = 0


class Oyun(QWidget):
    DERIN = 6
    def __init__(self, mod="sen", sure=60, bas=None, suruc=None):
        super().__init__()
        self.mod = mod
        self.suruc = suruc
        self.setMouseTracking(True)
        g = QApplication.primaryScreen().geometry()
        self.setGeometry(g)
        W, H = g.width(), g.height()
        k = max(10, min(28, int(W / 72)))
        r = max(7, min(16, int(H / 72)))
        self.s = min(W / k, H / r)
        self.ox, self.oy = (W - k * self.s) / 2, (H - r * self.s) / 2
        self.lab = Labirent(k, r)
        self.k, self.r = k, r
        self.baslangic = (k // 2, r // 2)
        self.zemin = None
        self.dondur = 0
        self.yakalanma = 0
        self.t0 = time.time()
        self.bitis = self.t0 + sure if mod == "bubble" else None
        self.sonZeka = 0
        self.oncekiHucre = self.sonBase = None
        self.oranlar = []
        self.say = 0
        self.kur()
        mx, my = self.merkez(self.baslangic)
        if bas:
            mx, my = bas[0] * W, bas[1] * H
        self.fx, self.fy = mx, my
        self.imlec = (mx, my)
        self.hedefHucre = self.baslangic
        if mod == "bubble" and suruc is None:
            if os.name == "nt":
                from yokluk.surucu_win import Surucu
            else:
                from yokluk.surucu import Surucu
            self.suruc = Surucu()
        self.son = time.time()
        zm = QTimer(self)
        zm.timeout.connect(self.tick)
        zm.start(33)               # ~30 FPS
        self.showFullScreen()

    def kur(self):
        k, r = self.k, self.r
        self.oyuncu = Varlik(self.baslangic, OYUNCU_HIZ, "#FF6B35")
        koseler = [(0, 0), (k - 1, 0), (0, r - 1), (k - 1, r - 1)]
        self.klonlar = [Varlik(koseler[i % 4], h, renk, tip, koseler[(i + 2) % 4])
                        for i, (_, renk, tip, h) in enumerate(KLONLAR)]

    def merkez(self, c):
        return self.ox + (c[0] + .5) * self.s, self.oy + (c[1] + .5) * self.s

    def hucreOf(self, p):
        i = int((p[0] - self.ox) // self.s)
        j = int((p[1] - self.oy) // self.s)
        return (min(max(i, 0), self.k - 1), min(max(j, 0), self.r - 1))

    def mouseMoveEvent(self, e):
        if self.mod == "sen":
            self.imlec = (e.position().x(), e.position().y())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.bitir()

    def bitir(self):
        try:
            print(f"SKOR yakalanma={self.yakalanma} sure={int(time.time() - self.t0)}", flush=True)
        except Exception:
            pass
        QApplication.quit()

    # ---- zeka ----
    def klonKarar(self, k, c):
        o = self.oyuncu.hucre
        if k.tip == "gezgin":
            if self.lab.bfs(o).get(c, 99) <= 5:
                return self.lab.sonraki(c, o)
            ad = [n for n in self.lab.acik[c] if n != k.onceki] or list(self.lab.acik[c])
            k.onceki = c
            return random.choice(ad)
        if k.tip == "pusucu":
            yx, yy = self.oyuncu.yon
            hedef = (min(max(o[0] + yx * 3, 0), self.k - 1), min(max(o[1] + yy * 3, 0), self.r - 1))
        elif k.tip == "cekingen":
            hedef = o if self.lab.bfs(o)[c] > 6 else k.kose
        else:
            hedef = o
        return self.lab.sonraki(c, hedef)

    def ara(self, p, prev, kl, acc, d):
        """Oyuncu p'ye geldi (prev'den). Klonlar kovalayarak oynar; d adım daha ileri bakılır."""
        lab = self.lab
        yeni, nacc = [], []
        for c, r, a in zip(kl, self.oranlar, acc):
            eski, a = c, a + r
            while a >= 1:
                a -= 1
                if c != p:
                    dp = lab.bfs(p)
                    c = min(lab.acik[c], key=lambda x: dp[x])
            if c == p or eski == p or (eski == p and c == prev):
                return -1000 - d * 60                # erken yakalanma daha kötü
            yeni.append(c)
            nacc.append(a)
        if d == 0:
            return self.deger(p, yeni)
        adaylar = [n for n in lab.acik[p] if n != prev] or list(lab.acik[p])
        return max(self.ara(n, p, tuple(yeni), tuple(nacc), d - 1) for n in adaylar)

    def deger(self, p, kl):
        """Yaprak değeri: klonlardan önce varabildiğim hücre sayısı + uzaklık + çıkış sayısı."""
        dm = self.lab.bfs(p)
        kd = [(self.lab.bfs(c), r) for c, r in zip(kl, self.oranlar)]
        bolge = 0
        for c, d in dm.items():
            if d <= 10 and all(d < dk[c] / r - 0.2 for dk, r in kd):
                bolge += 1
        yakin = min(dk[p] / r for dk, r in kd)
        return bolge + min(yakin, 6) * 1.5 + len(self.lab.acik[p]) * 0.8

    def zeka(self):
        """Bubble'ın kaçışı: her komşu adım için ~6 adım ilerisini klon hareketleriyle oynar
        (çıkmaz sokak ve kıskaç tuzaklarını görür). İmleç hep bir sonraki komşu hücreye gider."""
        o = self.oyuncu
        base = o.sonraki or o.hucre
        if base != self.sonBase:
            self.oncekiHucre, self.sonBase = self.sonBase, base
        kl = tuple(k.sonraki or k.hucre for k in self.klonlar)
        self.oranlar = [k.hiz / OYUNCU_HIZ for k in self.klonlar]
        sonuc = []
        for n in self.lab.acik[base]:
            puan = self.ara(n, base, kl, tuple(0.0 for _ in kl), self.DERIN) + random.uniform(-1, 1)
            if n == self.oncekiHucre:
                puan -= 2                       # geri dönüp titremesin
            sonuc.append((puan, n))
        sonuc.sort(reverse=True)
        i = 1 if len(sonuc) > 1 and random.random() < 0.03 else 0   # ara sıra küçük hata
        self.hedefHucre = sonuc[i][1]

    def fareyiSur(self, dt):
        hx, hy = self.merkez(self.hedefHucre)
        dx, dy = hx - self.fx, hy - self.fy
        d = math.hypot(dx, dy)
        if d > 1:
            m = min(FARE_HIZ * self.s * dt, d)
            self.fx += dx / d * m + random.uniform(-.6, .6)
            self.fy += dy / d * m + random.uniform(-.6, .6)
        self.imlec = (self.fx, self.fy)
        nx, ny = self.fx / self.width(), self.fy / self.height()
        self.suruc._git(nx, ny)
        self.say += 1
        if self.say % 2 == 0:
            try:
                print(f"P {nx:.4f} {ny:.4f}", flush=True)
            except (BrokenPipeError, OSError):
                QApplication.quit()

    def tick(self):
        simdi = time.time()
        dt = min(simdi - self.son, 0.1)
        self.son = simdi
        if self.bitis and simdi > self.bitis:
            self.bitir()
            return
        if simdi < self.dondur:
            self.update()
            return
        if self.mod == "bubble":
            if simdi >= self.sonZeka:
                self.zeka()
                self.sonZeka = simdi + 0.15
            self.fareyiSur(dt)
        hedef = self.hucreOf(self.imlec)
        self.oyuncu.adim(dt, lambda c: self.lab.sonraki(c, hedef))
        for k in self.klonlar:
            k.adim(dt, lambda c, k=k: self.klonKarar(k, c))
        for k in self.klonlar:
            if math.hypot(k.x - self.oyuncu.x, k.y - self.oyuncu.y) < 0.55:
                self.yakalanma += 1
                self.dondur = simdi + 0.7
                self.kur()
                self.hedefHucre = self.baslangic
                self.oncekiHucre = self.sonBase = None
                break
        self.update()

    # ---- çizim ----
    def zeminCiz(self):
        pm = QPixmap(self.size())
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#0d0b14"))
        g.setColorAt(1, QColor("#1a1020"))
        p.fillRect(self.rect(), g)
        s = self.s
        for glow, kal, al in ((QColor(255, 110, 0, 40), 8, 1), (QColor(255, 140, 40, 230), 2.5, 1)):
            p.setPen(QPen(glow, kal, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for (x, y), kom in self.lab.acik.items():
                X, Y = self.ox + x * s, self.oy + y * s
                if (x + 1, y) not in kom:
                    p.drawLine(QPointF(X + s, Y), QPointF(X + s, Y + s))
                if (x, y + 1) not in kom:
                    p.drawLine(QPointF(X, Y + s), QPointF(X + s, Y + s))
            R = QRectF(self.ox, self.oy, self.k * s, self.r * s)
            p.drawRect(R)
        p.end()
        return pm

    def blob(self, p, v, r, bak):
        cx, cy = self.ox + v.x * self.s, self.oy + v.y * self.s
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawEllipse(QPointF(cx, cy + r * 0.9), r * 0.8, r * 0.2)
        g = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        g.setColorAt(0, QColor(v.renk).lighter(125))
        g.setColorAt(1, QColor(v.renk).darker(125))
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(QColor(21, 21, 28))
        for sx in (-1, 1):
            ex = cx + sx * r * 0.34 + bak[0] * r * 0.12
            ey = cy - r * 0.05 + bak[1] * r * 0.12
            p.drawRoundedRect(QRectF(ex - r * 0.14, ey - r * 0.26, r * 0.28, r * 0.52), r * 0.14, r * 0.14)

    def paintEvent(self, _):
        if self.zemin is None or self.zemin.size() != self.size():
            self.zemin = self.zeminCiz()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self.zemin)
        for k in self.klonlar:
            self.blob(p, k, self.s * 0.28, k.yon)
        self.blob(p, self.oyuncu, self.s * 0.34, self.oyuncu.yon)
        p.setPen(QColor(255, 255, 255, 110))
        p.drawText(16, 24, f"Yakalanma: {self.yakalanma}   |   {int(time.time() - self.t0)} sn   |   ESC çık")
        if time.time() < self.dondur:
            p.fillRect(self.rect(), QColor(255, 40, 20, 70))


def main():
    mod = sys.argv[1] if len(sys.argv) > 1 else "sen"
    sure = float(sys.argv[2]) if mod == "bubble" and len(sys.argv) > 2 else 60
    bas = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) > 4 else None
    app = QApplication(sys.argv)
    o = Oyun(mod, sure, bas)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

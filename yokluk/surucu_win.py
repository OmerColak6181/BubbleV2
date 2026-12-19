"""Windows sürücüsü: SendInput ile gerçek fare/klavye (surucu.py'nin Windows karşılığı).
Aynı arayüz: isinla, dogru, bas, birak, tikla, yaz, _git, x, y, konumCb, kapat.
Yazı Unicode olarak gönderilir, klavye düzeninden bağımsız (Türkçe karakterler sorunsuz).
Bubble'ın olayları IMZA ile işaretlenir; izleyici_win bunları 'gerçek girdi' saymaz."""
import ctypes
import math
import random
import time
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
IMZA = 0x42554242

MOVE, LEFTDOWN, LEFTUP, RIGHTDOWN, RIGHTUP, ABSOLUTE = 0x1, 0x2, 0x4, 0x8, 0x10, 0x8000
KEYUP, UNICODE = 0x2, 0x4
VK_BACK, VK_TAB, VK_RETURN, VK_ESCAPE, VK_CONTROL = 0x08, 0x09, 0x0D, 0x1B, 0x11
MAXV = 65535


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT


def _gonder(giris):
    user32.SendInput(1, ctypes.byref(giris), ctypes.sizeof(INPUT))


def _fare(bayrak, dx=0, dy=0):
    i = INPUT(type=0)
    i.u.mi = MOUSEINPUT(dx, dy, 0, bayrak, 0, IMZA)
    _gonder(i)


def _klavye(vk=0, scan=0, bayrak=0):
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(vk, scan, bayrak, 0, IMZA)
    _gonder(i)


class Surucu:
    def __init__(self):
        self.x = self.y = None
        self.konumCb = None

    def kapat(self):
        pass

    # ---- fare ----
    def _git(self, x, y):
        self.x, self.y = x, y
        if self.konumCb:
            self.konumCb(x, y)
        _fare(MOVE | ABSOLUTE, int(min(max(x, 0), 1) * MAXV), int(min(max(y, 0), 1) * MAXV))

    def isinla(self, x, y, sure=None, dur=None):
        if self.x is None:
            self._git(x, y)
            return True
        x0, y0 = self.x, self.y
        dx, dy = x - x0, y - y0
        sure = sure or (0.25 + math.hypot(dx, dy) * 1.2) * random.uniform(0.8, 1.3)
        adim = max(8, int(sure * 100))
        nx, ny = -dy, dx
        s1, s2 = random.uniform(-0.2, 0.2), random.uniform(-0.2, 0.2)
        c1 = (x0 + dx * 0.3 + nx * s1, y0 + dy * 0.3 + ny * s1)
        c2 = (x0 + dx * 0.7 + nx * s2, y0 + dy * 0.7 + ny * s2)
        for i in range(1, adim + 1):
            if dur is not None and dur.is_set():
                return False
            t = i / adim
            k = t * t * (3 - 2 * t)
            a, b, c, d = (1 - k) ** 3, 3 * (1 - k) ** 2 * k, 3 * (1 - k) * k * k, k ** 3
            bx = a * x0 + b * c1[0] + c * c2[0] + d * x
            by = a * y0 + b * c1[1] + c * c2[1] + d * y
            j = random.uniform(-0.0005, 0.0005)
            self._git(bx + j, by + j)
            time.sleep(sure / adim)
        return True

    def dogru(self, x, y, sure, dur=None):
        if self.x is None:
            self._git(x, y)
            return True
        x0, y0 = self.x, self.y
        adim = max(4, int(sure * 100))
        for i in range(1, adim + 1):
            if dur is not None and dur.is_set():
                return False
            t = i / adim
            k = t * t * (3 - 2 * t)
            self._git(x0 + (x - x0) * k + random.uniform(-.0002, .0002),
                      y0 + (y - y0) * k + random.uniform(-.0002, .0002))
            time.sleep(sure / adim)
        return True

    def bas(self):
        _fare(LEFTDOWN)

    def birak(self):
        _fare(LEFTUP)

    def tikla(self, sag=False):
        time.sleep(random.uniform(0.08, 0.25))
        _fare(RIGHTDOWN if sag else LEFTDOWN)
        time.sleep(random.uniform(0.05, 0.12))
        _fare(RIGHTUP if sag else LEFTUP)

    # ---- klavye ----
    def tus(self, vk, mod=0):
        """Windows sanal tuş kodu (VK_*). mod: örn. VK_CONTROL."""
        if mod:
            _klavye(mod)
            time.sleep(0.02)
        _klavye(vk)
        time.sleep(random.uniform(0.02, 0.06))
        _klavye(vk, bayrak=KEYUP)
        if mod:
            _klavye(mod, bayrak=KEYUP)

    def _harf(self, ch):
        if ch == "\n":
            self.tus(VK_RETURN)
            return
        for b in (UNICODE, UNICODE | KEYUP):
            _klavye(0, ord(ch), b)
            time.sleep(0.01)

    def yaz(self, metin, dur=None, hiz=1.0, hata=0.02):
        for ch in metin:
            if dur is not None and dur.is_set():
                return False
            if ord(ch) > 0xFFFF:
                continue
            if ch.isalpha() and ch.isascii() and random.random() < hata:
                self._harf(random.choice("asdfghjklqwertyuop"))
                time.sleep(random.uniform(0.15, 0.4))
                self.tus(VK_BACK)
                time.sleep(random.uniform(0.1, 0.25))
            self._harf(ch)
            time.sleep(random.lognormvariate(math.log(0.09), 0.4) / hiz)
            if ch in " .,\n" and random.random() < 0.15:
                time.sleep(random.uniform(0.3, 1.2))
        return True


if __name__ == "__main__":
    print("8 sn içinde Not Defteri aç ve içine tıkla.")
    time.sleep(8)
    s = Surucu()
    for x, y in [(.5, .5), (.1, .1), (.9, .1), (.9, .9), (.1, .9), (.5, .5)]:
        s.isinla(x, y)
        time.sleep(0.4)
    s.yaz("Merhaba! ığüşöç IĞÜŞÖÇ İ @ € 123 ?*-_:;., \"tırnak\" (parantez)\n")
    print("Bitti. Fare köşelere gitti mi, yazı doğru çıktı mı?")

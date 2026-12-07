"""uinput ile sanal fare (mutlak konum, 0..1 normalize) ve Türkçe Q klavye.
Klavye KDE'de Türkçe Q düzeniyle çalışır varsayar (fiziksel tuş kodu gönderir)."""
import math, random, time
from evdev import UInput, AbsInfo, ecodes as e

SANAL = "bubble-sanal"
MAXV = 32767
SHIFT, ALTGR = e.KEY_LEFTSHIFT, e.KEY_RIGHTALT


def tabloYap():
    t = {}
    for h in "abcdefghjklmnopqrstuvwxyz":      # 'i' hariç: Türkçe Q'da ayrı tuşta
        k = getattr(e, "KEY_" + h.upper())
        t[h] = (k, 0)
        t[h.upper()] = (k, SHIFT)
    ozel = {"ı": ("I", "I"), "i": ("APOSTROPHE", "İ"), "ğ": ("LEFTBRACE", "Ğ"),
            "ü": ("RIGHTBRACE", "Ü"), "ş": ("SEMICOLON", "Ş"),
            "ö": ("COMMA", "Ö"), "ç": ("DOT", "Ç")}
    for kucuk, (tus, buyuk) in ozel.items():
        k = getattr(e, "KEY_" + tus)
        t[kucuk] = (k, 0)
        t[buyuk] = (k, SHIFT)
    for i, r in enumerate("1234567890"):
        t[r] = (getattr(e, "KEY_" + r), 0)
    for r, s in zip("1234567890", "!'^+%&/()="):
        t[s] = (getattr(e, "KEY_" + r), SHIFT)
    t.update({
        ".": (e.KEY_SLASH, 0), ":": (e.KEY_SLASH, SHIFT),
        ",": (e.KEY_BACKSLASH, 0), ";": (e.KEY_BACKSLASH, SHIFT),
        "-": (e.KEY_EQUAL, 0), "_": (e.KEY_EQUAL, SHIFT),
        "*": (e.KEY_MINUS, 0), "?": (e.KEY_MINUS, SHIFT),
        '"': (e.KEY_GRAVE, 0), " ": (e.KEY_SPACE, 0),
        "\n": (e.KEY_ENTER, 0), "@": (e.KEY_Q, ALTGR), "€": (e.KEY_E, ALTGR),
    })
    return t


TABLO = tabloYap()
TUSLAR = sorted({k for k, _ in TABLO.values()} | {SHIFT, ALTGR, e.KEY_BACKSPACE,
                                                  e.KEY_TAB, e.KEY_LEFTCTRL})


class Surucu:
    def __init__(self):
        mutlak = AbsInfo(0, 0, MAXV, 0, 0, 0)
        self.fare = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT],
                            e.EV_ABS: [(e.ABS_X, mutlak), (e.ABS_Y, mutlak)]},
                           name=SANAL)
        self.klavye = UInput({e.EV_KEY: TUSLAR}, name=SANAL + "-klavye")
        self.x = self.y = None
        self.konumCb = None
        time.sleep(0.6)  # compositor cihazları tanısın

    def kapat(self):
        self.fare.close()
        self.klavye.close()

    # ---- fare ----
    def _git(self, x, y):
        self.x, self.y = x, y
        if self.konumCb:
            self.konumCb(x, y)
        self.fare.write(e.EV_ABS, e.ABS_X, int(min(max(x, 0), 1) * MAXV))
        self.fare.write(e.EV_ABS, e.ABS_Y, int(min(max(y, 0), 1) * MAXV))
        self.fare.syn()

    def isinla(self, x, y, sure=None, dur=None):
        """(x,y) 0..1 ekran oranı. Eğri yol, yumuşak hızlanma/yavaşlama, hafif titreme."""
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

    def bas(self):
        self.fare.write(e.EV_KEY, e.BTN_LEFT, 1)
        self.fare.syn()

    def birak(self):
        self.fare.write(e.EV_KEY, e.BTN_LEFT, 0)
        self.fare.syn()

    def dogru(self, x, y, sure, dur=None):
        """Düz çizgide süzülme (çizim sürüklemeleri için)."""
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

    def tikla(self, sag=False):
        b = e.BTN_RIGHT if sag else e.BTN_LEFT
        time.sleep(random.uniform(0.08, 0.25))
        self.fare.write(e.EV_KEY, b, 1)
        self.fare.syn()
        time.sleep(random.uniform(0.05, 0.12))
        self.fare.write(e.EV_KEY, b, 0)
        self.fare.syn()

    # ---- klavye ----
    def tus(self, kod, mod=0):
        if mod:
            self.klavye.write(e.EV_KEY, mod, 1)
            self.klavye.syn()
            time.sleep(0.02)
        self.klavye.write(e.EV_KEY, kod, 1)
        self.klavye.syn()
        time.sleep(random.uniform(0.02, 0.06))
        self.klavye.write(e.EV_KEY, kod, 0)
        self.klavye.syn()
        if mod:
            self.klavye.write(e.EV_KEY, mod, 0)
            self.klavye.syn()

    def yaz(self, metin, dur=None, hiz=1.0, hata=0.02):
        for ch in metin:
            if dur is not None and dur.is_set():
                return False
            if ch not in TABLO:
                continue
            if ch.isalpha() and random.random() < hata:
                self.tus(*TABLO[random.choice("asdfghjklqwertyuop")])
                time.sleep(random.uniform(0.15, 0.4))
                self.tus(e.KEY_BACKSPACE)
                time.sleep(random.uniform(0.1, 0.25))
            self.tus(*TABLO[ch])
            time.sleep(random.lognormvariate(math.log(0.09), 0.4) / hiz)
            if ch in " .,\n" and random.random() < 0.15:
                time.sleep(random.uniform(0.3, 1.2))
        return True


if __name__ == "__main__":
    print("Test: 8 sn içinde Kate'de boş bir belge aç ve imleci içine tıkla (odakta kalsın).")
    time.sleep(8)
    s = Surucu()
    for x, y in [(.5, .5), (.1, .1), (.9, .1), (.9, .9), (.1, .9), (.5, .5)]:
        s.isinla(x, y)
        time.sleep(0.4)
    s.yaz("Merhaba! ığüşöç IĞÜŞÖÇ İ @ € 123 ?*-_:;., \"tırnak\" (parantez)\n")
    print("Bitti. Fare köşelere gitti mi, yazı doğru çıktı mı? Bana söyle.")
    s.kapat()

"""Gerçek fare/klavye girdisini evdev ile salt-okunur dinler.
Bubble'ın kendi sanal cihazları (isim 'bubble-sanal...') dışlanır."""
import select, threading, time
from evdev import InputDevice, list_devices, ecodes as e

SANAL = "bubble-sanal"


def uygunMu(d):
    if d.name.startswith(SANAL):
        return False
    c = d.capabilities()
    tuslar = c.get(e.EV_KEY, [])
    if e.KEY_A in tuslar:
        return True
    if e.EV_REL in c and e.REL_X in c[e.EV_REL]:
        return True
    if e.EV_ABS in c and e.BTN_TOUCH in tuslar:
        return True
    return False


class Izleyici:
    def __init__(self, gelenCb=None, esik=8):
        self.gelenCb = gelenCb
        self.esik = esik            # bu kadar fare birimi oynamadan "geldi" sayılmaz
        self.sonOlay = time.time()
        self.silahli = False        # True iken gerçek girdi gelenCb'yi tetikler
        self.izinHatasi = False
        self._hareket = 0
        self._hareketZaman = 0
        self._dur = threading.Event()
        self._cihaz = {}

    def baslat(self):
        self._tara()
        threading.Thread(target=self._dongu, daemon=True).start()

    def durdur(self):
        self._dur.set()

    def bosta(self):
        return time.time() - self.sonOlay

    def _tara(self):
        mevcut = set(list_devices())
        for yol in list(self._cihaz):
            if yol not in mevcut:
                try:
                    self._cihaz.pop(yol).close()
                except Exception:
                    pass
        for yol in mevcut - set(self._cihaz):
            try:
                d = InputDevice(yol)
            except PermissionError:
                self.izinHatasi = True
                continue
            except Exception:
                continue
            if uygunMu(d):
                self._cihaz[yol] = d
            else:
                d.close()

    def _dongu(self):
        sonTarama = time.time()
        while not self._dur.is_set():
            if time.time() - sonTarama > 10:
                self._tara()
                sonTarama = time.time()
            if not self._cihaz:
                time.sleep(1)
                continue
            fdler = {d.fd: (y, d) for y, d in self._cihaz.items()}
            try:
                hazir, _, _ = select.select(list(fdler), [], [], 1.0)
            except (OSError, ValueError):
                self._tara()
                continue
            for fd in hazir:
                y, d = fdler[fd]
                try:
                    for ev in d.read():
                        self._isle(ev)
                except OSError:
                    self._cihaz.pop(y, None)

    def _isle(self, ev):
        simdi = time.time()
        gercek = False
        if ev.type == e.EV_KEY:
            self.sonOlay = simdi
            gercek = ev.value == 1
        elif ev.type == e.EV_REL and ev.code in (e.REL_X, e.REL_Y):
            self.sonOlay = simdi
            if simdi - self._hareketZaman > 0.5:
                self._hareket = 0
            self._hareketZaman = simdi
            self._hareket += abs(ev.value)
            gercek = self._hareket >= self.esik
        if gercek and self.silahli and self.gelenCb:
            self.gelenCb()

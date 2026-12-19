"""Windows: gerçek fare/klavye girdisini düşük seviye kancalarla (WH_MOUSE_LL/WH_KEYBOARD_LL) izler.
Bubble'ın kendi SendInput olayları (dwExtraInfo == IMZA) yok sayılır. izleyici.py ile aynı arayüz."""
import ctypes
import threading
import time
from ctypes import wintypes as wt

from yokluk.surucu_win import IMZA

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WH_KEYBOARD_LL, WH_MOUSE_LL, WM_QUIT = 13, 14, 0x12
WM_KEYDOWN, WM_SYSKEYDOWN = 0x100, 0x104
WM_MOUSEMOVE = 0x200
TIKLAMALAR = {0x201, 0x204, 0x207, 0x20A}   # sol/sağ/orta tuş, tekerlek


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE


class Izleyici:
    def __init__(self, gelenCb=None, esik=8):
        self.gelenCb = gelenCb
        self.esik = esik
        self.sonOlay = time.time()
        self.silahli = False
        self.izinHatasi = False
        self._hareket = 0
        self._hareketZaman = 0
        self._son = None
        self._dur = threading.Event()
        self._cihaz = {}
        self._tid = None

    def baslat(self):
        hazir = threading.Event()
        threading.Thread(target=self._dongu, args=(hazir,), daemon=True).start()
        hazir.wait(3)

    def durdur(self):
        self._dur.set()
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def bosta(self):
        return time.time() - self.sonOlay

    def _dongu(self, hazir):
        self._tid = kernel32.GetCurrentThreadId()
        self._fareProc = HOOKPROC(self._fare)
        self._klavyeProc = HOOKPROC(self._klavye)
        hm = kernel32.GetModuleHandleW(None)
        h1 = user32.SetWindowsHookExW(WH_MOUSE_LL, self._fareProc, hm, 0)
        h2 = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._klavyeProc, hm, 0)
        if h1 and h2:
            self._cihaz = {"fare": h1, "klavye": h2}
        else:
            self.izinHatasi = True
        hazir.set()
        msg = wt.MSG()
        while not self._dur.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for h in (h1, h2):
            if h:
                user32.UnhookWindowsHookEx(h)
        self._cihaz = {}

    def _fare(self, n, w, l):
        try:
            if n >= 0:
                s = ctypes.cast(l, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if s.dwExtraInfo != IMZA:
                    self._fareOlay(w, s.pt.x, s.pt.y)
        except Exception:
            pass
        return user32.CallNextHookEx(None, n, w, l)

    def _klavye(self, n, w, l):
        try:
            if n >= 0:
                s = ctypes.cast(l, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if s.dwExtraInfo != IMZA:
                    self.sonOlay = time.time()
                    if w in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        self._tetikle(True)
        except Exception:
            pass
        return user32.CallNextHookEx(None, n, w, l)

    def _fareOlay(self, w, x, y):
        simdi = time.time()
        gercek = False
        if w == WM_MOUSEMOVE:
            if self._son is not None:
                d = abs(x - self._son[0]) + abs(y - self._son[1])
                if d:
                    self.sonOlay = simdi
                    if simdi - self._hareketZaman > 0.5:
                        self._hareket = 0
                    self._hareketZaman = simdi
                    self._hareket += d
                    gercek = self._hareket >= self.esik
            self._son = (x, y)
        elif w in TIKLAMALAR:
            self.sonOlay = simdi
            gercek = True
        self._tetikle(gercek)

    def _tetikle(self, gercek):
        if gercek and self.silahli and self.gelenCb:
            self.gelenCb()

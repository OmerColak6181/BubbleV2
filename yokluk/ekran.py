"""Yokluk modunda ekran kilidi/uyku engelleme.
Önce kde-inhibit (ayrı süreç, her thread'den güvenli), yoksa D-Bus (QtDBus)."""
import os, shutil, signal, subprocess

HEDEFLER = [
    ("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver"),
    ("org.freedesktop.PowerManagement.Inhibit", "/org/freedesktop/PowerManagement/Inhibit",
     "org.freedesktop.PowerManagement.Inhibit"),
]


class EkranKilidiEngel:
    def __init__(self):
        self.cerezler = []
        self.p = None

    def ac(self):
        if os.name == "nt":
            from cekirdek import platform_uyum
            return platform_uyum.uyku_engel_ac()
        yol = shutil.which("kde-inhibit")
        if yol:
            try:
                self.p = subprocess.Popen([yol, "--power", "--screenSaver", "sleep", "infinity"],
                                          start_new_session=True,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return 1
            except Exception:
                self.p = None
        return self._dbus()

    def _dbus(self):
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface
        bus = QDBusConnection.sessionBus()
        for ad, yol, arayuz in HEDEFLER:
            i = QDBusInterface(ad, yol, arayuz, bus)
            if not i.isValid():
                continue
            a = i.call("Inhibit", "Bubble", "Yokluk modu").arguments()
            if a:
                self.cerezler.append((i, a[0]))
        return len(self.cerezler)

    def kapat(self):
        if os.name == "nt":
            from cekirdek import platform_uyum
            platform_uyum.uyku_engel_kapat()
            return
        if self.p:
            try:
                os.killpg(self.p.pid, signal.SIGTERM)
            except Exception:
                pass
            self.p = None
        for i, c in self.cerezler:
            i.call("UnInhibit", c)
        self.cerezler = []

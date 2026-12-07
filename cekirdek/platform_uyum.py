"""cekirdek/platform_uyum.py
Windows/Linux farklarını tek yerde toplar: bildirim, ekran kilidi, ses, parlaklık,
uyku engeli, otomatik başlatma. Linux'ta eski davranış aynen korunur."""
import os
import subprocess
import sys
import threading
from pathlib import Path

WINDOWS = os.name == "nt"
_GIZLI = {"creationflags": 0x08000000} if WINDOWS else {}      # CREATE_NO_WINDOW
_NULL = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _ps(script: str, env_ek: dict = None, bekle: bool = False, zaman_asimi: int = 10):
    env = dict(os.environ)
    env.update(env_ek or {})
    argv = ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script]
    if bekle:
        return subprocess.run(argv, capture_output=True, text=True, timeout=zaman_asimi, env=env, **_GIZLI)
    return subprocess.Popen(argv, env=env, **_NULL, **_GIZLI)


# ---------------------------------------------------------------- bildirim
def bildirim(metin: str, baslik: str = "Bubble") -> None:
    try:
        if WINDOWS:
            _ps("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing;"
                "$n=New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
                "$n.ShowBalloonTip(5000,$env:BUBBLE_B,$env:BUBBLE_M,[System.Windows.Forms.ToolTipIcon]::None);"
                "Start-Sleep 6;$n.Dispose()",
                {"BUBBLE_B": baslik, "BUBBLE_M": str(metin)})
        else:
            subprocess.Popen(["notify-send", baslik, str(metin)], **_NULL)
    except Exception:
        pass


# ---------------------------------------------------------------- ekran kilidi
def os_kilitle() -> None:
    try:
        if WINDOWS:
            import ctypes
            ctypes.windll.user32.LockWorkStation()
        else:
            subprocess.Popen(["loginctl", "lock-session"])
    except Exception:
        pass


def kilitli_mi():
    """Windows'ta ekran kilitliyse True, değilse False (kilit ekranı ayrı masaüstünde çalışır)."""
    if not WINDOWS:
        return None
    try:
        import ctypes
        u = ctypes.windll.user32
        u.OpenInputDesktop.restype = ctypes.c_void_p
        u.OpenInputDesktop.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
        u.SwitchDesktop.argtypes = [ctypes.c_void_p]
        u.CloseDesktop.argtypes = [ctypes.c_void_p]
        h = u.OpenInputDesktop(0, False, 0x0100)         # DESKTOP_SWITCHDESKTOP
        if not h:
            return True
        ok = u.SwitchDesktop(h)
        u.CloseDesktop(h)
        return not bool(ok)
    except Exception:
        return None


# ---------------------------------------------------------------- ses / parlaklık
def ses_degistir(yuzde: int) -> str:
    """Windows: medya tuşu basar (her basış ~%2). Seviye okunamaz."""
    import ctypes
    tus = 0xAF if yuzde > 0 else 0xAE                    # VK_VOLUME_UP / DOWN
    for _ in range(max(1, round(abs(yuzde) / 2))):
        ctypes.windll.user32.keybd_event(tus, 0, 0, 0)
        ctypes.windll.user32.keybd_event(tus, 0, 2, 0)
    return "🔊 Ses " + ("yükseldi" if yuzde > 0 else "azaldı")


def parlaklik_degistir(yuzde: int) -> str:
    """Windows: dizüstü iç ekran (WMI). Harici monitörde çalışmaz."""
    try:
        r = _ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | "
                "Select-Object -First 1).CurrentBrightness", bekle=True, zaman_asimi=8)
        simdi = int(r.stdout.strip().splitlines()[0])
    except Exception:
        return "Parlaklık bu ekranda ayarlanamıyor (harici monitör?)"
    yeni = max(1, min(100, simdi + yuzde))
    _ps("Invoke-CimMethod -InputObject (Get-CimInstance -Namespace root/WMI -ClassName "
        f"WmiMonitorBrightnessMethods) -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={yeni}}}",
        bekle=True, zaman_asimi=8)
    return f"🔆 Parlaklık {yeni}%"


# ---------------------------------------------------------------- uyku / ekran kilidi engeli
_engel = {"olay": None}


def uyku_engel_ac() -> int:
    if not WINDOWS:
        return 0
    if _engel["olay"] is not None:
        return 1
    olay = threading.Event()
    _engel["olay"] = olay

    def _is():
        import ctypes
        # ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED; thread bitene kadar geçerli
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)
        olay.wait()
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
    threading.Thread(target=_is, daemon=True).start()
    return 1


def uyku_engel_kapat() -> None:
    if _engel["olay"] is not None:
        _engel["olay"].set()
        _engel["olay"] = None


# ---------------------------------------------------------------- otomatik başlatma
def windows_otomatik_baslatma(proje_koku: Path, acik: bool) -> None:
    import winreg
    anahtar = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_SET_VALUE)
    try:
        if acik:
            py = Path(sys.executable)
            pyw = py.with_name("pythonw.exe")
            py = pyw if pyw.exists() else py
            winreg.SetValueEx(anahtar, "Bubble", 0, winreg.REG_SZ,
                              f'"{py}" "{Path(proje_koku) / "bubble_baslat.py"}"')
        else:
            try:
                winreg.DeleteValue(anahtar, "Bubble")
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(anahtar)

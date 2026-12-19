"""cekirdek/hata_log.py - Bubble'ın ortak hata/olay kaydı (not defteri gibi düz metin).
Yer: Belgeler/Bubble/loglar/hata.log  (1 MB dolunca hata.log.1'e döner)
Kullanım: from cekirdek import hata_log; hata_log.kaydet("kaynak", "mesaj")
          hata_log.istisna("kaynak", e)   # traceback ile
Hiçbir fonksiyon hata fırlatmaz."""
import ctypes
import json
import os
import subprocess
import time
import traceback
import uuid
from pathlib import Path

_GUID = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}
_ADLAR = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
          "pictures": "Pictures", "music": "Music", "videos": "Videos"}
_LIMIT = 1_000_000


def bilinen_klasor(ad: str) -> str:
    """Masaüstü/Belgeler/İndirilenler... gerçek yolu (OneDrive yönlendirmesini de bulur)."""
    ad = ad.lower().strip()
    if os.name == "nt" and ad in _GUID:
        try:
            class GUID(ctypes.Structure):
                _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort),
                            ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]
            u = uuid.UUID(_GUID[ad])
            g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                s = p.value
                ctypes.windll.ole32.CoTaskMemFree(p)
                if s:
                    return s
        except Exception:
            pass
    return str(Path.home() / _ADLAR.get(ad, ad.capitalize()))


def bubble_klasoru() -> Path:
    return Path(bilinen_klasor("documents")) / "Bubble"


def log_yolu() -> Path:
    return bubble_klasoru() / "loglar" / "hata.log"


def kaydet(kaynak: str, mesaj, seviye: str = "HATA") -> None:
    try:
        yol = log_yolu()
        yol.parent.mkdir(parents=True, exist_ok=True)
        if yol.exists() and yol.stat().st_size > _LIMIT:
            eski = yol.with_name("hata.log.1")
            if eski.exists():
                eski.unlink()
            yol.rename(eski)
        satir = str(mesaj).replace("\r", "").replace("\n", " | ")
        with open(yol, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{kaynak}] {seviye} {satir}\n")
    except Exception:
        pass


def istisna(kaynak: str, hata: BaseException) -> None:
    kaydet(kaynak, f"{type(hata).__name__}: {hata} || {traceback.format_exc()}")


def ac() -> bool:
    """Log dosyasını not defteriyle aç."""
    try:
        yol = log_yolu()
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.touch(exist_ok=True)
        if os.name == "nt":
            subprocess.Popen(["notepad.exe", str(yol)])
        else:
            subprocess.Popen(["xdg-open", str(yol)])
        return True
    except Exception:
        return False


# ---- küçük ayar dosyası (Belgeler/Bubble/ayarlar.json) ----
def _ayar_yolu() -> Path:
    return bubble_klasoru() / "ayarlar.json"


def ayar_oku() -> dict:
    try:
        with open(_ayar_yolu(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def ayar_yaz(anahtar: str, deger) -> None:
    try:
        a = ayar_oku()
        a[anahtar] = deger
        _ayar_yolu().parent.mkdir(parents=True, exist_ok=True)
        with open(_ayar_yolu(), "w", encoding="utf-8") as f:
            json.dump(a, f, ensure_ascii=False)
    except Exception as h:
        kaydet("hata_log", f"ayar yazılamadı: {h}")

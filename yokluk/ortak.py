"""Yokluk modu ile kilit sistemi (guvenlik/) arasındaki ortak yardımcılar. (Linux + Windows)
Kilit tarafı: from yokluk.ortak import yoklukAktifMi  (True ise o tur taramayı/kilidi ertele)
Windows notu: kilit AÇILAMAZ (Windows buna izin vermez), bu yüzden kilit döngüsü Windows'ta yok."""
import json, os, subprocess, time

DURUM = os.path.expanduser("~/bubble/yokluk/durum.json")


def durumYaz(durum, neden=None):
    """durum: yokluk | acma (Bubble kilidi açmak üzere) | uyanik. neden: bitişte 'gercek girdi' vb."""
    try:
        os.makedirs(os.path.dirname(DURUM), exist_ok=True)
        with open(DURUM, "w", encoding="utf-8") as f:
            json.dump({"durum": durum, "zaman": time.time(), "neden": neden}, f)
    except Exception:
        pass


def sonDurum():
    try:
        with open(DURUM, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def yoklukAktifMi(tazelik=15):
    """Yokluk modu çalışıyor (ya da kilidi açmak üzere) mi? Nabız `tazelik` sn'den eski olmamalı."""
    d = sonDurum()
    yas = time.time() - d.get("zaman", 0)
    return (d.get("durum") == "yokluk" and yas < tazelik) or (d.get("durum") == "acma" and yas < 30)


def _oturum():
    return os.environ.get("XDG_SESSION_ID") or "auto"


_onbellek = [0.0, False]


def _kilitliWin():
    """Kilit ekranında giriş masaüstü (secure desktop) açık olduğundan SwitchDesktop başarısız olur."""
    import ctypes
    u = ctypes.windll.user32
    h = u.OpenInputDesktop(0, False, 0x0100)   # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    try:
        return not u.SwitchDesktop(h)
    finally:
        u.CloseDesktop(h)


def kilitliMi():
    """Gerçek OS ekran kilidi aktif mi? 2 sn önbellekli."""
    if time.time() - _onbellek[0] < 2:
        return _onbellek[1]
    try:
        if os.name == "nt":
            _onbellek[1] = _kilitliWin()
        else:
            r = subprocess.run(["loginctl", "show-session", _oturum(), "-p", "LockedHint", "--value"],
                               capture_output=True, text=True, timeout=4)
            _onbellek[1] = r.stdout.strip() == "yes"
    except Exception:
        _onbellek[1] = False
    _onbellek[0] = time.time()
    return _onbellek[1]


def kilitle():
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.LockWorkStation()
    else:
        subprocess.run(["loginctl", "lock-session"], timeout=5)
    _onbellek[0] = 0


def kilidiAc():
    if os.name == "nt":
        return  # Windows kilidi programdan açılamaz
    subprocess.run(["loginctl", "unlock-session"], timeout=5)
    _onbellek[0] = 0

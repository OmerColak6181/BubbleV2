"""Windows desteği için mevcut dosyalara küçük, Linux'u bozmayan yamalar uygular.
Kullanım: python3 ~/bubble/yokluk/windows_yama.py [~/bubble]
Tekrar çalıştırılabilir (zaten yapılmış yamayı atlar), her dosyanın yedeği *.bak-win olarak kalır."""
import os, shutil, sys

KOK = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/bubble")

# (eski, yeni, "zaten yapıldı" işareti)
YAMALAR = {
    "yetenekler/yokluk/yetenek.py": [
        ('        if os.name == "nt":\n            return None, "Yokluk modu şimdilik sadece Linux\'ta var."\n        with self._kilit:',
         '        with self._kilit:', None),
        ('                from yokluk.surucu import Surucu\n',
         '                if os.name == "nt":\n                    from yokluk.surucu_win import Surucu\n'
         '                else:\n                    from yokluk.surucu import Surucu\n', "surucu_win"),
        ('kilitDongusu=bool(self.ayar.get("kilitDongusu", False)),',
         'kilitDongusu=bool(self.ayar.get("kilitDongusu", False)) and os.name != "nt",', 'and os.name != "nt",'),
    ],
    "yokluk/durum.py": [
        ('from yokluk.izleyici import Izleyici\n',
         'if os.name == "nt":\n    from yokluk.izleyici_win import Izleyici\nelse:\n    from yokluk.izleyici import Izleyici\n',
         "izleyici_win"),
        ('from yokluk.gosteri import terminalGosterisi, yazmaGosterisi, cizimGosterisi  # noqa: E402',
         'if os.name == "nt":\n    from yokluk.gosteri_win import terminalGosterisi, yazmaGosterisi, cizimGosterisi  # noqa: E402\n'
         'else:\n    from yokluk.gosteri import terminalGosterisi, yazmaGosterisi, cizimGosterisi  # noqa: E402',
         "gosteri_win"),
    ],
    "yokluk/oyun.py": [
        ('            from yokluk.surucu import Surucu\n',
         '            if os.name == "nt":\n                from yokluk.surucu_win import Surucu\n'
         '            else:\n                from yokluk.surucu import Surucu\n', "surucu_win"),
    ],
    "yokluk/katman.py": [
        ('os.environ["QT_QPA_PLATFORM"] = "xcb"',
         'if os.name != "nt":\n    os.environ["QT_QPA_PLATFORM"] = "xcb"', 'if os.name != "nt":\n    os.environ'),
        ('| Qt.WindowType.X11BypassWindowManagerHint)',
         '| (Qt.WindowType.Widget if os.name == "nt" else Qt.WindowType.X11BypassWindowManagerHint))',
         "Qt.WindowType.Widget if"),
    ],
    "yokluk/katmankopru.py": [
        ('env = dict(os.environ, QT_QPA_PLATFORM="xcb")',
         'env = dict(os.environ) if os.name == "nt" else dict(os.environ, QT_QPA_PLATFORM="xcb")',
         'if os.name == "nt" else dict'),
    ],
    # Windows'ta eski serbest PowerShell yolunu kısıtlı yetenekten geçirir (kapalıyken de çalışmaz).
    "yetenekler/sistem/yetenek.py": [
        ('            if _IS_WINDOWS:\n                result = subprocess.run(\n'
         '                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],\n'
         '                    capture_output=True, text=True, timeout=timeout,\n                )\n            else:',
         '            if _IS_WINDOWS:\n                from yetenekler.windows_terminal.yetenek import guvenli_calistir\n'
         '                return guvenli_calistir(cmd, self, timeout)\n            else:', "guvenli_calistir"),
    ],
}

for dosya, liste in YAMALAR.items():
    yol = os.path.join(KOK, dosya)
    if not os.path.exists(yol):
        print("YOK        ", dosya)
        continue
    with open(yol, encoding="utf-8") as f:
        ilk = m = f.read()
    for i, (a, b, isaret) in enumerate(liste, 1):
        if isaret and isaret in m:
            print("zaten      ", dosya, i)
        elif a in m:
            m = m.replace(a, b, 1)
            print("YAMALANDI  ", dosya, i)
        elif b in m:
            print("zaten      ", dosya, i)
        else:
            print("EŞLEŞMEDİ  ", dosya, i, "(dosya değişmiş olabilir, bana at)")
    if m != ilk:
        if not os.path.exists(yol + ".bak-win"):
            shutil.copy2(yol, yol + ".bak-win")
        with open(yol, "w", encoding="utf-8") as f:
            f.write(m)

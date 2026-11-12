"""
arayuz/tema.py

Bubble'ın TEK tema kaynağı: küçük maskot menüsü, sohbet penceresi ve hologram
(ayrı process) hepsi renkleri buradan alır. Qt/pygame'e bağımlı DEĞİL, bu yüzden
hologram da (bubble_hologram.py) dosya yoluyla yükleyip kullanabilir.

Ayarlar ~/.cache/masaustu-pet/tema.json içinde durur:
  {"tema": "hardal", "pet_renk": null | "#rrggbb", "sessiz": false}
Hologram bu dosyanın değişim zamanını izler, tema değişince kendini yeniler.

Palet tasarım ilkeleri (koyu tema kaynakları: Material Design / WCAG):
  - saf siyah yok, koyu gri zemin; yükseklik = daha açık yüzey
  - vurgu rengi doygunluğu düşürülmüş, koyu zeminde en az 4.5:1 (metin) / 3:1 (bileşen)
  - saf beyaz metin yok
"""

import json
import os
from pathlib import Path

AYAR_YOLU = Path(os.environ.get("BUBBLE_TEMA_DOSYASI",
                                str(Path.home() / ".cache" / "masaustu-pet" / "tema.json")))

VARSAYILAN = "hardal"

# bg: zemin | yuzey/yuzey2: yükselen yüzeyler | cizgi: kenarlık | yazi/soluk: metin
# vurgu/parlak/koyu: ana renk tonları | vurgu2: ikinci vurgu (hologramda ikincil ışık)
TEMALAR = {
    "hardal": {
        "ad": "Hardal",
        "bg": "#1A1917", "yuzey": "#232220", "yuzey2": "#2C2A27", "cizgi": "#3D3A35",
        "yazi": "#ECE8DF", "soluk": "#A8A296",
        "vurgu": "#DDB13A", "parlak": "#F2D27A", "koyu": "#8C6D1B", "vurgu2": "#E8833A",
    },
    "lacivert": {
        "ad": "Lacivert",
        "bg": "#0D1424", "yuzey": "#141D33", "yuzey2": "#1B2744", "cizgi": "#2C3E63",
        "yazi": "#E3E9F5", "soluk": "#97A6C4",
        "vurgu": "#6C9BE8", "parlak": "#A9C6F5", "koyu": "#3B5A93", "vurgu2": "#5CD0E0",
    },
    "yesil": {
        "ad": "Yeşil",
        "bg": "#0E1613", "yuzey": "#15211C", "yuzey2": "#1C2B25", "cizgi": "#2D4439",
        "yazi": "#E2EEE7", "soluk": "#93AAA0",
        "vurgu": "#4FBF8B", "parlak": "#8FE0B8", "koyu": "#2F7A57", "vurgu2": "#C9E265",
    },
    "gri": {
        "ad": "Koyu Gri",
        "bg": "#1F1F1E", "yuzey": "#2A2A28", "yuzey2": "#343432", "cizgi": "#464643",
        "yazi": "#ECECEA", "soluk": "#A5A5A0",
        "vurgu": "#D9805F", "parlak": "#EBA58A", "koyu": "#8F5740", "vurgu2": "#E8B04A",
    },
}

# Pet için hazır renkler (ad, hex); None = temanın vurgu rengi
PET_RENKLERI = [
    ("Hardal", "#DDB13A"), ("Turuncu", "#E8833A"), ("Kırmızı", "#E5645B"),
    ("Pembe", "#E07AB8"), ("Mor (eski)", "#A860FF"), ("Mavi", "#6C9BE8"),
    ("Turkuaz", "#4FC3C9"), ("Yeşil", "#4FBF8B"),
]

_VARSAYILAN_AYAR = {"tema": VARSAYILAN, "pet_renk": None, "sessiz": False}


# ----------------------------------------------------------------------
# Renk yardımcıları

def hex_rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_hex(c) -> str:
    return "#%02X%02X%02X" % tuple(int(v) for v in c)


def karisim(a: str, b: str, t: float) -> str:
    """a -> b hex renk geçişi."""
    ca, cb = hex_rgb(a), hex_rgb(b)
    return rgb_hex(tuple(ca[i] + (cb[i] - ca[i]) * t for i in range(3)))


# ----------------------------------------------------------------------
# Ayar dosyası

def ayar_oku() -> dict:
    ayar = dict(_VARSAYILAN_AYAR)
    try:
        with open(AYAR_YOLU, encoding="utf-8") as f:
            veri = json.load(f)
        if isinstance(veri, dict):
            ayar.update({k: veri[k] for k in _VARSAYILAN_AYAR if k in veri})
    except Exception:
        pass
    if ayar["tema"] not in TEMALAR:
        ayar["tema"] = VARSAYILAN
    return ayar


def ayar_yaz(**degisiklik) -> dict:
    ayar = ayar_oku()
    ayar.update({k: v for k, v in degisiklik.items() if k in _VARSAYILAN_AYAR})
    AYAR_YOLU.parent.mkdir(parents=True, exist_ok=True)
    gecici = AYAR_YOLU.with_suffix(".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(ayar, f, ensure_ascii=False, indent=2)
    os.replace(gecici, AYAR_YOLU)  # atomik: hologram yarım dosya okumasın
    return ayar


def damga() -> float:
    """Ayar dosyasının değişim zamanı (hologram değişikliği buradan fark eder)."""
    try:
        return AYAR_YOLU.stat().st_mtime
    except OSError:
        return 0.0


# ----------------------------------------------------------------------
# Tema paletleri

def tema_al(ad: str = None) -> dict:
    ad = ad or ayar_oku()["tema"]
    t = dict(TEMALAR.get(ad, TEMALAR[VARSAYILAN]))
    t["anahtar"] = ad if ad in TEMALAR else VARSAYILAN
    t["derin"] = karisim(t["bg"], t["koyu"], 0.55)       # çok koyu vurgu tonu
    t["vurgu_ustu"] = t["bg"]                            # vurgu zemin üstündeki yazı rengi
    return t


def pet_rengi() -> str:
    ayar = ayar_oku()
    return ayar["pet_renk"] or tema_al(ayar["tema"])["vurgu"]


def hologram_renkleri(ad: str = None) -> dict:
    """bubble_hologram.py'nin eski mor sabitlerinin karşılıkları (RGB demetleri)."""
    t = tema_al(ad)
    c = hex_rgb
    return {
        "BG": c(karisim(t["bg"], "#000000", 0.35)),       # hologram zemini biraz daha derin
        "PURPLE": c(t["vurgu"]),
        "PURPLE_BRIGHT": c(t["parlak"]),
        "PURPLE_DIM": c(t["koyu"]),
        "PURPLE_DEEP": c(t["derin"]),
        "MAGENTA": c(t["vurgu2"]),
        "WHITE": c(t["yazi"]),
        "PANEL": c(karisim(t["yuzey"], "#000000", 0.25)),
        "INPUT": c(karisim(t["bg"], "#000000", 0.3)),
        "SOLUK": c(t["soluk"]),
        "SOLUK2": c(karisim(t["soluk"], t["bg"], 0.4)),
        "ETIKET": c(karisim(t["soluk"], t["vurgu"], 0.35)),
        "METIN2": c(karisim(t["yazi"], t["vurgu"], 0.1)),
        "KARARTMA": c(karisim(t["bg"], "#000000", 0.6)),
    }


# ----------------------------------------------------------------------
# Qt stil sayfaları (sadece metin üretir, Qt'ye bağımlı değil)

def qss_menu(t: dict = None) -> str:
    t = t or tema_al()
    return (
        f"QMenu{{background:{t['yuzey']}; color:{t['yazi']}; border:1px solid {t['cizgi']};"
        f" border-radius:8px; padding:4px;}}"
        f"QMenu::item{{padding:6px 18px; border-radius:6px;}}"
        f"QMenu::item:selected{{background:{karisim(t['yuzey2'], t['vurgu'], 0.28)};"
        f" color:{t['yazi']};}}"
        f"QMenu::item:disabled{{color:{t['soluk']};}}"
        f"QMenu::separator{{height:1px; background:{t['cizgi']}; margin:4px 8px;}}"
    )

"""
cekirdek/ayarlar_deposu.py

Küçük kalıcı ayar deposu (~/.config/bubble/ayarlar.json). Arka plan aç/kapa
anahtarları, mail notu için kapatılan göndericiler vb. burada tutulur.
"""

import json
import sys
import threading
from pathlib import Path

_YOL = Path.home() / ".config" / "bubble" / "ayarlar.json"
_kilit = threading.RLock()
_veri = None


def _oku() -> dict:
    global _veri
    if _veri is None:
        try:
            with open(_YOL, encoding="utf-8") as f:
                _veri = json.load(f)
            if not isinstance(_veri, dict):
                _veri = {}
        except Exception:
            _veri = {}
    return _veri


def al(anahtar: str, varsayilan=None):
    with _kilit:
        return _oku().get(anahtar, varsayilan)


def ayarla(anahtar: str, deger) -> None:
    with _kilit:
        veri = _oku()
        veri[anahtar] = deger
        try:
            _YOL.parent.mkdir(parents=True, exist_ok=True)
            gecici = _YOL.with_suffix(".json.tmp")
            with open(gecici, "w", encoding="utf-8") as f:
                json.dump(veri, f, ensure_ascii=False, indent=1)
            gecici.replace(_YOL)
        except Exception as e:
            print(f"[ayarlar] kaydedilemedi: {e}", file=sys.stderr)


def arka_plan_acik_mi(ad: str, varsayilan: bool = True) -> bool:
    return bool(dict(al("arka_plan", {})).get(ad, varsayilan))


def arka_plan_ayarla(ad: str, acik: bool) -> None:
    d = dict(al("arka_plan", {}))
    d[ad] = bool(acik)
    ayarla("arka_plan", d)

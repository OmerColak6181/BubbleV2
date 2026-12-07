"""
cekirdek/ayarlar.py

Kullanıcıya özel ayarlar (ad, Obsidian klasörü...). Koda gömülmez, repoya girmez:
~/.config/bubble/ayarlar.json
"""

import hashlib
import hmac
import json
import os
from pathlib import Path

KLASOR = Path.home() / ".config" / "bubble"
DOSYA = KLASOR / "ayarlar.json"
ENV_DOSYASI = Path(os.path.expanduser("~/.config/masaustu-pet.env"))


def _oku_hepsi() -> dict:
    try:
        with open(DOSYA, encoding="utf-8") as f:
            veri = json.load(f)
        return veri if isinstance(veri, dict) else {}
    except Exception:
        return {}


def oku(anahtar: str, varsayilan=None):
    return _oku_hepsi().get(anahtar, varsayilan)


def yaz(**degerler) -> None:
    veri = _oku_hepsi()
    veri.update(degerler)
    KLASOR.mkdir(parents=True, exist_ok=True)
    gecici = DOSYA.with_suffix(".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)
    os.replace(gecici, DOSYA)


def sahip_adi() -> str:
    return str(oku("sahip_adi", "") or os.environ.get("BUBBLE_SAHIP_ADI", "")).strip()


def env_yaz(anahtar: str, deger: str) -> None:
    """~/.config/masaustu-pet.env içinde anahtarı günceller/ekler (dosya sadece kullanıcıya açık)."""
    ENV_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    satirlar = []
    if ENV_DOSYASI.exists():
        satirlar = ENV_DOSYASI.read_text(encoding="utf-8").splitlines()
    satirlar = [s for s in satirlar if not s.strip().startswith(anahtar + "=")]
    satirlar.append(f"{anahtar}={deger}")
    ENV_DOSYASI.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    os.chmod(ENV_DOSYASI, 0o600)
    os.environ[anahtar] = deger


def acil_sifre_ayarla(sifre: str) -> None:
    """Acil durum şifresini düz metin değil, tuzlu hash olarak saklar."""
    tuz = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", sifre.encode("utf-8"), tuz, 200_000)
    yaz(acil_sifre={"tuz": tuz.hex(), "hash": h.hex()})


def acil_sifre_dogru_mu(girilen: str) -> bool:
    kayit = oku("acil_sifre")
    if not isinstance(kayit, dict) or not girilen:
        return False
    try:
        h = hashlib.pbkdf2_hmac("sha256", girilen.encode("utf-8"), bytes.fromhex(kayit["tuz"]), 200_000)
        return hmac.compare_digest(h.hex(), kayit["hash"])
    except Exception:
        return False


def kaydirma() -> int:
    """Protokol harfinden kaç harf sonrası (1-28). Herkes kendi sayısını seçer."""
    try:
        return max(1, min(28, int(oku("protokol_kaydirma", 1))))
    except (TypeError, ValueError):
        return 1


def ilk_kurulum_gerekli() -> bool:
    """Ad kayıtlı değilse sihirbaz açılır. Eski kullanıcı (env'de BUBBLE_SAHIP_ADI var) sessizce taşınır."""
    if oku("sahip_adi"):
        return False
    eski = os.environ.get("BUBBLE_SAHIP_ADI", "").strip()
    if eski:
        yaz(sahip_adi=eski, kurulum_tamam=True)
        if not oku("protokol_kaydirma"):
            yaz(protokol_kaydirma=1)
        if not oku("acil_sifre"):                 # eski kullanıcının mevcut acil şifresi korunur
            acil_sifre_ayarla("1" * 39)
        return False
    return True

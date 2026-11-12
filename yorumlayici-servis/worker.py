#!/usr/bin/env python3
"""
yorumlayici-servis/worker.py

Open Interpreter'ı Bubble için sarmalayan tek-görevlik worker.
python3.12 venv'inde (yorumlayici-servis/.venv) çalışır, Bubble'ın python'unda DEĞİL.

stdin/stdout üzerinden satır satır JSON konuşur (bkz. yetenekler/yorumlayici/yetenek.py).
Elle test için:
    .venv/bin/python worker.py
    {"gorev": "masaüstündeki dosyaları listele"}
    ... {"tip": "onay", ...} satırı gelince:
    {"onay": true}
"""

import json
import os
import re
import sys

# Open Interpreter'ın kendi print'leri protokolü bozmasın: gerçek stdout'u sakla,
# sys.stdout'u stderr'e yönlendir (stderr Bubble tarafında log dosyasına gidiyor).
_CIKIS = sys.stdout
sys.stdout = sys.stderr

MODEL = os.environ.get("YORUMLAYICI_MODEL", "meta/llama-3.3-70b-instruct")
API_BASE = os.environ.get("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
MAKS_KOD_ADIMI = 15  # bir görevde en fazla bu kadar kod bloğu çalıştırılır

# DİREKT reddedilenler (onay bile sorulmaz): çalışan servisleri/süreçleri durdurma.
# Müzik sunucusu gibi sürekli çalışan servislere dokunulmasın.
YASAK_KALIPLAR = [
    r"\bsystemctl\b[^\n]*\b(stop|restart|disable|mask|kill)\b",
    r"\bloginctl\b[^\n]*\b(terminate|kill)",
    r"\b(pkill|killall|kill)\b",
    r"\bos\.kill\b",
]

# ONAY İSTENENLER. Bunların DIŞINDAKİ her kod bloğu sorulmadan çalışır.
SILME_KALIPLARI = [
    r"\brm\b", r"\brmdir\b", r"\bunlink\b", r"\bshred\b", r"\btruncate\b",
    r"\btrash(-put)?\b", r"\bgio\s+trash\b", r"-delete\b", r"--remove-source-files",
    r"\bshutil\.rmtree\b", r"\bos\.(remove|unlink|rmdir|removedirs)\b",
    r"\.(unlink|rmdir)\s*\(", r"\bsend2trash\b",
]
SISTEM_KALIPLARI = [  # geri alınamaz güç durumu / disk komutları
    r"\b(shutdown|poweroff|reboot|halt)\b",
    r"\bsystemctl\b[^\n]*\b(poweroff|reboot|halt)\b",
    r"\bmkfs\b", r"\bdd\s+if=",
]
TASIMA_CAGRILARI = [
    r"\bshutil\.move\b", r"\bos\.(rename|renames|replace)\b", r"\.rename\s*\(",
    r"\brename\b", r"\bmmv\b",
]
TOPLU_GOSTERGELERI = [  # taşıma çağrısıyla birlikte görülürse "çok dosya" sayılır
    r"\bfor\b", r"\bwhile\b", r"\bglob\b", r"\brglob\b", r"\bwalk\b", r"\blistdir\b",
    r"\biterdir\b", r"\bscandir\b", r"\bfind\b", r"\bxargs\b", r"\*",
]

SISTEM_EKI = """
Kullanıcıyla Türkçe konuş, kısa ve net ol.
Bu bir Linux (KDE Plasma) masaüstüdür. Windows komutu üretme.
Servisleri, sunucuları ve çalışan süreçleri durdurma/yeniden başlatma/öldürme; sistemi kapatma ya da yeniden başlatma.
Dosya silme gerekiyorsa sadece açıkça istenen dosyaları sil.
Görevi en az adımda bitir, bitince ne yaptığını bir-iki cümleyle özetle.
"""


def yaz(**veri):
    _CIKIS.write(json.dumps(veri, ensure_ascii=False) + "\n")
    _CIKIS.flush()


def oku():
    satir = sys.stdin.readline()
    if not satir:
        return None
    try:
        return json.loads(satir)
    except ValueError:
        return None


def env_yukle():
    """Bubble'ın env dosyasını okur (ana süreç zaten vermediyse diye yedek)."""
    yol = os.path.expanduser("~/.config/masaustu-pet.env")
    try:
        with open(yol, encoding="utf-8") as f:
            for satir in f:
                satir = satir.strip()
                if not satir or satir.startswith("#") or "=" not in satir:
                    continue
                anahtar, deger = satir.split("=", 1)
                anahtar = anahtar.strip()
                if anahtar.startswith("export "):
                    anahtar = anahtar[len("export "):].strip()
                os.environ.setdefault(anahtar, deger.strip().strip('"').strip("'"))
    except OSError:
        pass


def yasakli_mi(kod: str):
    for kalip in YASAK_KALIPLAR:
        if re.search(kalip, kod, re.IGNORECASE):
            return kalip
    return None


def _herhangi(kaliplar, kod: str) -> bool:
    return any(re.search(k, kod, re.IGNORECASE) for k in kaliplar)


def _mv_cok_mu(kod: str) -> bool:
    """Kabuktaki `mv` birden fazla kaynak / joker karakter / -t kullanıyorsa toplu sayılır."""
    for eslesme in re.finditer(r"\bmv\b([^\n;&|]*)", kod):
        parcalar = eslesme.group(1).split()
        argumanlar = [p for p in parcalar if not p.startswith("-")]
        if "-t" in parcalar or any(p.startswith("--target-directory") for p in parcalar):
            return True
        if len(argumanlar) >= 3:
            return True
        if any(c in a for a in argumanlar for c in "*?["):
            return True
    return False


def onay_sebebi(kod: str):
    """Kod kullanıcıya sorulmalı mı? Sorulmalıysa nedenini, değilse None döner.
    NOT: Bu statik bir sezgidir, kusursuz değil - alışılmadık yazılmış bir silme
    komutunu kaçırabilir."""
    if _herhangi(SILME_KALIPLARI, kod):
        return "silme"
    if _herhangi(SISTEM_KALIPLARI, kod):
        return "kapatma/disk"
    if _mv_cok_mu(kod) or (_herhangi(TASIMA_CAGRILARI, kod) and _herhangi(TOPLU_GOSTERGELERI, kod)):
        return "çok dosya taşıma"
    return None


def main():
    ilk = oku()
    if not ilk or not ilk.get("gorev"):
        yaz(tip="hata", hata="görev alınamadı")
        return
    gorev = ilk["gorev"]

    env_yukle()
    anahtar = os.environ.get("NVIDIA_API_KEY")
    if not anahtar:
        yaz(tip="hata", hata="NVIDIA_API_KEY bulunamadı")
        return

    try:
        from interpreter import interpreter  # ağır import, bilerek burada
    except Exception as e:
        yaz(tip="hata", hata=f"Open Interpreter yüklenemedi: {e}")
        return

    interpreter.llm.model = f"openai/{MODEL}"
    interpreter.llm.api_base = API_BASE
    interpreter.llm.api_key = anahtar
    interpreter.llm.supports_functions = False   # NVIDIA modelleriyle markdown kod bloğu modu daha güvenilir
    interpreter.llm.supports_vision = False
    interpreter.llm.context_window = 32000
    interpreter.llm.max_tokens = 2000
    interpreter.max_output = 2000

    interpreter.auto_run = False        # HER kod bloğu onay ister - ASLA True yapma
    interpreter.offline = True
    interpreter.disable_telemetry = True
    interpreter.computer.import_computer_api = False
    interpreter.system_message += SISTEM_EKI

    bloklar = [""]
    son_cikti = ""
    kod_adimi = 0
    reddedildi = False
    ret_sebep = None
    akis = None

    try:
        akis = interpreter.chat(gorev, display=False, stream=True)

        for parca in akis:
            rol = parca.get("role")
            tip = parca.get("type")
            print(f"[chunk] {rol}/{tip} {parca.get('format', '')}", file=sys.stderr)

            if tip == "confirmation":
                icerik = parca.get("content") or {}
                kod = icerik.get("content", "") if isinstance(icerik, dict) else str(icerik)
                dil = icerik.get("format", "kod") if isinstance(icerik, dict) else "kod"

                kalip = yasakli_mi(kod)
                if kalip:
                    reddedildi = True
                    ret_sebep = "Güvenlik kuralı: servis/süreç durdurma komutları yasak, çalıştırmadım."
                    akis.close()
                    break

                kod_adimi += 1
                if kod_adimi > MAKS_KOD_ADIMI:
                    reddedildi = True
                    ret_sebep = f"Bir görevde en fazla {MAKS_KOD_ADIMI} kod adımı çalıştırılabilir, durdurdum."
                    akis.close()
                    break

                sebep = onay_sebebi(kod)
                if sebep is None:
                    # Silme / çok dosya taşıma / kapatma değil: sormadan devam et (loga yaz)
                    print(f"[otomatik] {dil} kodu onaysız çalıştırılıyor:\n{kod}", file=sys.stderr)
                    continue

                yaz(tip="onay", kod=kod, dil=dil, sebep=sebep)
                cevap = oku()
                if not cevap or not cevap.get("onay"):
                    reddedildi = True
                    ret_sebep = "Kodu onaylamadığın için çalıştırmadım."
                    akis.close()
                    break
                continue

            if rol == "assistant" and tip == "message":
                if parca.get("start"):
                    bloklar.append("")
                icerik = parca.get("content")
                if isinstance(icerik, str):
                    bloklar[-1] += icerik

            elif rol == "computer" and tip == "console" and parca.get("format") == "output":
                icerik = parca.get("content")
                if isinstance(icerik, str):
                    son_cikti = (son_cikti + icerik)[-1500:]

        if reddedildi:
            yaz(tip="bitti", cevap=ret_sebep, son_cikti="", reddedildi=True)
        else:
            cevap_metni = next((b.strip() for b in reversed(bloklar) if b.strip()), "(model yanıt vermedi)")
            yaz(tip="bitti", cevap=cevap_metni, son_cikti=son_cikti, reddedildi=False)

    except Exception as e:
        yaz(tip="hata", hata=f"görev sırasında hata: {e}")
    finally:
        try:
            interpreter.computer.terminate()  # açık kalan dil süreçlerini kapat
        except Exception:
            pass


if __name__ == "__main__":
    main()

"""
arayuz/ekran_gozlemci.py

Periyodik olarak (varsayılan 15 dakikada bir) ekran görüntüsü alır,
görsel destekli bir NVIDIA NIM modeline yollar ve kullanıcıya SORU
SORMADAN, kendiliğinden kısa bir yorum yaptırır - hologram'a
proaktif_soyle() ile bastırılır.

Ekran görüntüsü Wayland'da (KDE Plasma) `spectacle -b -n -o <yol>` ile
alınıyor (portal üzerinden çalışıyor, doğrulandı - bkz. sohbet notları).
X11/farklı masaüstü ortamlarında bu komut değişebilir.

Ön koşul yok (yüz kaydı gibi bir şey gerekmiyor) - sadece NVIDIA_API_KEY
.env'de olmalı (sohbet yeteneğiyle aynı anahtar, ayrı bir env değişkeni
GEREKMİYOR ama istenirse GOZLEM_MODEL ile model override edilebilir).
"""

import base64
import os
import subprocess
import sys
import tempfile

from PyQt6.QtCore import QObject, QTimer

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

_VARSAYILAN_ARALIK_DK = 1.0
_VARSAYILAN_MODEL = "google/gemma-3-27b-it"
_NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

_SISTEM_PROMPT = (
    "Kullanıcının ekran görüntüsüne bakıyorsun. Ekranda ne olduğunu görüp "
    "tek cümlelik, doğal, samimi bir yorum yap - sanki yanından geçip "
    "'vay yine kod yazıyorsun' der gibi. SORU SORMA, açıklama isteme, "
    "sadece kısa bir laf at. Markdown kullanma, düz metin yaz."
)


class EkranGozlemci(QObject):
    def __init__(self, hologram_sunucu, aralik_dakika: float = None):
        super().__init__()
        self._hologram = hologram_sunucu
        self._aktif = True

        aralik = aralik_dakika if aralik_dakika is not None else float(
            os.environ.get("GOZLEM_ARALIK_DK", _VARSAYILAN_ARALIK_DK)
        )
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._kontrol_et)
        self._zamanlayici.start(int(aralik * 60 * 1000))

    def gozlem_aktif_mi(self) -> bool:
        return self._zamanlayici.isActive()

    def gozlemi_ac(self) -> None:
        if not self._zamanlayici.isActive():
            self._zamanlayici.start()
        self._aktif = True

    def gozlemi_kapat(self) -> None:
        self._zamanlayici.stop()
        self._aktif = False

    # ------------------------------------------------------------------

    def _kontrol_et(self) -> None:
        if not self._aktif or not HAS_REQUESTS:
            return
        gorsel_b64 = self._ekran_goruntusu_al()
        if gorsel_b64 is None:
            return
        yorum = self._yorum_al(gorsel_b64)
        if yorum:
            self._hologram.proaktif_soyle(yorum.strip())

    def _ekran_goruntusu_al(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            yol = f.name
        try:
            subprocess.run(
                ["spectacle", "-b", "-n", "-o", yol],
                timeout=15, check=True, capture_output=True,
            )
            with open(yol, "rb") as f:
                return base64.b64encode(f.read()).decode("ascii")
        except Exception as e:
            print(f"[gozlem] ekran görüntüsü alınamadı: {e}", file=sys.stderr)
            return None
        finally:
            try:
                os.remove(yol)
            except OSError:
                pass

    def _yorum_al(self, gorsel_b64: str):
        nvidia_key = os.environ.get("NVIDIA_API_KEY", "").strip()
        if not nvidia_key:
            print("[gozlem] NVIDIA_API_KEY .env'de yok, yorum alınamıyor.", file=sys.stderr)
            return None
        model = os.environ.get("GOZLEM_MODEL", "").strip() or _VARSAYILAN_MODEL

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": _SISTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Şu an ekranımda ne var, ona göre bir laf at."},
                        {"type": "image_url", "image_url": {
                            "url": f"data:image/png;base64,{gorsel_b64}"
                        }},
                    ],
                },
            ],
            "max_tokens": 150,
            "temperature": 0.9,
        }
        try:
            headers = {"Authorization": f"Bearer {nvidia_key}"}
            resp = requests.post(_NVIDIA_URL, json=payload, headers=headers, timeout=20)
            if resp.status_code != 200:
                print(f"[gozlem] NVIDIA hata detayı: {resp.text}", file=sys.stderr)
            resp.raise_for_status()
            data = resp.json()
            mesaj = data["choices"][0]["message"]
            return mesaj.get("content") or mesaj.get("reasoning")
        except Exception as e:
            print(f"[gozlem] NVIDIA isteği başarısız: {e}", file=sys.stderr)
            return None

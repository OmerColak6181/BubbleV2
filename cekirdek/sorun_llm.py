"""
cekirdek/sorun_llm.py

Sorun çözücü için AYRI model istemcisi (konuşma modelinden bağımsız, hız önemsiz).

Ücretsiz API limitine karşı:
  - istekler arasında en az SORUN_ISTEK_ARALIK_SN (varsayılan 3 sn) boşluk bırakır
  - 429 / geçici hatada önce sıradaki modeli dener; hepsi tıkalıysa BEKLER (20, 45, 90, 180, 300... sn),
    Retry-After başlığı varsa ona uyar; beklemeden sonra kaldığı yerden aynı isteği tekrar dener
  - bekleme iptal edilebilir (iptal = threading.Event)
  - bekleme planı bitince SorunLimitHatasi fırlatır: iş kayıtlı kalır, sonra "sorunu sürdür" denir

Model seçimi (hepsi opsiyonel, virgülle ayrılmış liste, soldan sağa denenir):
  SORUN_MODEL_<ASAMA>   o aşamaya özel (örn. SORUN_MODEL_TESHIS)
  SORUN_MODEL           tüm metin aşamaları için
  SORUN_GORSEL_MODEL    hata resmini okuyan model (görsel destekli olmalı)
  SORUN_API_URL / SORUN_API_KEY   yoksa NVIDIA_API_KEY, o da yoksa AI_API_URL/AI_API_KEY
"""

import base64
import io
import logging
import os
import re
import threading
import time

import requests

logger = logging.getLogger("cekirdek.sorun_llm")

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
VARSAYILAN_METIN = ["moonshotai/kimi-k3.1-pro", "mistralai/mistral-large-4-1t-a52b",
                    "nvidia/nemotron-3-ultra-550b-a55b", "google/gemma-4-31b-it"]
VARSAYILAN_GORSEL = ["meta/llama-3.2-90b-vision-instruct", "microsoft/phi-4-multimodal-instruct",
                     "nvidia/llama-3.1-nemotron-nano-vl-8b-v1"]
_KESIN_GORSEL = re.compile(r"vision|multimodal|pixtral|llava|vlm|[-/]vl[-.\d]|[-/]vl$|paligemma", re.I)
_OLASI_GORSEL = re.compile(r"gemma|kimi|mistral-large|qwen|llama-4|gpt-4o", re.I)
_calisan_gorsel = [None]      # bu oturumda resmi okuyabilen model (ilk onu dene)
_calisan_metin = {}          # aşama -> son çalışan model (ilk o denenir, yavaş/ölü modeller beklemez)
_olu_gorsel = set()           # 404/410 vb. verenler (bu oturumda tekrar denenmez)
BEKLEME_PLANI = [20, 45, 90, 180, 300, 300, 300, 300]   # toplam ~ 27 dk
ISTEK_ARALIK_SN = float(os.environ.get("SORUN_ISTEK_ARALIK_SN", "3"))

_aralik_kilit = threading.Lock()
_son_istek = [0.0]


class SorunLLMHatasi(Exception):
    """Kalıcı hata (anahtar yok, model yok, hepsi reddetti). Beklemek çözmez."""


class SorunLimitHatasi(Exception):
    """Limit/geçici hata, bekleme planı bitti. İş kayıtlı; sonra sürdürülebilir."""


class SorunIptal(Exception):
    pass


def gorsel_veri_url(yol: str) -> str:
    """Resmi (gerekirse küçültüp) data URL'ye çevirir."""
    try:
        from PIL import Image
        im = Image.open(yol)
        im.thumbnail((1600, 1600))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        tampon = io.BytesIO()
        im.save(tampon, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode()
    except Exception:
        with open(yol, "rb") as f:
            ham = f.read()
        tur = "image/png" if str(yol).lower().endswith(".png") else "image/jpeg"
        return f"data:{tur};base64," + base64.b64encode(ham).decode()


class SorunLLM:
    def __init__(self):
        self.son_model = ""

    def _ayar(self):
        env = os.environ.get
        nvidia = env("NVIDIA_API_KEY", "").strip()
        url = (env("SORUN_API_URL", "").strip()
               or (NVIDIA_URL if nvidia else env("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions").strip()))
        anahtar = (env("SORUN_API_KEY", "").strip() or nvidia or env("AI_API_KEY", "").strip()
                   or env("OPENROUTER_API_KEY", "").strip())
        return url, anahtar

    @staticmethod
    def _gorsel_adaylari(url: str, anahtar: str) -> list:
        """Hesabındaki modeller listesinden görsel destekli olanları bulur (model adları sık değişiyor/kalkıyor)."""
        adaylar = []
        try:
            r = requests.get(url.replace("/chat/completions", "/models"),
                             headers={"Authorization": f"Bearer {anahtar}"}, timeout=20)
            idler = [m.get("id", "") for m in r.json().get("data", [])]
            adaylar = [i for i in idler if _KESIN_GORSEL.search(i)] + [i for i in idler if _OLASI_GORSEL.search(i)
                                                                         and not _KESIN_GORSEL.search(i)]
        except Exception as h:
            logger.warning("model listesi alınamadı: %s", h)
        sonuc = []
        for m in ([_calisan_gorsel[0]] if _calisan_gorsel[0] else []) + adaylar + VARSAYILAN_GORSEL:
            if m and m not in sonuc and m not in _olu_gorsel:
                sonuc.append(m)
        return sonuc[:6]

    def modeller(self, asama: str, gorsel: bool, url: str, anahtar: str = "") -> list:
        env = os.environ.get
        ham = env(f"SORUN_MODEL_{asama.upper()}", "").strip()
        if not ham:
            ham = env("SORUN_GORSEL_MODEL", "").strip() if gorsel else env("SORUN_MODEL", "").strip()
        if not ham and gorsel and url == NVIDIA_URL:
            return self._gorsel_adaylari(url, anahtar)
        if not ham:
            if url == NVIDIA_URL:
                ham = ",".join(VARSAYILAN_GORSEL if gorsel else VARSAYILAN_METIN)
            else:
                ham = env("AI_MODEL", "openai/gpt-oss-20b:free")
        return [m.strip() for m in ham.split(",") if m.strip()]

    # ------------------------------------------------------------------

    @staticmethod
    def _aralik_bekle(iptal) -> None:
        with _aralik_kilit:
            kalan = _son_istek[0] + ISTEK_ARALIK_SN - time.monotonic()
            while kalan > 0:
                if iptal is not None and iptal.is_set():
                    raise SorunIptal()
                time.sleep(min(0.5, kalan))
                kalan = _son_istek[0] + ISTEK_ARALIK_SN - time.monotonic()
            _son_istek[0] = time.monotonic()

    @staticmethod
    def _bekle(sn: float, iptal, durum_cb, sebep: str) -> None:
        if durum_cb:
            try:
                durum_cb(sebep, int(sn), time.time() + sn)
            except Exception:
                logger.exception("durum_cb hatası")
        bitis = time.monotonic() + sn
        while time.monotonic() < bitis:
            if iptal is not None and iptal.is_set():
                raise SorunIptal()
            time.sleep(1.0)

    def _tek(self, url, anahtar, model, mesajlar, max_token, sicaklik, zaman_asimi):
        """(durum, metin_ya_da_aciklama, retry_after_sn) ; durum: ok | limit | gecici | kalici"""
        payload = {"model": model, "messages": mesajlar, "max_tokens": max_token, "temperature": sicaklik}
        try:
            r = requests.post(url, json=payload, headers={"Authorization": f"Bearer {anahtar}"}, timeout=zaman_asimi)
        except (requests.Timeout, requests.ConnectionError) as h:
            return "gecici", f"{model}: {type(h).__name__}", 0
        except Exception as h:
            return "kalici", f"{model}: {h}", 0
        if r.status_code == 429:
            try:
                ra = float(r.headers.get("Retry-After", "0"))
            except ValueError:
                ra = 0
            return "limit", f"{model}: HTTP 429", ra
        if r.status_code in (408, 500, 502, 503, 504):
            return "gecici", f"{model}: HTTP {r.status_code}", 0
        if r.status_code != 200:
            return "kalici", f"{model}: HTTP {r.status_code} {r.text[:120]}", 0
        try:
            icerik = r.json()["choices"][0]["message"].get("content") or ""
        except Exception as h:
            return "kalici", f"{model}: bozuk yanıt ({h})", 0
        icerik = re.sub(r"<think>.*?</think>", "", icerik, flags=re.S).strip()
        if not icerik:
            return "kalici", f"{model}: boş yanıt", 0
        self.son_model = model
        return "ok", icerik, 0

    def uret(self, asama: str, sistem: str, kullanici: str, *, gorseller=None, iptal=None,
             durum_cb=None, max_token: int = 3000, sicaklik: float = 0.3) -> str:
        url, anahtar = self._ayar()
        if not anahtar:
            raise SorunLLMHatasi("API anahtarı yok (NVIDIA_API_KEY ya da SORUN_API_KEY / AI_API_KEY).")
        modeller = self.modeller(asama, bool(gorseller), url, anahtar)
        if not gorseller and _calisan_metin.get(asama) in modeller:
            modeller = [_calisan_metin[asama]] + [m for m in modeller if m != _calisan_metin[asama]]
        if not modeller:
            raise SorunLLMHatasi("model listesi boş.")

        if gorseller:
            icerik = [{"type": "text", "text": kullanici}] + [
                {"type": "image_url", "image_url": {"url": gorsel_veri_url(g)}} for g in gorseller]
        else:
            icerik = kullanici
        mesajlar = [{"role": "system", "content": sistem}, {"role": "user", "content": icerik}]

        bekleme_no = 0
        while True:
            gecici, hatalar, retry_after, sebep = False, [], 0, "gecici"
            for model in modeller:
                self._aralik_bekle(iptal)
                durum, metin, ra = self._tek(url, anahtar, model, mesajlar, max_token, sicaklik,
                                             90 if gorseller else 120)
                if durum == "ok":
                    if gorseller:
                        _calisan_gorsel[0] = model
                    else:
                        _calisan_metin[asama] = model
                    return metin
                if gorseller and durum == "kalici":
                    _olu_gorsel.add(model)
                hatalar.append(metin)
                logger.warning("Sorun LLM %s", metin)
                if durum in ("limit", "gecici"):
                    gecici = True
                    retry_after = max(retry_after, ra)
                    if durum == "limit":
                        sebep = "limit"
            if not gecici:
                raise SorunLLMHatasi("hiçbir model yanıt vermedi: " + " | ".join(hatalar))
            if bekleme_no >= len(BEKLEME_PLANI):
                raise SorunLimitHatasi("limit/geçici hata geçmedi: " + " | ".join(hatalar))
            sn = max(BEKLEME_PLANI[bekleme_no], retry_after)
            bekleme_no += 1
            self._bekle(sn, iptal, durum_cb, sebep)

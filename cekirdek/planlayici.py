"""
planlayici.py

Fast-path'e uymayan istekler buraya düşer. Yetenek kataloğunu (manifest'ler)
sistem promptuna koyup LLM'e gönderir, dönen JSON'u doğrulayıp
sıralı bir "plan" listesine çevirir.

NOT: Gerçek API çağrısı ayarlar.py'deki NVIDIA_API_KEY ve NVIDIA_MODEL
değerlerini kullanır (ya da llm_istemcisi.py'nin fallback zincirine göre
RESEARCH_*/AI_*). Burada iskelet/arayüz net; gerçek istek gönderimini
İstasyon'daki mevcut çağrı koduna göre birlikte uyarlayacağız.

ÖNEMLİ: Bu LLM SADECE yönlendirme/planlama kararı verir - serbest sohbet
durumunda KENDİ CEVABINI UYDURMAZ, kullanıcının orijinal mesajını olduğu
gibi "sohbet" yeteneğine paslar. Asıl konuşma cevabı orada, ayrı ve
bilinçli olarak OpenRouter (AI_API_*) ile üretilir - bkz.
yetenekler/sohbet/yetenek.py. Bu ayrım sayesinde planlama için hangi
model (Groq/NVIDIA/vs.) kullanılırsa kullanılsın, kullanıcıyla "konuşan"
AI her zaman aynı kalır.
"""

import json
import logging

logger = logging.getLogger("cekirdek.planlayici")

SISTEM_PROMPT_SABLONU = """\
Bubble'ın planlayıcısısın. İsteği yeteneklere böl ve SADECE JSON dizisi döndür (açıklama yok).

YETENEKLER (yetenek.aksiyon(parametre:tip), [R] = riskli):
{KATALOG}

KURALLAR:
1. Sadece listedeki yetenek/aksiyonları kullan, uydurma.
2. Önceki adımın çıktısı lazımsa param değerine "{{adim_N.cikti}}" yaz (N = o adımın adim_id'si).
3. [R] işaretli aksiyonda adıma "riskli": true ekle.
4. Hiçbir yeteneğin işine girmeyen istekte (sohbet, soru, görüş) "sohbet" yeteneğinin
   "cevap_ver" aksiyonunu kullan, "mesaj" = kullanıcının metni AYNEN. Kendi cevabını yazma.

Format: [{"adim_id": 1, "yetenek": "...", "aksiyon": "...", "param": {}, "riskli": false}]
"""


def katalog_metni(yetenek_katalogu: list[dict]) -> str:
    """Manifestleri tek satırlık kısa imzalara çevirir (token tasarrufu)."""
    satirlar = []
    for y in yetenek_katalogu:
        for a in y.get("aksiyonlar", []):
            p = ", ".join(f"{k}:{v}" for k, v in (a.get("parametreler") or {}).items())
            satirlar.append(f"{y.get('isim')}.{a.get('ad')}({p})" + (" [R]" if a.get("riskli") else ""))
    return "\n".join(satirlar)


class Planlayici:
    def __init__(self, llm_istemcisi):
        """
        llm_istemcisi: NVIDIA API'ye çağrı yapan, .tamamla(sistem_prompt, kullanici_mesaji)
        metoduna sahip herhangi bir istemci nesnesi. (ayarlar.py + istemci kodu ayrı çıkarılacak)
        """
        self.llm_istemcisi = llm_istemcisi

    def plan_uret(self, kullanici_mesaji: str, yetenek_katalogu: list[dict], sohbet_gecmisi: list[dict]) -> list[dict]:
        sistem_prompt = SISTEM_PROMPT_SABLONU.replace("{KATALOG}", katalog_metni(yetenek_katalogu))
        # planlayıcıya uzun geçmiş gerekmez: son 4 kayıt, her biri en fazla 300 karakter
        sohbet_gecmisi = [{**g, "icerik": str(g.get("icerik", ""))[:300]} for g in (sohbet_gecmisi or [])[-4:]]

        try:
            ham_yanit = self.llm_istemcisi.tamamla(
                sistem_prompt=sistem_prompt,
                kullanici_mesaji=kullanici_mesaji,
                gecmis=sohbet_gecmisi,
            )
        except Exception as hata:
            logger.error("LLM çağrısı başarısız: %s", hata)
            return []

        plan = self._json_ayikla_ve_dogrula(ham_yanit)
        if plan is None:
            logger.error("LLM'den geçerli plan JSON'u alınamadı: %r", ham_yanit)
            return []

        return plan

    def _json_ayikla_ve_dogrula(self, ham_yanit: str) -> list[dict] | None:
        try:
            plan = json.loads(ham_yanit)
        except json.JSONDecodeError:
            # bazı modeller ```json ... ``` bloğuna sarar, temizleyip tekrar dene
            temiz = ham_yanit.strip().strip("`").removeprefix("json").strip()
            try:
                plan = json.loads(temiz)
            except json.JSONDecodeError:
                return None

        if not isinstance(plan, list):
            return None

        for adim in plan:
            if not all(k in adim for k in ("adim_id", "yetenek", "aksiyon", "param")):
                return None

        return plan

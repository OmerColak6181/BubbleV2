"""
llm_istemcisi.py

Planlayici sınıfının beklediği .tamamla(sistem_prompt, kullanici_mesaji, gecmis)
arayüzünü uygulayan gerçek istemci. arastirma yeteneğindeki _ask_ai() ile
AYNI OpenAI-uyumlu istek deseni kullanılıyor (NVIDIA NIM dahil çoğu sağlayıcı
bu formatı destekliyor) - farklı bir entegrasyon icat etmiyoruz.

Ortam değişkenleri (öncelik sırasıyla):
  PLANLAYICI_API_URL / PLANLAYICI_API_KEY / PLANLAYICI_MODEL   (planlayıcıya özel, opsiyonel)
  AI_API_URL / AI_API_KEY / AI_MODEL                            (genel, .env'de zaten var)

Yani hiçbir yeni .env değişkeni EKLEMEK ZORUNDA DEĞİLSİN - zaten çalışan
AI_API_URL/AI_API_KEY/AI_MODEL otomatik kullanılır. İstersen planlayıcı
için farklı (örn. daha güçlü) bir model kullanmak istediğinde
PLANLAYICI_MODEL vb. ekleyip override edebilirsin.
"""

import logging
import os

import requests

logger = logging.getLogger("cekirdek.llm_istemcisi")


class LLMIstemciHatasi(Exception):
    pass


class NvidiaLLMIstemcisi:
    def _config(self):
        """
        Orijinal masaustu_pet.py'deki _load_ai_config() ile AYNI zincir:
          AI_API_URL   varsayılan: https://openrouter.ai/api/v1/chat/completions
          AI_API_KEY   varsayılan: OPENROUTER_API_KEY
          AI_MODEL     varsayılan: openai/gpt-oss-20b:free
        Planlayıcıya özgü PLANLAYICI_* > RESEARCH_* > yukarıdaki AI_* öncelik sırasıyla.
        """
        openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        ai_api_url = os.environ.get("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions").strip()
        ai_api_key = os.environ.get("AI_API_KEY", "").strip() or openrouter_key
        ai_model = os.environ.get("AI_MODEL", "openai/gpt-oss-20b:free").strip()

        api_url = (os.environ.get("PLANLAYICI_API_URL", "").strip()
                   or os.environ.get("RESEARCH_API_URL", "").strip()
                   or ai_api_url)
        api_key = (os.environ.get("PLANLAYICI_API_KEY", "").strip()
                   or os.environ.get("RESEARCH_API_KEY", "").strip()
                   or ai_api_key)
        model = (os.environ.get("PLANLAYICI_MODEL", "").strip()
                 or os.environ.get("RESEARCH_MODEL", "").strip()
                 or ai_model)
        return api_url, api_key, model

    def tamamla(self, sistem_prompt: str, kullanici_mesaji: str, gecmis: list[dict]) -> str:
        api_url, api_key, model = self._config()
        if not api_url or not api_key or not model:
            raise LLMIstemciHatasi(
                "AI_API_URL / AI_API_KEY / AI_MODEL (.env dosyasında) eksik veya boş - "
                "planlayıcı çalışamaz."
            )

        mesajlar = [{"role": "system", "content": sistem_prompt}]

        # kısa sohbet geçmişini de ekle (gecmis: baglam.son_mesajlar() formatı)
        for gecmis_kaydi in gecmis:
            rol = "assistant" if gecmis_kaydi.get("rol") == "asistan" else "user"
            mesajlar.append({"role": rol, "content": gecmis_kaydi.get("icerik", "")})

        mesajlar.append({"role": "user", "content": kullanici_mesaji})

        payload = {
            "model": model,
            "messages": mesajlar,
            "max_tokens": 600,
            "temperature": 0.2,  # planlama için düşük - tutarlı/deterministik JSON istiyoruz
        }
        headers = {"Authorization": f"Bearer {api_key}"}

        logger.info("LLM isteği -> %s", model)
        try:
            resp = requests.post(api_url, json=payload, headers=headers, timeout=30)
            if resp.status_code != 200:
                logger.error("Planlayıcı LLM hata detayı: %s", resp.text)
            resp.raise_for_status()
            data = resp.json()
            message = data["choices"][0]["message"]
            icerik = message.get("content") or message.get("reasoning")
            if not icerik:
                raise LLMIstemciHatasi("LLM boş yanıt döndü")
            return icerik
        except requests.RequestException as hata:
            raise LLMIstemciHatasi(f"LLM isteği başarısız: {hata}") from hata

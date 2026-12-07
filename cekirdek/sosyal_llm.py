"""
cekirdek/sosyal_llm.py

Paylaşım içeriği için AYRI, daha güçlü model istemcisi (hız önemsiz, kalite önemli).
Bubble'ın konuşma modelinden bağımsızdır; konuşmayı yavaşlatmaz.

Ortam değişkenleri (hepsi opsiyonel):
  SOSYAL_MODEL    virgülle ayrılmış model listesi, soldan sağa denenir (biri hata verirse sıradaki)
  SOSYAL_API_URL  varsayılan: NVIDIA anahtarı varsa NVIDIA NIM, yoksa AI_API_URL
  SOSYAL_API_KEY  varsayılan: NVIDIA_API_KEY, yoksa AI_API_KEY
"""

import logging
import os
import re

import requests

logger = logging.getLogger("cekirdek.sosyal_llm")

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
VARSAYILAN_MODELLER = ["moonshotai/kimi-k3.1-pro", "mistralai/mistral-large-4-1t-a52b",
                       "nvidia/nemotron-3-ultra-550b-a55b", "google/gemma-4-31b-it"]


class SosyalLLMHatasi(Exception):
    pass


class SosyalLLM:
    def __init__(self):
        self.son_model = ""

    def _ayar(self):
        env = os.environ.get
        nvidia = env("NVIDIA_API_KEY", "").strip()
        url = (env("SOSYAL_API_URL", "").strip()
               or (NVIDIA_URL if nvidia else env("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions").strip()))
        anahtar = (env("SOSYAL_API_KEY", "").strip() or nvidia or env("AI_API_KEY", "").strip()
                   or env("OPENROUTER_API_KEY", "").strip())
        ham = env("SOSYAL_MODEL", "").strip()
        if not ham:
            ham = ",".join(VARSAYILAN_MODELLER) if url == NVIDIA_URL else env("AI_MODEL", "openai/gpt-oss-20b:free")
        modeller = [m.strip() for m in ham.split(",") if m.strip()]
        return url, anahtar, modeller

    def uret(self, sistem: str, kullanici: str) -> str:
        url, anahtar, modeller = self._ayar()
        if not anahtar or not modeller:
            raise SosyalLLMHatasi("API anahtarı/model yok (NVIDIA_API_KEY ya da SOSYAL_API_KEY / AI_API_KEY).")
        hatalar = []
        for model in modeller:
            payload = {
                "model": model,
                "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}],
                "max_tokens": 4000,
                "temperature": 0.8,
            }
            try:
                r = requests.post(url, json=payload, headers={"Authorization": f"Bearer {anahtar}"}, timeout=150)
                if r.status_code != 200:
                    hatalar.append(f"{model}: HTTP {r.status_code}")
                    logger.warning("Sosyal LLM %s", hatalar[-1])
                    continue
                icerik = (r.json()["choices"][0]["message"].get("content") or "")
                icerik = re.sub(r"<think>.*?</think>", "", icerik, flags=re.S).strip()
                if not icerik:
                    hatalar.append(f"{model}: boş yanıt")
                    continue
                self.son_model = model
                return icerik
            except Exception as hata:
                hatalar.append(f"{model}: {hata}")
                logger.warning("Sosyal LLM %s", hatalar[-1])
        raise SosyalLLMHatasi("hiçbir model yanıt vermedi: " + " | ".join(hatalar))

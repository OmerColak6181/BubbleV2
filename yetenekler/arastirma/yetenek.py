"""
yetenekler/arastirma/yetenek.py (araştırma yeteneği)

masaustu_pet.py monolitindeki web/araştırma bloğu (_fetch_page_text,
handle_web_command, web_search_duckduckgo, research_topic,
handle_research_command) buraya taşındı.

Davranış birebir korunuyor:
  - "arastir" aksiyonu   <- eski handle_research_command / research_topic
  - "ozetle" aksiyonu    <- eski handle_web_command

Bilinçli tasarım kararı: bu yetenek, genel sohbet için kullanılan
SYSTEM_PROMPT / ask_ai gibi masaustu_pet.py'ye özgü, "pet kişiliği"
içeren fonksiyonlara BAĞLANMIYOR. Kendi hafif AI çağrısını yapıyor -
çünkü yetenekler birbirinden habersiz olmalı (bkz. çekirdek tasarım
tartışması), GUI/persona koduna bağımlı olursa GUI çökünce bu da çöker.
Ortam değişkenleri (RESEARCH_API_URL/KEY/MODEL) aynı .env dosyasından
okunmaya devam ediyor, davranış aynı.
"""

import os
import re
import sys
import urllib.parse
from datetime import datetime

from yetenekler.temel_yetenek import TemelYetenek

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


class ArastirmaYetenegi(TemelYetenek):

    BUBBLE_DIR = os.path.expanduser("~/bubble-klasoru")
    OBSIDIAN_VAULT_PATH = (
        os.environ.get("OBSIDIAN_VAULT_PATH", "").strip()
        or os.path.join(BUBBLE_DIR, "Obsidian Notlarım")
    )

    _DUCKDUCKGO_URL = "https://html.duckduckgo.com/html/"

    _ARASTIRMA_SISTEM_PROMPT = (
        "Sen bir araştırma asistanısın. Verilen kaynak metinlerini kullanarak "
        "Türkçe, tarafsız, akıcı bir yazı yazarsın. Markdown kullanmazsın, "
        "sadece düz metin ve paragraflar halinde yazarsın."
    )
    _OZET_SISTEM_PROMPT = (
        "Sen bir özetleme asistanısın. Verilen web sayfası metnini Türkçe, "
        "net, 3-5 cümlelik bir özete dönüştürürsün. Markdown kullanmazsın."
    )

    # ------------------------------------------------------------------
    # TemelYetenek sözleşmesi

    def manifest(self) -> dict:
        return {
            "isim": "arastirma",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "arastir",
                    "parametreler": {"konu": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "ozetle",
                    "parametreler": {"url": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                # ikisi de parametreli (konu / url) - serbest metin, LLM'e bırakılıyor.
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if not HAS_REQUESTS:
            return self.basarisiz_sonuc("requests kütüphanesi kurulu değil, internet erişimi yok.")

        if aksiyon == "arastir":
            konu = params.get("konu", "").strip()
            if not konu:
                return self.basarisiz_sonuc("hangi konuyu araştıracağımı belirtmelisin.")
            return self._arastir(konu)

        if aksiyon == "ozetle":
            url = params.get("url", "").strip()
            if not url:
                return self.basarisiz_sonuc("özetlenecek bir URL belirtmelisin.")
            return self._ozetle(url)

        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        # İnternet yoksa yetenek tamamen devre dışı - GUI/diğer yetenekler
        # etkilenmez, çekirdek sadece bu yeteneği listeden düşer.
        return HAS_REQUESTS

    # ------------------------------------------------------------------
    # AI çağrısı (masaustu_pet.py'nin genel ask_ai'sinden bağımsız, hafif sürüm)

    def _ai_config(self):
        api_url = (os.environ.get("RESEARCH_API_URL", "").strip()
                   or os.environ.get("AI_API_URL", "").strip())
        api_key = (os.environ.get("RESEARCH_API_KEY", "").strip()
                   or os.environ.get("AI_API_KEY", "").strip())
        model = (os.environ.get("RESEARCH_MODEL", "").strip()
                 or os.environ.get("AI_MODEL", "").strip())
        return api_url, api_key, model

    def _ask_ai(self, sistem_prompt: str, user_message: str, max_tokens: int = 800):
        api_url, api_key, model = self._ai_config()
        if not api_url or not api_key or not model:
            return None
        try:
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": sistem_prompt},
                    {"role": "user", "content": user_message},
                ],
                "max_tokens": max_tokens,
                "temperature": 0.7,
            }
            headers = {"Authorization": f"Bearer {api_key}"}
            resp = requests.post(api_url, json=payload, headers=headers, timeout=30)
            if resp.status_code != 200:
                print(f"[arastirma] AI sağlayıcı hata detayı: {resp.text}", file=sys.stderr)
            resp.raise_for_status()
            data = resp.json()
            message = data["choices"][0]["message"]
            return message.get("content") or message.get("reasoning")
        except Exception as e:
            print(f"[arastirma] AI isteği başarısız: {e}", file=sys.stderr)
            return None

    # ------------------------------------------------------------------
    # web fonksiyonları (masaustu_pet.py'den birebir taşındı)

    def _fetch_page_text(self, url: str, timeout: int = 15) -> str:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; BubblePet/1.0)"}
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        html = resp.text
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            text = soup.get_text(separator="\n")
        except ImportError:
            text = re.sub(r"<script.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<style.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<[^>]+>", " ", text)
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        return "\n".join(lines)

    def _web_search_duckduckgo(self, query: str, max_results: int = 4):
        headers = {"User-Agent": "Mozilla/5.0 (compatible; BubblePet/1.0)"}
        try:
            resp = requests.post(self._DUCKDUCKGO_URL, data={"q": query}, headers=headers, timeout=15)
            resp.raise_for_status()
        except Exception as e:
            print(f"[arastirma] DuckDuckGo arama hatası: {e}", file=sys.stderr)
            return []

        results = []
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.DOTALL):
            url = m.group(1)
            title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            if "uddg=" in url:
                parsed = urllib.parse.urlparse(url)
                real = urllib.parse.parse_qs(parsed.query).get("uddg")
                if real:
                    url = urllib.parse.unquote(real[0])
            if not url.startswith("http"):
                continue
            if any(d in url for d in ("youtube.com", "youtu.be")):
                continue
            results.append((title, url))
            if len(results) >= max_results:
                break
        return results

    # ------------------------------------------------------------------
    # aksiyonlar

    def _arastir(self, topic: str) -> dict:
        results = self._web_search_duckduckgo(topic, max_results=5)
        if not results:
            return self.basarisiz_sonuc("İnternette arama yapamadım (DuckDuckGo'ya ulaşılamadı).")

        sources_text = []
        used_urls = []
        for title, url in results:
            try:
                page_text = self._fetch_page_text(url)
            except Exception as e:
                print(f"[arastirma] {url} indirilemedi: {e}", file=sys.stderr)
                continue
            if len(page_text.strip()) < 80:
                continue
            sources_text.append(f"KAYNAK: {title} ({url})\n{page_text[:2500]}")
            used_urls.append(url)
            if len(sources_text) >= 3:
                break

        if not sources_text:
            return self.basarisiz_sonuc(
                "Kaynakları bulabildim ama içeriklerini okuyamadım — muhtemelen "
                "siteler JavaScript ile yükleniyor."
            )

        combined = "\n\n---\n\n".join(sources_text)
        prompt = (
            f"Aşağıda '{topic}' konusuyla ilgili birkaç web kaynağından alınmış ham "
            "metin var. Bunları kullanarak 400-600 kelimelik bir yazı yaz. "
            "Kaynaklardaki bilgileri kendi cümlelerinle anlat, birebir kopyalama.\n\n"
            + combined
        )
        article = self._ask_ai(self._ARASTIRMA_SISTEM_PROMPT, prompt, max_tokens=1200)
        if not article:
            return self.basarisiz_sonuc("Kaynakları buldum ama yazıyı oluşturamadım (AI isteği başarısız oldu).")

        os.makedirs(self.BUBBLE_DIR, exist_ok=True)
        safe_name = re.sub(r"[^\w\-ğüşıöçĞÜŞİÖÇ ]", "", topic).strip().replace(" ", "_")[:40] or "arastirma"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")
        filename = f"arastirma_{safe_name}_{timestamp}.txt"
        content = f"Konu: {topic}\n\nKaynaklar:\n" + "\n".join(used_urls) + "\n\n" + article

        path = os.path.join(self.BUBBLE_DIR, filename)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        except Exception as e:
            return self.basarisiz_sonuc(f"Yazıyı oluşturdum ama dosyaya kaydedemedim: {e}")

        vault_note = "(Obsidian'a kaydedilemedi)"
        try:
            vault_dir = os.path.join(self.OBSIDIAN_VAULT_PATH, "Araştırmalar")
            os.makedirs(vault_dir, exist_ok=True)
            vault_path = os.path.join(vault_dir, f"{safe_name}_{timestamp}.md")
            with open(vault_path, "w", encoding="utf-8") as f:
                f.write(f"# {topic}\n\n**Kaynaklar:**\n" + "\n".join(f"- {u}" for u in used_urls) + f"\n\n{article}")
            vault_note = "Obsidian'a da kaydedildi"
        except Exception as e:
            print(f"[arastirma] vault'a kaydedilemedi: {e}", file=sys.stderr)

        preview = article[:300] + ("..." if len(article) > 300 else "")
        return self.basarili_sonuc(f"'{filename}' dosyasına kaydettim ✅ (bubble-klasoru + {vault_note})\n\n{preview}")

    def _ozetle(self, url: str) -> dict:
        url = url.rstrip(").,!?")
        try:
            page_text = self._fetch_page_text(url)
        except Exception as e:
            return self.basarisiz_sonuc(f"Siteye ulaşamadım: {e}")

        if len(page_text.strip()) < 80:
            return self.basarisiz_sonuc(
                "Sayfadan yeterli metin çıkaramadım — bu site muhtemelen içeriği "
                "JavaScript ile sonradan yüklüyor."
            )

        snippet = page_text[:6000]
        prompt = f"URL: {url}\n\nMETİN:\n{snippet}"
        summary = self._ask_ai(self._OZET_SISTEM_PROMPT, prompt, max_tokens=600)
        if not summary:
            return self.basarisiz_sonuc("Özetleme başarısız oldu (AI isteği başarısız).")

        os.makedirs(self.BUBBLE_DIR, exist_ok=True)
        timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
        try:
            with open(os.path.join(self.BUBBLE_DIR, "notlar.txt"), "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] {url}\n{summary}\n\n")
        except Exception as e:
            return self.basarili_sonuc(f"Özetledim ama nota kaydedemedim: {e}\n\nÖzet: {summary}")

        return self.basarili_sonuc(f"Özetledim ve nota kaydettim:\n{summary}")

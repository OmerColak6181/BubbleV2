"""
yetenekler/sohbet/yetenek.py

Diğer tüm yetenekler "bir şey yap" (dosya oku, araştır vb.) için var.
Bu yetenek farklı: kullanıcının isteği hiçbir yeteneğin işine
girmiyorsa (selamlaşma, serbest sohbet, soru-cevap, görüş sorma gibi)
gerçek konuşma cevabını BURADA, kendi AI çağrısıyla üretir.

BİLİNÇLİ TASARIM KARARI: Planlayıcı LLM'i SADECE yönlendirme kararı
verir, kullanıcının orijinal mesajını olduğu gibi buraya paslar -
kendi cevabını UYDURMAZ. Asıl konuşma cevabı HER ZAMAN burada üretilir.

SAĞLAYICI ÖNCELİĞİ:
  1. NVIDIA NIM (build.nvidia.com) - NVIDIA_API_KEY doluysa önce bu
     denenir. _NVIDIA_MODEL_ZINCIRI (ya da .env'deki NVIDIA_MODEL, virgülle
     ayrılmış liste) sırayla denenir; kalkan (404/410) model atlanır.
  2. OpenRouter (AI_API_*) - NVIDIA'nın iki denemesi de başarısız/
     tanımsızsa buraya düşülür. AI_MODEL virgülle ayrılmış bir
     öncelik listesi olabilir (OpenRouter'ın resmi "models" fallback
     dizisi) - bkz. aşağıdaki _VARSAYILAN_MODEL_ZINCIRI.

HAFIZA: Hafıza bağlıysa (bubble_baslat.py hafiza_baglan() ile) yapay zekaya sadece o
anki mesaj değil, son konuşma turları, kullanıcı hakkında hatırlananlar ve eski
konuşmalardan ilgili parçalar da gönderilir. Böylece "ne dedin?", "yani?" gibi sorular
neyin kastedildiğini bilerek cevaplanır.

Persona/sistem promptu SOHBET_SISTEM_PROMPT ortam değişkeniyle
override edilebilir - ayarlanmazsa aşağıdaki basit varsayılan kullanılır.
"""

import os
import re
import sys

from yetenekler.temel_yetenek import TemelYetenek

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

_VARSAYILAN_PERSONA = (
    "Sen Bubble'sın, kullanıcının masaüstündeki samimi asistan. Türkçe, kısa, düz metin (markdown yok)."
)

_HAFIZA_TALIMATI = (
    "Önceki konuşmaya ve hatırladıklarına bak; 'yani?', 'devam et' gibi kısa mesajlarda neyi "
    "kastettiğini anla. Bilmediğini uydurma."
)

# Düşünen (reasoning) modeller token'larının bir kısmını iç muhakemeye harcar; sınır
# düşükse cevap boş kalır. SOHBET_MAKS_TOKEN ile değiştirilebilir.
_MAKS_TOKEN = int(os.environ.get("SOHBET_MAKS_TOKEN", "700") or 700)
_DUSUNCE = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.S | re.I)

_GECMIS_ADET = 6          # yapay zekaya gönderilen son mesaj sayısı
_GECMIS_MAKS_KARAKTER = 2500
_BILGI_MAKS = 1200          # hafızadan gelen bağlam bloğu üst sınırı

_NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
# Sırayla denenir; .env'de NVIDIA_MODEL=model1,model2 yazılırsa bu liste yerine o kullanılır.
# NVIDIA modelleri aniden kalkabiliyor (410/404): bir model başarısız olursa sıradaki denenir.
# Listede görünmek çalışmak demek değil; 15.11.2026'da curl ile 200 dönenler:
_NVIDIA_MODEL_ZINCIRI = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/nemotron-3.5-bolt-e4b",
]

# openrouter.ai/api/v1/models üzerinden 23.08.2026'da doğrulanmış ücretsiz
# modeller - zamanla değişebilir, .env'deki AI_MODEL bunu her zaman override eder.
_VARSAYILAN_MODEL_ZINCIRI = [
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
    "z-ai/glm-5.2:free",
]


def _gecmisi_duzenle(mesajlar: list) -> list:
    """Bazı modeller (Gemma vb.) user/assistant sırasının ZORUNLU değişmesini ister.
    Aynı roldeki ardışık mesajları birleştirir, baştaki assistant mesajlarını atar."""
    sonuc = []
    for m in mesajlar:
        if not m["content"]:
            continue
        if sonuc and sonuc[-1]["role"] == m["role"]:
            sonuc[-1]["content"] += "\n" + m["content"]
        else:
            sonuc.append(dict(m))
    while sonuc and sonuc[0]["role"] != "user":
        sonuc.pop(0)
    return sonuc


class SohbetYetenegi(TemelYetenek):

    def __init__(self):
        self.hafiza = None
        self._son_durum = None

    def hafiza_baglan(self, hafiza) -> None:
        self.hafiza = hafiza

    def manifest(self) -> dict:
        return {
            "isim": "sohbet",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "cevap_ver",
                    "parametreler": {"mesaj": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon != "cevap_ver":
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

        if not HAS_REQUESTS:
            return self.basarisiz_sonuc("requests kütüphanesi kurulu değil.")

        kullanici_mesaji = params.get("mesaj", "").strip()
        if not kullanici_mesaji:
            return self.basarisiz_sonuc("boş mesaj - konuşacak bir şey yok.")

        cevap = self._ask_ai(kullanici_mesaji)
        if not cevap:
            return self.basarisiz_sonuc(
                "Sohbet AI'sından cevap alınamadı - NVIDIA_API_KEY ya da "
                "AI_API_URL/AI_API_KEY/AI_MODEL .env dosyasında doğru mu kontrol et."
            )
        return self.basarili_sonuc(cevap)

    def aktif_mi(self) -> bool:
        return HAS_REQUESTS

    # ------------------------------------------------------------------

    def _ask_ai(self, kullanici_mesaji: str):
        sistem_prompt = os.environ.get("SOHBET_SISTEM_PROMPT", "").strip() or _VARSAYILAN_PERSONA
        gecmis = []
        if self.hafiza is not None:
            try:
                sistem_prompt += "\n\n" + _HAFIZA_TALIMATI
                bilgi = self.hafiza.baglam_blogu(kullanici_mesaji, haric_son=_GECMIS_ADET)
                if bilgi:
                    sistem_prompt += "\n\n" + str(bilgi)[:_BILGI_MAKS]
                kayitlar = self.hafiza.son(_GECMIS_ADET, haric=kullanici_mesaji)
                toplam = 0
                for k in reversed(kayitlar):          # en yeniden geriye, karakter sınırına kadar
                    if k["icerik"].lstrip().startswith("⚠"):
                        continue                       # hata mesajları modele gitmesin
                    toplam += len(k["icerik"])
                    if toplam > _GECMIS_MAKS_KARAKTER:
                        break
                    gecmis.insert(0, {"role": "assistant" if k["rol"] == "asistan" else "user",
                                      "content": k["icerik"]})
            except Exception as hata:
                print(f"[sohbet] hafıza okunamadı, hafızasız devam: {hata}", file=sys.stderr)
                gecmis = []
        mesajlar = [{"role": "system", "content": sistem_prompt}] + _gecmisi_duzenle(
            gecmis + [{"role": "user", "content": kullanici_mesaji}])
        return self._saglayicilara_sor(mesajlar, _MAKS_TOKEN)

    def serbest_cevap(self, sistem: str, mesaj: str, maks_token: int = 1500):
        """Hafızasız, personasız tek seferlik çağrı (örn. müzik önerisi JSON'u): verilen
        sistem mesajıyla NVIDIA -> OpenRouter zincirini dener. Cevap metni ya da None döner."""
        if not HAS_REQUESTS:
            return None
        mesajlar = [{"role": "system", "content": sistem}, {"role": "user", "content": mesaj}]
        return self._saglayicilara_sor(mesajlar, maks_token, nvidia_zaman_asimi=45)

    def _saglayicilara_sor(self, mesajlar: list, maks_token: int, nvidia_zaman_asimi: int = 10):
        nvidia_key = os.environ.get("NVIDIA_API_KEY", "").strip()
        if nvidia_key:
            ham_nvidia = os.environ.get("NVIDIA_MODEL", "").strip()
            nvidia_modeller = [m.strip() for m in ham_nvidia.split(",") if m.strip()] or list(_NVIDIA_MODEL_ZINCIRI)
            # kısa zaman aşımı (10sn) - NVIDIA başarısız/yanıtsızsa hızlı
            # vazgeçip bir sonraki modele/OpenRouter'a düşsün
            for model in nvidia_modeller:
                cevap = self._istek_at(
                    _NVIDIA_URL, nvidia_key,
                    {"model": model, "messages": mesajlar, "max_tokens": maks_token, "temperature": 0.8},
                    kaynak=f"NVIDIA ({model})", zaman_asimi=nvidia_zaman_asimi,
                )
                if cevap:
                    return cevap
                if self._son_durum == 429:
                    # aynı anahtarın kotası dolu; diğer NVIDIA modelleri de aynı limite takılır
                    print("[sohbet] NVIDIA 429 (limit), diğer NVIDIA modelleri atlanıyor.", file=sys.stderr)
                    break
                print(f"[sohbet] NVIDIA ({model}) başarısız, sıradaki deneniyor...", file=sys.stderr)
            print("[sohbet] NVIDIA modelleri başarısız oldu, OpenRouter'a düşülüyor...", file=sys.stderr)

        api_url = os.environ.get("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions").strip()
        api_key = (os.environ.get("AI_API_KEY", "").strip()
                   or os.environ.get("OPENROUTER_API_KEY", "").strip())
        ham_model = os.environ.get("AI_MODEL", "").strip()
        model_zinciri = [m.strip() for m in ham_model.split(",") if m.strip()] or list(_VARSAYILAN_MODEL_ZINCIRI)

        if not api_url or not api_key:
            return None
        return self._istek_at(
            api_url, api_key,
            {"models": model_zinciri, "messages": mesajlar, "max_tokens": maks_token, "temperature": 0.8},
            kaynak="OpenRouter",
        )

    def _istek_at(self, url: str, api_key: str, payload: dict, kaynak: str, zaman_asimi: int = 30):
        self._son_durum = None
        print(f"[sohbet] istek -> {kaynak}", file=sys.stderr)
        try:
            headers = {"Authorization": f"Bearer {api_key}"}
            resp = requests.post(url, json=payload, headers=headers, timeout=zaman_asimi)
            self._son_durum = resp.status_code
            if resp.status_code != 200:
                print(f"[sohbet] {kaynak} hata detayı: {resp.text}", file=sys.stderr)
            resp.raise_for_status()
            data = resp.json()
            secim = data["choices"][0]
            icerik = _DUSUNCE.sub("", secim["message"].get("content") or "").strip()
            if not icerik:
                # Modelin iç muhakemesi ("Okay, the user said...") cevap DEĞİLDİR; asla gösterme,
                # bir sonraki modele/sağlayıcıya düş.
                print(f"[sohbet] {kaynak} boş cevap döndü (bitiş nedeni: {secim.get('finish_reason')}); "
                      "muhakeme metni gösterilmeyecek, sıradaki denenecek.", file=sys.stderr)
                return None
            return icerik
        except Exception as e:
            print(f"[sohbet] {kaynak} isteği başarısız: {e}", file=sys.stderr)
            return None

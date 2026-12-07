"""
yetenekler/konu/yetenek.py  (konu modu)

"bubble anatomi iskelet sistemi hakkında konuşacağız, çok detaylı hazırlan"
  -> konuyu alt başlıklara böler, her biri için Wikipedia (HER ZAMAN) + web
     kaynaklarını çeker, parçalayıp embedding'ler, ~/bubble/konular/<konu>/ altına yazar.
  -> konu aktifken sorular sadece bu bilgiden, kaynak göstererek cevaplanır.
  -> kendi metinlerini / dosyalarını konuya ekleyebilirsin.

Aksiyon adlarında alt tire YOK (klavye sorunu): hazirla, ekle, sor, kapat, konular, ac
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

from yetenekler.temel_yetenek import TemelYetenek

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    import vault_qa  # embedding + parçalama burada zaten var, yeniden kullanılıyor
except Exception:
    vault_qa = None

_UA = "BubbleAsistan/1.0 (kisisel proje; masaustu asistan)"
_DDG = "https://html.duckduckgo.com/html/"
_KILIT = threading.Lock()


class KonuYetenegi(TemelYetenek):

    KOK = Path(os.path.expanduser("~/bubble/konular"))
    PARCA_SINIRI = 700          # bir konuda en fazla parça
    SAYFA_KARAKTER = 15000      # web sayfası başına
    WIKI_KARAKTER = 40000       # wikipedia sayfası başına
    TOP_K = 8

    # ------------------------------------------------------------------
    # sözleşme

    def manifest(self) -> dict:
        return {
            "isim": "konu",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {"ad": "hazirla", "parametreler": {"konu": "str", "derinlik": "str"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "ekle", "parametreler": {"metin": "str"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "sor", "parametreler": {"soru": "str"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "kapat", "parametreler": {},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "konular", "parametreler": {},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "ac", "parametreler": {"konu": "str"},
                 "cikti_tipi": "metin", "riskli": False},
            ],
            "hizli_kaliplar": [],
        }

    def aktif_mi(self) -> bool:
        return HAS_REQUESTS

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if not HAS_REQUESTS:
            return self.basarisiz_sonuc("requests kurulu değil.")
        params = params or {}
        try:
            if aksiyon == "hazirla":
                return self._hazirla(params.get("konu", "").strip(), params.get("derinlik", ""))
            if aksiyon == "ekle":
                return self._ekle(params.get("metin", "").strip())
            if aksiyon == "sor":
                return self._sor(params.get("soru", "").strip())
            if aksiyon == "kapat":
                return self._kapat()
            if aksiyon == "konular":
                return self._konular()
            if aksiyon == "ac":
                return self._ac(params.get("konu", "").strip())
        except Exception as e:
            print(f"[konu] {aksiyon} hatası: {e}", file=sys.stderr)
            return self.basarisiz_sonuc(f"konu yeteneği hata verdi: {e}")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    # ------------------------------------------------------------------
    # yardımcılar

    @staticmethod
    def _slug(konu: str) -> str:
        tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
        s = konu.translate(tr).lower()
        s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
        return s[:60] or "konu"

    def _dir(self, slug: str) -> Path:
        return self.KOK / slug

    def _aktif(self):
        f = self.KOK / "aktif.txt"
        try:
            s = f.read_text(encoding="utf-8").strip()
            return s or None
        except Exception:
            return None

    def _aktif_yaz(self, slug):
        self.KOK.mkdir(parents=True, exist_ok=True)
        f = self.KOK / "aktif.txt"
        if slug:
            f.write_text(slug, encoding="utf-8")
        elif f.exists():
            f.unlink()

    def _durum_yaz(self, slug: str, **kw):
        d = self._dir(slug)
        d.mkdir(parents=True, exist_ok=True)
        yol = d / "durum.json"
        try:
            mevcut = json.loads(yol.read_text(encoding="utf-8"))
        except Exception:
            mevcut = {}
        mevcut.update(kw)
        yol.write_text(json.dumps(mevcut, ensure_ascii=False), encoding="utf-8")

    def _durum_oku(self, slug: str) -> dict:
        try:
            return json.loads((self._dir(slug) / "durum.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _veri_oku(self, slug: str) -> dict:
        try:
            return json.loads((self._dir(slug) / "konu.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _veri_yaz(self, slug: str, veri: dict):
        d = self._dir(slug)
        d.mkdir(parents=True, exist_ok=True)
        gecici = d / "konu.json.tmp"
        gecici.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
        os.replace(gecici, d / "konu.json")

    @staticmethod
    def _bildir(mesaj: str):
        try:
            subprocess.Popen(["notify-send", "Bubble", mesaj],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # AI (arastirma yeteneğiyle aynı yapılandırma zinciri)

    def _ai(self, sistem: str, kullanici: str, max_tokens: int = 1200, timeout: int = 60):
        api_url = (os.environ.get("RESEARCH_API_URL", "").strip()
                   or os.environ.get("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions").strip())
        api_key = (os.environ.get("RESEARCH_API_KEY", "").strip()
                   or os.environ.get("AI_API_KEY", "").strip()
                   or os.environ.get("OPENROUTER_API_KEY", "").strip())
        model = (os.environ.get("RESEARCH_MODEL", "").strip()
                 or os.environ.get("AI_MODEL", "openai/gpt-oss-20b:free").strip())
        if not (api_url and api_key and model):
            return None
        try:
            r = requests.post(
                api_url,
                json={"model": model,
                      "messages": [{"role": "system", "content": sistem},
                                   {"role": "user", "content": kullanici}],
                      "max_tokens": max_tokens, "temperature": 0.3},
                headers={"Authorization": f"Bearer {api_key}"}, timeout=timeout)
            if r.status_code != 200:
                print(f"[konu] AI hata: {r.text[:300]}", file=sys.stderr)
            r.raise_for_status()
            m = r.json()["choices"][0]["message"]
            return m.get("content") or m.get("reasoning")
        except Exception as e:
            print(f"[konu] AI isteği başarısız: {e}", file=sys.stderr)
            return None

    # ------------------------------------------------------------------
    # kaynak toplama

    def _altbasliklar(self, konu: str, n: int) -> list:
        cevap = self._ai(
            "Sadece JSON dizisi döndür, başka hiçbir şey yazma.",
            f"'{konu}' konusunu ayrıntılı çalışmak için birbirinden farklı {n} alt başlık "
            f"öner (kısa, Türkçe). Örnek biçim: [\"başlık 1\", \"başlık 2\"]",
            max_tokens=500, timeout=40)
        if cevap:
            m = re.search(r"\[.*\]", cevap, re.DOTALL)
            if m:
                try:
                    liste = [str(x).strip() for x in json.loads(m.group(0)) if str(x).strip()]
                    if liste:
                        return liste[:n]
                except Exception:
                    pass
        yedek = ["tanım ve genel bilgi", "yapı", "işlev", "hastalıklar ve bozukluklar",
                 "tarihçe", "örnekler", "güncel gelişmeler", "ilgili kavramlar"]
        return yedek[:n]

    def _wiki(self, sorgu: str, dil: str):
        """(baslik, url, metin) ya da None. Wikipedia API - HTML kazıma yok."""
        api = f"https://{dil}.wikipedia.org/w/api.php"
        h = {"User-Agent": _UA}
        try:
            r = requests.get(api, params={"action": "query", "list": "search",
                                          "srsearch": sorgu, "srlimit": 1, "format": "json"},
                             headers=h, timeout=15)
            r.raise_for_status()
            sonuc = r.json()["query"]["search"]
            if not sonuc:
                return None
            baslik = sonuc[0]["title"]
            r2 = requests.get(api, params={"action": "query", "prop": "extracts",
                                           "explaintext": 1, "redirects": 1,
                                           "titles": baslik, "format": "json"},
                              headers=h, timeout=20)
            r2.raise_for_status()
            sayfalar = r2.json()["query"]["pages"]
            metin = next(iter(sayfalar.values())).get("extract", "") or ""
            if len(metin.strip()) < 200:
                return None
            url = f"https://{dil}.wikipedia.org/wiki/" + urllib.parse.quote(baslik.replace(" ", "_"))
            return baslik, url, metin[: self.WIKI_KARAKTER]
        except Exception as e:
            print(f"[konu] wikipedia ({dil}) hatası: {e}", file=sys.stderr)
            return None

    def _ddg(self, sorgu: str, n: int = 3) -> list:
        try:
            r = requests.post(_DDG, data={"q": sorgu}, headers={"User-Agent": _UA}, timeout=15)
            r.raise_for_status()
        except Exception as e:
            print(f"[konu] DuckDuckGo hatası: {e}", file=sys.stderr)
            return []
        sonuc = []
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.DOTALL):
            url = m.group(1)
            baslik = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            if "uddg=" in url:
                real = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("uddg")
                if real:
                    url = urllib.parse.unquote(real[0])
            if not url.startswith("http"):
                continue
            if any(d in url for d in ("youtube.com", "youtu.be", "wikipedia.org")):
                continue
            sonuc.append((baslik, url))
            if len(sonuc) >= n:
                break
        return sonuc

    def _sayfa(self, url: str) -> str:
        r = requests.get(url, headers={"User-Agent": _UA}, timeout=15)
        r.raise_for_status()
        html = r.text
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "html.parser")
            for t in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
                t.decompose()
            metin = soup.get_text(separator="\n")
        except ImportError:
            metin = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)
            metin = re.sub(r"<[^>]+>", " ", metin)
        satirlar = [s.strip() for s in metin.splitlines() if len(s.strip()) > 1]
        return "\n".join(satirlar)[: self.SAYFA_KARAKTER]

    # ------------------------------------------------------------------
    # parçalama + embedding

    def _parcala(self, metin: str) -> list:
        if vault_qa is not None:
            return vault_qa._chunk_text(metin)
        paras = [p.strip() for p in re.split(r"\n\s*\n|\n", metin) if p.strip()]
        out, buf = [], ""
        for p in paras:
            if len(buf) + len(p) < 1500:
                buf = (buf + "\n" + p).strip()
            else:
                if buf:
                    out.append(buf)
                buf = p
        if buf:
            out.append(buf)
        return out

    def _anahtar(self):
        if vault_qa is None:
            return None
        try:
            return vault_qa._load_gemini_key()
        except Exception:
            return None

    def _vektor(self, metin: str, anahtar, sorgu: bool = False):
        if not (vault_qa and anahtar):
            return None
        return vault_qa._embed(metin, anahtar,
                               task_type="RETRIEVAL_QUERY" if sorgu else "RETRIEVAL_DOCUMENT")

    def _parcalari_ekle(self, veri: dict, kaynak_id: int, metin: str, anahtar):
        sayac = 0
        for p in self._parcala(metin):
            if len(veri["parcalar"]) >= self.PARCA_SINIRI:
                break
            veri["parcalar"].append({"kaynak": kaynak_id, "text": p,
                                     "embedding": self._vektor(p, anahtar)})
            sayac += 1
            if anahtar:
                time.sleep(0.3)
        return sayac

    # ------------------------------------------------------------------
    # aksiyonlar

    def _hazirla(self, konu: str, derinlik: str) -> dict:
        if not konu:
            return self.basarisiz_sonuc("hangi konuyu hazırlayacağımı söylemelisin.")
        d = (derinlik or "").lower()
        if "çok" in d or "cok" in d:
            n_alt, seviye = 14, "çok detaylı"
        elif "detay" in d:
            n_alt, seviye = 8, "detaylı"
        else:
            n_alt, seviye = 5, "normal"

        slug = self._slug(konu)
        if self._durum_oku(slug).get("asama") == "calisiyor":
            return self.basarili_sonuc(f"'{konu}' zaten hazırlanıyor, bitince haber veririm.")

        self._aktif_yaz(slug)
        self._durum_yaz(slug, konu=konu, asama="calisiyor", ilerleme="başlıyor",
                        baslangic=datetime.now().isoformat(timespec="seconds"))
        threading.Thread(target=self._hazirla_is, args=(konu, slug, n_alt, seviye),
                         daemon=True).start()
        return self.basarili_sonuc(
            f"'{konu}' için {seviye} araştırma başladı (Wikipedia + web). "
            "Arka planda çalışıyor, bitince bildirim gelecek. "
            "Bu arada kendi notlarını ekleyebilirsin.")

    def _hazirla_is(self, konu: str, slug: str, n_alt: int, seviye: str):
        try:
            alt = self._altbasliklar(konu, n_alt)
            sorgular = [konu] + [f"{konu} {a}" for a in alt]
            anahtar = self._anahtar()

            veri = {"konu": konu, "olusturma": datetime.now().isoformat(timespec="seconds"),
                    "kaynaklar": [], "parcalar": []}
            gorulen_url, gorulen_baslik = set(), set()

            def kaynak_ekle(baslik, url, tur, metin):
                kid = len(veri["kaynaklar"])
                veri["kaynaklar"].append({"id": kid, "baslik": baslik, "url": url, "tur": tur})
                return self._parcalari_ekle(veri, kid, metin, anahtar)

            # 1) Wikipedia: ana konu için ZORUNLU (tr, yoksa en); alt başlıklar için de
            wiki_var = False
            for i, s in enumerate(sorgular):
                self._durum_yaz(slug, ilerleme=f"Wikipedia {i + 1}/{len(sorgular)}")
                bulundu = None
                for dil in (("tr", "en") if i == 0 else ("tr",)):
                    bulundu = self._wiki(s, dil)
                    if bulundu:
                        break
                if not bulundu:
                    continue
                baslik, url, metin = bulundu
                if baslik in gorulen_baslik:
                    continue
                gorulen_baslik.add(baslik)
                gorulen_url.add(url)
                kaynak_ekle(f"Wikipedia: {baslik}", url, "wikipedia", metin)
                wiki_var = True

            # 2) web sayfaları
            for i, s in enumerate(sorgular):
                self._durum_yaz(slug, ilerleme=f"web {i + 1}/{len(sorgular)}")
                if len(veri["parcalar"]) >= self.PARCA_SINIRI:
                    break
                for baslik, url in self._ddg(s, 3):
                    if url in gorulen_url:
                        continue
                    gorulen_url.add(url)
                    try:
                        metin = self._sayfa(url)
                    except Exception as e:
                        print(f"[konu] {url} indirilemedi: {e}", file=sys.stderr)
                        continue
                    if len(metin) < 400:
                        continue
                    kaynak_ekle(baslik or url, url, "web", metin)

            # kullanıcının bu arada eklediği parçaları kaybetme
            with _KILIT:
                eski = self._veri_oku(slug)
                for k in eski.get("kaynaklar", []):
                    if k.get("tur") == "kendi":
                        yeni_id = len(veri["kaynaklar"])
                        veri["kaynaklar"].append({**k, "id": yeni_id})
                        for p in eski.get("parcalar", []):
                            if p.get("kaynak") == k["id"]:
                                veri["parcalar"].append({**p, "kaynak": yeni_id})
                self._veri_yaz(slug, veri)

            self._durum_yaz(slug, asama="hazir", ilerleme="bitti",
                            kaynak_sayisi=len(veri["kaynaklar"]),
                            parca_sayisi=len(veri["parcalar"]),
                            embedding=bool(anahtar), wikipedia=wiki_var)
            ek = "" if wiki_var else " (Wikipedia'da bulamadım)"
            self._bildir(f"'{konu}' hazır: {len(veri['kaynaklar'])} kaynak, "
                         f"{len(veri['parcalar'])} parça{ek}.")
        except Exception as e:
            print(f"[konu] hazırlama hatası: {e}", file=sys.stderr)
            self._durum_yaz(slug, asama="hata", ilerleme=str(e))
            self._bildir(f"'{konu}' hazırlanamadı: {e}")

    def _ekle(self, metin: str) -> dict:
        slug = self._aktif()
        if not slug:
            return self.basarisiz_sonuc("aktif konu yok. Önce bir konu hazırlat ya da aç.")
        if not metin:
            return self.basarisiz_sonuc("eklenecek metin ya da dosya yolu boş.")

        baslik = f"Benim notum ({datetime.now().strftime('%d.%m.%Y %H:%M')})"
        yol = Path(os.path.expanduser(metin.strip().strip("\"'")))
        if len(metin) < 400 and yol.is_file():
            baslik = f"Benim dosyam: {yol.name}"
            try:
                if yol.suffix.lower() == ".pdf":
                    from pypdf import PdfReader
                    metin = "\n\n".join((p.extract_text() or "") for p in PdfReader(str(yol)).pages)
                else:
                    metin = yol.read_text(encoding="utf-8", errors="ignore")
            except Exception as e:
                return self.basarisiz_sonuc(f"dosyayı okuyamadım: {e}")
        if len(metin.strip()) < 20:
            return self.basarisiz_sonuc("eklenecek içerik çok kısa.")

        anahtar = self._anahtar()
        yeni_parcalar = [{"text": p, "embedding": self._vektor(p, anahtar)}
                         for p in self._parcala(metin)]
        with _KILIT:
            veri = self._veri_oku(slug) or {"konu": slug, "kaynaklar": [], "parcalar": []}
            kid = len(veri["kaynaklar"])
            veri["kaynaklar"].append({"id": kid, "baslik": baslik, "url": "", "tur": "kendi"})
            for p in yeni_parcalar:
                veri["parcalar"].append({**p, "kaynak": kid})
            self._veri_yaz(slug, veri)
        return self.basarili_sonuc(f"'{baslik}' konuya eklendi ({len(yeni_parcalar)} parça).")

    def _ara(self, soru: str, veri: dict, k: int):
        parcalar = veri.get("parcalar", [])
        anahtar = self._anahtar()
        q = self._vektor(soru, anahtar, sorgu=True) if anahtar else None
        skorlu = []
        if q:
            for p in parcalar:
                if p.get("embedding"):
                    skorlu.append((vault_qa._cosine(q, p["embedding"]), p))
        if not skorlu:  # embedding yok -> kelime örtüşmesi (ilk 5 harf, Türkçe ekler için)
            kok = {w[:5] for w in re.findall(r"\w+", soru.lower()) if len(w) > 2}
            for p in parcalar:
                kelimeler = {w[:5] for w in re.findall(r"\w+", p["text"].lower())}
                skor = len(kok & kelimeler)
                if skor:
                    skorlu.append((skor, p))
        skorlu.sort(key=lambda x: -x[0])
        return [p for _, p in skorlu[:k]]

    def _sor(self, soru: str) -> dict:
        slug = self._aktif()
        if not slug:
            return self.basarisiz_sonuc("aktif konu yok.")
        if not soru:
            return self.basarisiz_sonuc("soru boş.")
        durum = self._durum_oku(slug)
        veri = self._veri_oku(slug)
        if not veri.get("parcalar"):
            if durum.get("asama") == "calisiyor":
                return self.basarili_sonuc(
                    f"Konu hâlâ hazırlanıyor ({durum.get('ilerleme', '')}). Bitince bildirim gelecek.")
            return self.basarisiz_sonuc("bu konuda henüz bilgi yok.")

        secilen = self._ara(soru, veri, self.TOP_K)
        if not secilen:
            return self.basarili_sonuc("Bu soruyla ilgili hiçbir şey bulamadım konudaki kaynaklarda.")

        # --- token bütçesi (Groq ücretsiz: 8000 TPM, cevap payı dahil) ---
        BUTCE = 9000          # kaynak metni için toplam karakter
        PARCA_MAX = 1800      # tek parçada en fazla karakter

        kaynaklar = {k["id"]: k for k in veri["kaynaklar"]}
        blok, kullanilan, toplam = [], [], 0
        for p in secilen:
            kid = p["kaynak"]
            metin = p["text"][:PARCA_MAX]
            if toplam + len(metin) > BUTCE:
                break
            toplam += len(metin)
            if kid not in kullanilan:
                kullanilan.append(kid)
            no = kullanilan.index(kid) + 1
            k = kaynaklar.get(kid, {})
            etiket = "KENDİ NOTUM" if k.get("tur") == "kendi" else k.get("baslik", "")
            blok.append(f"[{no}] ({etiket})\n{metin}")

        sistem = (
            "Sen bir ders/konu asistanısın. SADECE verilen kaynak parçalarına dayanarak Türkçe, "
            "açık ve detaylı cevap ver. Kaynaklarda olmayan bilgiyi uydurma; yetersizse bunu açıkça "
            "söyle. Kullanıcının kendi notu ('KENDİ NOTUM') ile internet kaynağı çelişirse ikisini de "
            "belirt. Cümle sonlarına kaynak numarası koy, örn. [1]. Markdown kullanma."
        )
        cevap = self._ai(sistem, f"KONU: {veri.get('konu', slug)}\n\nKAYNAKLAR:\n\n"
                                 + "\n\n".join(blok) + f"\n\nSORU: {soru}",
                         max_tokens=1000, timeout=90)
        if not cevap:
            return self.basarisiz_sonuc("cevabı oluşturamadım (AI isteği başarısız).")

        kaynak_satirlari = []
        for i, kid in enumerate(kullanilan, 1):
            k = kaynaklar.get(kid, {})
            kaynak_satirlari.append(f"[{i}] {k.get('baslik', '')} {k.get('url', '')}".strip())
        return self.basarili_sonuc(cevap.strip() + "\n\nKaynaklar:\n" + "\n".join(kaynak_satirlari))

    def _kapat(self) -> dict:
        slug = self._aktif()
        self._aktif_yaz(None)
        return self.basarili_sonuc("Konu modundan çıktım." if slug else "Zaten aktif konu yoktu.")

    def _konular(self) -> dict:
        if not self.KOK.exists():
            return self.basarili_sonuc("Henüz hazırlanmış konu yok.")
        aktif = self._aktif()
        satirlar = []
        for d in sorted(p for p in self.KOK.iterdir() if p.is_dir()):
            dur = self._durum_oku(d.name)
            ad = dur.get("konu", d.name)
            isaret = " (aktif)" if d.name == aktif else ""
            satirlar.append(f"- {ad}{isaret}: {dur.get('asama', '?')}, "
                            f"{dur.get('kaynak_sayisi', 0)} kaynak")
        return self.basarili_sonuc("\n".join(satirlar) or "Henüz hazırlanmış konu yok.")

    def _ac(self, konu: str) -> dict:
        if not konu or not self.KOK.exists():
            return self.basarisiz_sonuc("hangi konuyu açacağımı söylemelisin.")
        hedef = self._slug(konu)
        adaylar = [d.name for d in self.KOK.iterdir() if d.is_dir() and (hedef in d.name or d.name in hedef)]
        if not adaylar:
            return self.basarisiz_sonuc(f"'{konu}' diye hazırlanmış bir konu bulamadım.")
        self._aktif_yaz(adaylar[0])
        ad = self._durum_oku(adaylar[0]).get("konu", adaylar[0])
        return self.basarili_sonuc(f"'{ad}' konusu açıldı, soru sorabilirsin.")

"""
yetenekler/medya/yetenek.py

Şarkı / video / site açma. Tam ad gerekmez: YouTube'da arar, en yakın sonucu
seçer ve doğrudan o videoyu Firefox'ta açar. Onay istemez.
Gereken: yt-dlp (PATH'te) ve firefox.
"""

import difflib
import json
import shutil
import subprocess
import urllib.parse

from yetenekler.temel_yetenek import TemelYetenek

# Söylenişi bozuk gelebilen sık siteler: takma ad -> adres
_SITELER = {
    "youtube": "https://www.youtube.com", "yutub": "https://www.youtube.com",
    "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "gıthab": "https://github.com",
    "whatsapp": "https://web.whatsapp.com", "twitter": "https://x.com",
    "x": "https://x.com", "instagram": "https://www.instagram.com",
    "reddit": "https://www.reddit.com", "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com", "vikipedi": "https://tr.wikipedia.org",
    "wikipedia": "https://tr.wikipedia.org", "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai", "twitch": "https://www.twitch.tv",
    "sahibinden": "https://www.sahibinden.com", "trendyol": "https://www.trendyol.com",
    "hepsiburada": "https://www.hepsiburada.com", "e devlet": "https://www.turkiye.gov.tr",
    "edevlet": "https://www.turkiye.gov.tr", "obs": "https://obs.duzce.edu.tr",
}


class MedyaYetenegi(TemelYetenek):

    def manifest(self) -> dict:
        return {
            "isim": "medya",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "sarki_ac",
                    "parametreler": {"sorgu": "str (şarkı adı/sanatçı, kullanıcının söylediği gibi AYNEN; tam doğru olması şart değil, en yakın şarkı açılır)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "video_ac",
                    "parametreler": {"sorgu": "str (video konusu/adı, kullanıcının söylediği gibi AYNEN)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "site_ac",
                    "parametreler": {"ad": "str (site adı ya da adresi; yazımı bozuk olabilir, en yakın site açılır)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        p = params or {}
        try:
            if aksiyon in ("sarki_ac", "video_ac"):
                sorgu = str(p.get("sorgu") or "").strip()
                if not sorgu:
                    return self.basarisiz_sonuc("ne açacağımı anlayamadım (sorgu boş).")
                return self._video_ac(sorgu, sarki=(aksiyon == "sarki_ac"))
            if aksiyon == "site_ac":
                ad = str(p.get("ad") or "").strip()
                if not ad:
                    return self.basarisiz_sonuc("hangi siteyi açacağımı anlayamadım.")
                return self._site_ac(ad)
        except Exception as hata:
            return self.basarisiz_sonuc(f"medya işlemi başarısız: {hata}")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    # ------------------------------------------------------------------

    def _firefox_ac(self, url: str) -> None:
        # Firefox zaten açıksa yeni sekmede açar.
        komut = "firefox" if shutil.which("firefox") else "xdg-open"
        subprocess.Popen([komut, url], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)

    def _ara(self, sorgu: str, adet: int = 6) -> list:
        if not shutil.which("yt-dlp"):
            raise RuntimeError("yt-dlp kurulu değil (pip install yt-dlp).")
        cikti = subprocess.run(
            ["yt-dlp", "--flat-playlist", "--dump-json", "--no-warnings",
             f"ytsearch{adet}:{sorgu}"],
            capture_output=True, text=True, timeout=30,
        )
        sonuclar = []
        for satir in cikti.stdout.splitlines():
            try:
                sonuclar.append(json.loads(satir))
            except ValueError:
                continue
        return sonuclar

    @staticmethod
    def _en_yakin(sorgu: str, sonuclar: list, sarki: bool) -> dict:
        """Başlık benzerliği + YouTube sırası; şarkıda çok uzun videolar elenir."""
        adaylar = sonuclar
        uzun_ister = any(k in sorgu.lower() for k in
                         ("film", "dizi", "bölüm", "bolum", "full", "belgesel", "maç", "mac", "konser", "podcast"))
        if sarki and not uzun_ister:
            kisa = [s for s in sonuclar if 60 <= (s.get("duration") or 0) <= 900]
            adaylar = kisa or sonuclar
        q = sorgu.lower()
        en_iyi, en_puan = adaylar[0], -1.0
        for sira, s in enumerate(adaylar):
            baslik = (s.get("title") or "").lower()
            puan = difflib.SequenceMatcher(None, q, baslik).ratio() - 0.04 * sira
            if puan > en_puan:
                en_iyi, en_puan = s, puan
        return en_iyi

    def _video_ac(self, sorgu: str, sarki: bool) -> dict:
        sonuclar = self._ara(sorgu)
        if not sonuclar:
            # Sonuç yoksa en azından arama sayfasını aç.
            url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(sorgu)
            self._firefox_ac(url)
            return self.basarili_sonuc(f"'{sorgu}' için sonuç bulamadım, YouTube aramasını açtım.")
        secilen = self._en_yakin(sorgu, sonuclar, sarki)
        vid = secilen.get("id")
        self._firefox_ac(f"https://www.youtube.com/watch?v={vid}")
        baslik = secilen.get("title") or vid
        return self.basarili_sonuc(f"Açıyorum: {baslik}")

    def _site_ac(self, ad: str) -> dict:
        ham = ad.lower().strip()
        if "." in ham and " " not in ham:  # zaten adres gibi
            url = ham if ham.startswith("http") else "https://" + ham
            self._firefox_ac(url)
            return self.basarili_sonuc(f"Açıyorum: {url}")
        anahtar = difflib.get_close_matches(ham, list(_SITELER), n=1, cutoff=0.7)
        if anahtar:
            url = _SITELER[anahtar[0]]
            self._firefox_ac(url)
            return self.basarili_sonuc(f"Açıyorum: {url}")
        # Tanımadıysak Google'da arat (yazımı bozuk site adı için de işe yarar).
        url = "https://www.google.com/search?q=" + urllib.parse.quote(ad)
        self._firefox_ac(url)
        return self.basarili_sonuc(f"'{ad}' sitesini tanımadım, Google'da aratıyorum.")

    def aktif_mi(self) -> bool:
        return True

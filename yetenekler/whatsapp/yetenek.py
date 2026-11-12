"""
yetenekler/whatsapp/yetenek.py

Senin whatsapp-bubble/index.js (whatsapp-web.js tabanlı Node.js köprüsü,
127.0.0.1:8767) sunucusuna HTTP istekleri atan yetenek. Node tarafı
tamamen senin yazdığın haliyle korunuyor - burada hiçbir şey
değiştirmiyoruz, sadece çekirdeğin ona standart calistir() sözleşmesi
üzerinden erişmesini sağlıyoruz (dosya/arastirma yetenekleriyle aynı
desen: her aksiyon kendi HTTP isteğini kendi atıyor, hata durumunda
anlaşılır bir Türkçe mesajla basarisiz_sonuc dönüyor).

ÖNKOŞUL: node index.js (whatsapp-bubble klasöründe) ayrıca ve sürekli
çalışıyor olmalı - bu yetenek onu başlatmaz, sadece onunla konuşur.
Bağlantı kurulamazsa (köprü kapalıysa) anlaşılır bir hata döner,
çekirdeği çökertmez.

Taban URL, WHATSAPP_BRIDGE_URL ortam değişkeniyle override edilebilir
(varsayılan: index.js'deki SEND_SERVER_PORT ile birebir eşleşen
http://127.0.0.1:8767).

mesaj_gonder RİSKLİ DEĞİL olarak işaretli - kullanıcı bunu bilinçli
olarak istedi (dosya.sil gibi onay istemeden direkt gönderiyor).
"""

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from yetenekler.temel_yetenek import TemelYetenek

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

_VARSAYILAN_URL = "http://127.0.0.1:8766"
_ZAMAN_ASIMI = 10


_VARSAYILAN_ARSIV = (Path.home() / "Projeler" / "Bubble" / "masaustu-pet" / "whatsapp-bubble" / "arsiv")
_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})
_GENEL_KELIMELER = {"grup", "grubu", "grubun", "grubunda", "grubundaki", "grubuna", "sohbet", "sohbeti",
                    "sohbetinde", "sohbetim", "kisi", "kisisi", "ile", "ve", "bizim", "benim"}

_SISTEM_SORU = """Sen kullanıcının WhatsApp sohbet arşivini okuyan bir asistansın. Sana bir sohbetin (kişi ya da grup) mesajları verilecek.
KURALLAR:
- SADECE verilen mesajlara dayan. Mesajlarda olmayan hiçbir şeyi uydurma; emin değilsen "mesajlardan net anlaşılmıyor" de.
- Soruyla ilgili her bilgiyi AYRINTILI ver: kim yazdı, hangi gün/saat, ne istedi ya da ne dedi (kısa alıntıyla), varsa son teslim tarihi, istenen belge/dosya adı.
- Mesajlar "[GG.AA SS:DD] Yazan: metin" biçimindedir. Tarihleri aynen kullan.
- "[belge: ad]" etiketli satırlar paylaşılan dosyalardır, "[görsel]" resimlerdir (içeriği görülemez), "[ses kaydı]" dinlenemez.
- Cevap Türkçe, düzenli ve madde madde olsun. İlgili hiçbir şey yoksa bunu açıkça söyle."""

_SISTEM_HARITA = """Aşağıdaki WhatsApp mesaj parçasından, verilen GÖREVLE ilgili bilgileri çıkar.
Her madde tek satır: "[GG.AA SS:DD] Yazan — ne dedi/istedi (kısa alıntı), varsa son tarih / belge adı".
Sadece mesajlarda yazanları kullan, yorum ekleme, uydurma. İlgili hiçbir şey yoksa yalnızca YOK yaz."""

_SISTEM_OZET = """Sen kullanıcının WhatsApp sohbet arşivini okuyan bir asistansın. Sohbetin mesajlarına bakarak kullanıcının bu kişi/grubu tanımasına yardım et.
SADECE mesajlara dayan, uydurma. Türkçe ve düzenli yaz. Şu başlıklarla:
1) Bu sohbet kim(ler)le ve genel olarak ne hakkında (2-3 cümle)
2) Sık konuşulan konular (madde madde, her biri için örnek ve tarih)
3) Grupsa en aktif kişiler ve ne yaptıkları / rolleri (mesajlardan anlaşılıyorsa)
4) Kullanıcının yapması gereken ya da bekleyen şeyler, önemli tarihler, istenen belgeler
5) Dikkat çeken diğer bilgiler
Bilgi yoksa o başlığa "mesajlardan anlaşılmıyor" yaz."""


def _fold(t) -> str:
    return str(t or "").translate(_FOLD).lower()


def _tam_sayi(v, varsayilan, alt, ust):
    try:
        return max(alt, min(ust, int(float(v))))
    except (TypeError, ValueError):
        return varsayilan


def _vault_whatsapp_klasoru() -> Path:
    kok = Path(os.environ.get("BUBBLE_OBSIDIAN_VAULT", "").strip()
               or (Path.home() / "Belgeler" / "Obsidian Notes" / "Notlar"))
    if not kok.exists():
        kok = Path.home() / ".cache" / "masaustu-pet" / "notlar_md"
    return kok / "Bubble" / "WhatsApp"


class _SohbetZekasi:
    """Sohbet arşivini (arsiv/*.json, her sohbet ayrı dosya) okuyup sorulara cevap verir.
    Arşiv dosyalarını DOĞRUDAN okur - node köprüsü kapalıyken de çalışır."""

    TEK_CAGRI_SINIRI = 14000   # karakter: bunun altı tek LLM çağrısı
    PARCA_BOYUTU = 11000
    EN_FAZLA_PARCA = 8

    def __init__(self, simdi_fn=time.time):
        self._simdi = simdi_fn
        self._onbellek = {}

    # ---------------- arşiv ----------------

    def arsiv_dizini(self) -> Path:
        return Path(os.environ.get("WHATSAPP_ARSIV_DIZINI", "").strip() or _VARSAYILAN_ARSIV)

    def sohbetler(self) -> list:
        sonuc = []
        try:
            dosyalar = sorted(self.arsiv_dizini().glob("*.json"))
        except OSError:
            return []
        for yol in dosyalar:
            try:
                mt = yol.stat().st_mtime
                kayit = self._onbellek.get(yol)
                if kayit is None or kayit[0] != mt:
                    kayit = (mt, json.loads(yol.read_text(encoding="utf-8")))
                    self._onbellek[yol] = kayit
                if isinstance(kayit[1].get("mesajlar"), list):
                    sonuc.append(kayit[1])
            except Exception:
                continue
        return sonuc

    @staticmethod
    def _token_eslesir(t, ad, ad_tokenlari) -> bool:
        # "ensarla/ensara" gibi ekli söyleyişler için: kayıtlı adın bir sözcüğü tokenin başında olabilir
        return t in ad or any(len(x) >= 3 and t.startswith(x) for x in ad_tokenlari)

    def bul(self, ad: str):
        """-> (sohbet | None, hata_metni | None)"""
        sohbetler = self.sohbetler()
        if not sohbetler:
            return None, f"WhatsApp arşivi boş ya da bulunamadı (klasör: {self.arsiv_dizini()})."
        q = re.sub(r"['’]\w*", "", _fold(ad))
        tokenlar = [t for t in re.findall(r"\w+", q)
                    if (len(t) >= 2 or t.isdigit()) and t not in _GENEL_KELIMELER]
        if not tokenlar:
            return None, "Hangi sohbet? Kişinin ya da grubun adını söyle."
        grup_istendi = bool(re.search(r"\bgrup", q))
        puanli = []
        for s in sohbetler:
            n = _fold(s.get("isim", ""))
            n_tok = re.findall(r"\w+", n)
            if n.strip() == q.strip():
                puan = 100
            elif all(self._token_eslesir(t, n, n_tok) for t in tokenlar):
                # adın ne kadarını kapsıyorsa o kadar yüksek ("sınıf" -> "Sınıf Duyuruları" > "10-A Sınıf Grubu")
                puan = 60 + 10 * len(set(tokenlar)) / max(1, len(n_tok))
            else:
                continue
            if grup_istendi and s.get("grup"):
                puan += 5
            puanli.append((puan, s))
        if not puanli:
            return None, f'"{ad}" adında bir WhatsApp sohbeti bulamadım.'
        puanli.sort(key=lambda x: (x[0], len(x[1]["mesajlar"])), reverse=True)
        yakin = [s for p, s in puanli if puanli[0][0] - p < 5]
        if len(yakin) > 1:
            return None, ("Birden fazla sohbet eşleşti: " + ", ".join(s.get("isim", "?") for s in yakin[:6])
                          + ". Hangisini kastettin?")
        return puanli[0][1], None

    # ---------------- zaman penceresi / metin ----------------

    def _gun_coz(self, gun, soru: str):
        """-> (gün, belirli_mi). Planlayıcı gün verdiyse ya da soruda belirtildiyse belirli."""
        if gun not in (None, ""):
            return _tam_sayi(gun, 14, 1, 365), True
        q = _fold(soru)
        m = re.search(r"son\s+(\d+)\s*gun", q) or re.search(r"(\d+)\s*gun", q)
        if m:
            return _tam_sayi(m[1], 14, 1, 365), True
        if re.search(r"\bbugun\b", q):
            return 1, True
        if re.search(r"\bdun\b", q):
            return 2, True
        if re.search(r"gecen hafta", q):
            return 14, True
        if re.search(r"\bhafta\b", q):
            return 7, True
        if re.search(r"\bay\b|\baylik\b", q):
            return 31, True
        return 14, False

    def _pencere(self, sohbet: dict, gun: int, belirli: bool):
        def al(g):
            sinir = self._simdi() - g * 86400
            return [m for m in sohbet["mesajlar"] if m.get("zaman", 0) >= sinir]
        mesajlar = al(gun)
        if not belirli:  # süre belirtilmediyse ve az mesaj varsa pencereyi genişlet
            for genis in (60, 180):
                if len(mesajlar) >= 15:
                    break
                gun, mesajlar = genis, al(genis)
        return mesajlar, gun

    @staticmethod
    def _satir(m):
        metin = re.sub(r"\s*\n\s*", " ⏎ ", (m.get("metin") or "").strip())
        if not metin or metin == "[çıkartma]":
            return None
        if len(metin) > 1200:
            metin = metin[:1200] + "…"
        t = datetime.fromtimestamp(m.get("zaman", 0)).strftime("%d.%m %H:%M")
        return f"[{t}] {m.get('kimden', '?')}: {metin}"

    def _parcala(self, satirlar: list, boyut: int) -> list:
        parcalar, cur, n = [], [], 0
        for s in satirlar:
            if cur and n + len(s) + 1 > boyut:
                parcalar.append("\n".join(cur))
                cur, n = [], 0
            cur.append(s)
            n += len(s) + 1
        if cur:
            parcalar.append("\n".join(cur))
        return parcalar

    def _kapsam(self, sohbet: dict, mesajlar: list, gun: int) -> str:
        ilk = datetime.fromtimestamp(mesajlar[0]["zaman"])
        son = datetime.fromtimestamp(mesajlar[-1]["zaman"])
        metin = f"{sohbet.get('isim', '?')}, {ilk:%d.%m %H:%M} – {son:%d.%m %H:%M}, {len(mesajlar)} mesaj"
        en_eski = sohbet["mesajlar"][0]["zaman"]
        if en_eski > self._simdi() - gun * 86400:
            metin += (f"\nNot: arşivdeki en eski kayıt {datetime.fromtimestamp(en_eski):%d.%m.%Y}; daha eski "
                      f"mesajlar için 'WhatsApp geçmişini çek' de.")
        return metin

    # ---------------- yapay zekâ ----------------

    def _llm(self, sistem: str, kullanici: str, max_tokens: int = 1400) -> str:
        url = os.environ.get("RESEARCH_API_URL", "").strip() or os.environ.get("AI_API_URL", "").strip()
        anahtar = os.environ.get("RESEARCH_API_KEY", "").strip() or os.environ.get("AI_API_KEY", "").strip()
        model = os.environ.get("RESEARCH_MODEL", "").strip() or os.environ.get("AI_MODEL", "").strip()
        if not (url and anahtar and model):
            raise RuntimeError("AI ayarları (AI_API_URL / AI_API_KEY / AI_MODEL) .env dosyasında eksik")
        yuk = {"model": model, "temperature": 0.2, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}]}
        son_hata = None
        for _ in range(2):
            try:
                yanit = requests.post(url, json=yuk, headers={"Authorization": f"Bearer {anahtar}"}, timeout=90)
                yanit.raise_for_status()
                mesaj = yanit.json()["choices"][0]["message"]
                metin = (mesaj.get("content") or mesaj.get("reasoning") or "").strip()
                if metin:
                    return metin
                son_hata = "boş cevap"
            except Exception as e:
                son_hata = e
                time.sleep(1.5)
        raise RuntimeError(f"yapay zekâ isteği başarısız: {son_hata}")

    def _isle(self, sohbet: dict, satirlar: list, kapsam: str, gorev: str, sistem: str, en_fazla_parca: int):
        """Kısa sohbet: tek çağrı. Uzunsa: parçalara böl -> her parçadan ilgili bilgiyi çıkar -> birleştir.
        -> (cevap, kesildi_mi)"""
        tur = "grup" if sohbet.get("grup") else "kişi"
        ust = f"SOHBET: {sohbet.get('isim', '?')} ({tur})\n"
        tek = "\n".join(satirlar)
        if len(tek) <= self.TEK_CAGRI_SINIRI:
            return self._llm(sistem, f"GÖREV: {gorev}\n{ust}\nMESAJLAR:\n{tek}"), False
        parcalar = self._parcala(satirlar, self.PARCA_BOYUTU)
        kesildi = len(parcalar) > en_fazla_parca
        parcalar = parcalar[-en_fazla_parca:]
        notlar = []
        for i, p in enumerate(parcalar, 1):
            cevap = self._llm(_SISTEM_HARITA, f"GÖREV: {gorev}\n{ust}PARÇA {i}/{len(parcalar)}:\n{p}", 900)
            if cevap.strip().strip(".").upper() != "YOK":
                notlar.append(cevap)
        if not notlar:
            return "Taranan mesajlarda bununla ilgili bir şey bulamadım.", kesildi
        birlesik = "\n\n".join(notlar)
        return self._llm(sistem, f"GÖREV: {gorev}\n{ust}\nAşağıdaki notlar sohbetin mesaj parçalarından (tarih sırasıyla) "
                                 f"çıkarıldı. Bunlara dayanarak görevi ayrıntılı yerine getir, tekrarları birleştir:\n\n{birlesik}"), kesildi

    # ---------------- eylemler (metin döner) ----------------

    def sohbetleri_listele(self, gun=14) -> str:
        gun = _tam_sayi(gun, 14, 1, 365)
        sohbetler = self.sohbetler()
        if not sohbetler:
            return f"WhatsApp arşivi boş ya da bulunamadı (klasör: {self.arsiv_dizini()})."
        sinir = self._simdi() - gun * 86400
        aktif = []
        for s in sohbetler:
            ms = [m for m in s["mesajlar"] if m.get("zaman", 0) >= sinir]
            if ms:
                aktif.append((len(ms), s, ms[-1]["zaman"]))
        aktif.sort(key=lambda x: x[0], reverse=True)
        toplam_mesaj = sum(len(s["mesajlar"]) for s in sohbetler)
        zamanlar = [s["mesajlar"][0]["zaman"] for s in sohbetler if s["mesajlar"]]
        baslik = f"Son {gun} günde konuştukların ({len(aktif)} sohbet, en aktif {min(15, len(aktif))}):"
        if not aktif:
            baslik = f"Son {gun} günde hiçbir sohbette mesaj yok."
        satirlar = [f"- {s.get('isim', '?')} ({'grup' if s.get('grup') else 'kişi'}): {n} mesaj, "
                    f"son {datetime.fromtimestamp(son):%d.%m %H:%M}" for n, s, son in aktif[:15]]
        alt = f"\n\nArşivde toplam {len(sohbetler)} sohbet, {toplam_mesaj} mesaj var"
        if zamanlar:
            alt += f" (en eski kayıt {datetime.fromtimestamp(min(zamanlar)):%d.%m.%Y})."
        return "\n".join([baslik] + satirlar) + alt

    def sohbet_sor(self, ad: str, soru: str, gun=None) -> str:
        if not (soru or "").strip():
            return "Sohbet hakkında ne öğrenmek istiyorsun?"
        sohbet, hata = self.bul(ad)
        if hata:
            return hata
        gun, belirli = self._gun_coz(gun, soru)
        mesajlar, gun = self._pencere(sohbet, gun, belirli)
        isim = sohbet.get("isim", "?")
        if not mesajlar:
            if not sohbet["mesajlar"]:
                return f"{isim} sohbetinin arşivde hiç mesajı yok."
            son = sohbet["mesajlar"][-1]
            return (f"Son {gun} günde {isim} sohbetinde mesaj yok. Arşivdeki en son mesaj: "
                    f"{datetime.fromtimestamp(son['zaman']):%d.%m.%Y %H:%M} ({son.get('kimden', '?')}).")
        satirlar = [x for x in (self._satir(m) for m in mesajlar) if x]
        try:
            cevap, kesildi = self._isle(sohbet, satirlar, "", f"SORU: {soru.strip()}", _SISTEM_SORU, self.EN_FAZLA_PARCA)
        except RuntimeError as e:
            return f"{isim} sohbetini okudum ama cevaplayamadım: {e}"
        ek = "\nNot: sohbet çok uzun olduğu için en yeni kısmına baktım, daha eski mesajlar taranmadı." if kesildi else ""
        return f"{cevap}\n\n— Kaynak: {self._kapsam(sohbet, mesajlar, gun)}{ek}"

    def _profil_yaz(self, sohbet: dict, ozet: str, kapsam_ozeti: str) -> str:
        klasor = _vault_whatsapp_klasoru()
        klasor.mkdir(parents=True, exist_ok=True)
        ad = re.sub(r'[\\/:*?"<>|#^\[\]\n\r\t]+', " ", sohbet.get("isim", "sohbet"))
        ad = re.sub(r"\s+", " ", ad).strip(" .")[:60] or "sohbet"
        icerik = (f"---\ntur: {'grup' if sohbet.get('grup') else 'kisi'}\nsohbet: {sohbet.get('isim', '?')}\n"
                  f"guncelleme: {datetime.fromtimestamp(self._simdi()).isoformat(timespec='minutes')}\n"
                  f"kapsam: {kapsam_ozeti}\nkaynak: bubble-whatsapp\n---\n\n# {sohbet.get('isim', '?')}\n\n{ozet}\n")
        (klasor / f"{ad}.md").write_text(icerik, encoding="utf-8")
        return f"Bubble/WhatsApp/{ad}.md"

    def sohbet_ozeti(self, ad: str, gun=30, _en_fazla_parca: int = None) -> str:
        sohbet, hata = self.bul(ad)
        if hata:
            return hata
        gun = _tam_sayi(gun, 30, 1, 365)
        mesajlar, gun = self._pencere(sohbet, gun, True)
        isim = sohbet.get("isim", "?")
        if not mesajlar:
            return f"Son {gun} günde {isim} sohbetinde mesaj yok, özet çıkaramadım."
        satirlar = [x for x in (self._satir(m) for m in mesajlar) if x]
        try:
            ozet, kesildi = self._isle(sohbet, satirlar, "", "Bu sohbetin özetini ve profilini çıkar.", _SISTEM_OZET,
                                       _en_fazla_parca or self.EN_FAZLA_PARCA)
        except RuntimeError as e:
            return f"{isim} sohbetini okudum ama özetleyemedim: {e}"
        kapsam = self._kapsam(sohbet, mesajlar, gun)
        try:
            yer = self._profil_yaz(sohbet, ozet, f"son {gun} gün, {len(mesajlar)} mesaj")
            yer_notu = f"\n(Obsidian'a kaydedildi: {yer})"
        except OSError as e:
            yer_notu = f"\n(Obsidian'a yazılamadı: {e})"
        ek = "\nNot: sohbet çok uzun olduğu için en yeni kısmına baktım." if kesildi else ""
        return f"{ozet}\n\n— Kaynak: {kapsam}{ek}{yer_notu}"

    def sohbetleri_tani(self, adet=5, gun=30) -> str:
        adet = _tam_sayi(adet, 5, 1, 12)
        gun = _tam_sayi(gun, 30, 1, 365)
        sinir = self._simdi() - gun * 86400
        adaylar = []
        for s in self.sohbetler():
            n = sum(1 for m in s["mesajlar"] if m.get("zaman", 0) >= sinir)
            if n >= 5:
                adaylar.append((n, s))
        adaylar.sort(key=lambda x: x[0], reverse=True)
        if not adaylar:
            return f"Son {gun} günde yeterince mesajlaştığın (en az 5 mesaj) sohbet yok."
        bitenler, hatalar = [], []
        for n, s in adaylar[:adet]:
            sonuc = self.sohbet_ozeti(s.get("isim", ""), gun, _en_fazla_parca=4)
            (bitenler if "(Obsidian'a kaydedildi" in sonuc else hatalar).append(s.get("isim", "?"))
        metin = f"{len(bitenler)} sohbet tanındı ve Obsidian'a (Bubble/WhatsApp/) kaydedildi: " + ", ".join(bitenler) + "."
        if hatalar:
            metin += f"\nOluşturulamayanlar: {', '.join(hatalar)}."
        return metin


class WhatsappYetenegi(TemelYetenek):

    # Planlayıcı/kullanıcı aksiyon adını yaklaşık yazabilir (tire, eksik harf): bilinen takma adlar
    _TAKMA_ADLAR = {
        "gecmis_cek": "gecmisi_cek", "gecmisi_cekme": "gecmisi_cek", "gecmis_cekme": "gecmisi_cek",
        "gecmis_yedekle": "gecmisi_cek", "gecmisi_yedekle": "gecmisi_cek", "yedekle": "gecmisi_cek",
        "gecmis_cekme_durum": "gecmis_cekme_durumu", "gecmis_durumu": "gecmis_cekme_durumu",
        "sohbet_ozet": "sohbet_ozeti", "sohbetleri_tani": "sohbetleri_tani", "sohbet_listele": "sohbetleri_listele",
    }

    def __init__(self):
        self._zeka = _SohbetZekasi()
        self._bilinen = {a["ad"] for a in self.manifest()["aksiyonlar"]}

    def _aksiyon_duzelt(self, aksiyon: str) -> str:
        if aksiyon in self._bilinen:
            return aksiyon
        anahtar = re.sub(r"[\s\-.]+", "_", _fold(aksiyon).strip())
        for ad in self._bilinen:
            if _fold(ad) == anahtar:
                return ad
        return self._TAKMA_ADLAR.get(anahtar, aksiyon)

    def manifest(self) -> dict:
        return {
            "isim": "whatsapp",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "mesaj_gonder",
                    "parametreler": {"kisi": "str", "mesaj": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "gecmis_sorgula",
                    "parametreler": {"kisi": "str", "adet": "int (opsiyonel, varsayılan 20)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "ara",
                    "parametreler": {"kelime": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "okunmamislari_listele",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "okundu_isaretle",
                    "parametreler": {"kisi": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "hepsini_okundu_isaretle",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "sohbet_sor",
                    "parametreler": {
                        "sohbet": "str (kişi ya da grubun adı, örn. 'sınıf grubu', 'Ensar')",
                        "soru": "str (kullanıcının sorusu AYNEN, örn. 'ödev verilmiş mi, belge istenmiş mi')",
                        "gun": "int (opsiyonel; kaç günlük mesaja bakılsın, varsayılan 14)",
                    },
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "sohbet_ozeti",
                    "parametreler": {"sohbet": "str (kişi ya da grubun adı)", "gun": "int (opsiyonel, varsayılan 30)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "sohbetleri_listele",
                    "parametreler": {"gun": "int (opsiyonel, varsayılan 14)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "sohbetleri_tani",
                    "parametreler": {"adet": "int (opsiyonel, en aktif kaç sohbet; varsayılan 5)",
                                     "gun": "int (opsiyonel, varsayılan 30)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "gecmisi_cek",
                    "parametreler": {"adet": "int (opsiyonel, sohbet başına son kaç mesaj; varsayılan 400)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "gecmis_cekme_durumu", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
            ],
            "hizli_kaliplar": [
                {"kalip": ["okunmamış mesajlarım", "okunmamis mesajlarim",
                           "whatsapp okunmamışlar"], "aksiyon": "okunmamislari_listele", "param": {}},
                {"kalip": ["whatsapp geçmişini çek", "whatsapp gecmisini cek", "whatsapp geçmişi çek",
                           "geçmişi çek", "gecmisi cek", "geçmişi çek.", "whatsapp geçmişini yedekle",
                           "gecmis cek", "gecmis-cek", "gecmisi-cek", "gecmisi_cek", "gecmis_cek"],
                 "aksiyon": "gecmisi_cek", "param": {}},
                {"kalip": ["geçmiş çekme durumu", "gecmis cekme durumu", "gecmis-cekme-durumu",
                           "gecmis_cekme_durumu", "geçmiş çekme nasıl gidiyor"],
                 "aksiyon": "gecmis_cekme_durumu", "param": {}},
                {"kalip": ["sohbetlerimi listele", "kimlerle konuşuyorum", "kimlerle konusuyorum"],
                 "aksiyon": "sohbetleri_listele", "param": {}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if not HAS_REQUESTS:
            return self.basarisiz_sonuc("requests kütüphanesi kurulu değil.")
        aksiyon = self._aksiyon_duzelt(aksiyon)
        try:
            if aksiyon == "mesaj_gonder":
                return self._mesaj_gonder(params)
            if aksiyon == "gecmis_sorgula":
                return self._gecmis_sorgula(params)
            if aksiyon == "ara":
                return self._ara(params)
            if aksiyon == "okunmamislari_listele":
                return self._okunmamislari_listele()
            if aksiyon == "okundu_isaretle":
                return self._okundu_isaretle(params)
            if aksiyon == "hepsini_okundu_isaretle":
                return self._hepsini_okundu_isaretle()
            if aksiyon == "sohbet_sor":
                return self.basarili_sonuc(self._zeka.sohbet_sor(
                    params.get("sohbet") or "", params.get("soru") or "", params.get("gun")))
            if aksiyon == "sohbet_ozeti":
                return self.basarili_sonuc(self._zeka.sohbet_ozeti(params.get("sohbet") or "", params.get("gun") or 30))
            if aksiyon == "sohbetleri_listele":
                return self.basarili_sonuc(self._zeka.sohbetleri_listele(params.get("gun") or 14))
            if aksiyon == "sohbetleri_tani":
                return self.basarili_sonuc(self._zeka.sohbetleri_tani(params.get("adet") or 5, params.get("gun") or 30))
            if aksiyon == "gecmisi_cek":
                return self._gecmisi_cek(params)
            if aksiyon == "gecmis_cekme_durumu":
                return self._gecmis_cekme_durumu()
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")
        except requests.exceptions.ConnectionError:
            return self.basarisiz_sonuc(
                "Bubble WhatsApp köprüsüne bağlanılamadı - whatsapp-bubble klasöründe "
                "'node index.js' çalışıyor mu kontrol et."
            )
        except requests.exceptions.Timeout:
            return self.basarisiz_sonuc("WhatsApp köprüsü zaman aşımına uğradı.")
        except Exception as hata:
            return self.basarisiz_sonuc(f"beklenmedik hata: {hata}")

    def aktif_mi(self) -> bool:
        # Canlı bir bağlantı kontrolü (ping) YAPMIYORUZ - bu her LLM
        # planlaması çağrısında (manifest_katalogu() üzerinden) tetiklenir,
        # köprü kapalıyken bile her mesaja gecikme eklerdi. Köprü kapalıysa
        # asıl aksiyon çağrıldığında zaten anlaşılır bir hata dönüyoruz.
        return HAS_REQUESTS

    # ------------------------------------------------------------------

    def _taban_url(self) -> str:
        return os.environ.get("WHATSAPP_BRIDGE_URL", _VARSAYILAN_URL).rstrip("/")

    def _mesaj_gonder(self, params: dict) -> dict:
        kisi = params.get("kisi", "").strip()
        mesaj = params.get("mesaj", "").strip()
        if not kisi or not mesaj:
            return self.basarisiz_sonuc("kisi ve mesaj parametreleri zorunlu.")

        resp = requests.post(
            f"{self._taban_url()}/send",
            json={"kisi": kisi, "mesaj": mesaj},
            timeout=_ZAMAN_ASIMI,
        )
        veri = resp.json()
        if not veri.get("ok"):
            adaylar = veri.get("adaylar")
            if adaylar:
                return self.basarisiz_sonuc(
                    f"{veri.get('hata', 'kişi bulunamadı')} Olası kişiler: {', '.join(adaylar)}"
                )
            return self.basarisiz_sonuc(veri.get("hata", "mesaj gönderilemedi"))
        return self.basarili_sonuc(f"'{kisi}' kişisine WhatsApp mesajı gönderildi: \"{mesaj}\"")

    def _gecmis_sorgula(self, params: dict) -> dict:
        kisi = params.get("kisi", "").strip()
        if not kisi:
            return self.basarisiz_sonuc("kisi parametresi zorunlu.")
        try:
            adet = int(params.get("adet", 20))
        except (TypeError, ValueError):
            adet = 20

        resp = requests.get(
            f"{self._taban_url()}/gecmis/{quote(kisi, safe='')}",
            params={"adet": adet},
            timeout=_ZAMAN_ASIMI,
        )
        veri = resp.json()
        if not veri.get("ok"):
            return self.basarisiz_sonuc(veri.get("hata", "geçmiş bulunamadı"))

        mesajlar = veri.get("mesajlar", [])
        if not mesajlar:
            return self.basarili_sonuc(f"{veri.get('isim', kisi)} ile hiç mesaj geçmişi yok.")
        satirlar = [f"{m.get('kimden', '?')}: {m.get('metin', '')}" for m in mesajlar]
        return self.basarili_sonuc(
            f"{veri.get('isim', kisi)} ile son {len(mesajlar)} mesaj:\n" + "\n".join(satirlar)
        )

    def _ara(self, params: dict) -> dict:
        kelime = params.get("kelime", "").strip()
        if not kelime:
            return self.basarisiz_sonuc("kelime parametresi zorunlu.")

        resp = requests.get(
            f"{self._taban_url()}/ara", params={"kelime": kelime}, timeout=_ZAMAN_ASIMI
        )
        veri = resp.json()
        if not veri.get("ok"):
            return self.basarisiz_sonuc(veri.get("hata", "arama başarısız"))

        sonuclar = veri.get("sonuclar", [])
        if not sonuclar:
            return self.basarili_sonuc(f"'{kelime}' için WhatsApp geçmişinde bir şey bulamadım.")
        satirlar = [f"[{s.get('isim', '?')}] {s.get('kimden', '?')}: {s.get('metin', '')}"
                    for s in sonuclar[:20]]
        return self.basarili_sonuc(f"'{kelime}' için {len(sonuclar)} sonuç bulundu:\n" + "\n".join(satirlar))

    def _okunmamislari_listele(self) -> dict:
        resp = requests.get(f"{self._taban_url()}/unread", timeout=_ZAMAN_ASIMI)
        veri = resp.json()
        if not veri.get("ok"):
            return self.basarisiz_sonuc(veri.get("hata", "okunmamışlar alınamadı"))

        okunmamislar = veri.get("okunmamislar", [])
        if not okunmamislar:
            return self.basarili_sonuc("Okunmamış WhatsApp mesajın yok.")
        satirlar = [f"{o.get('isim', '?')} ({o.get('sayi', 0)} yeni): {o.get('sonMesaj', '')}"
                    for o in okunmamislar]
        return self.basarili_sonuc("Okunmamış mesajlar:\n" + "\n".join(satirlar))

    def _okundu_isaretle(self, params: dict) -> dict:
        kisi = params.get("kisi", "").strip()
        if not kisi:
            return self.basarisiz_sonuc("kisi parametresi zorunlu.")

        resp = requests.post(f"{self._taban_url()}/okundu/{quote(kisi, safe='')}", timeout=_ZAMAN_ASIMI)
        veri = resp.json()
        if not veri.get("ok"):
            return self.basarisiz_sonuc(veri.get("hata", "işaretlenemedi"))
        return self.basarili_sonuc(f"{kisi} ile olan sohbet okundu olarak işaretlendi.")

    def _hepsini_okundu_isaretle(self) -> dict:
        resp = requests.post(f"{self._taban_url()}/okundu-hepsi", timeout=_ZAMAN_ASIMI)
        veri = resp.json()
        if not veri.get("ok"):
            return self.basarisiz_sonuc(veri.get("hata", "işaretlenemedi"))
        return self.basarili_sonuc(f"{veri.get('sayi', 0)} sohbet okundu olarak işaretlendi.")

    def _gecmisi_cek(self, params: dict) -> dict:
        adet = _tam_sayi(params.get("adet"), 400, 20, 2000)
        resp = requests.post(f"{self._taban_url()}/yedekle", json={"adet": adet}, timeout=_ZAMAN_ASIMI)
        veri = resp.json()
        if not veri.get("ok"):
            return self.basarisiz_sonuc(veri.get("hata", "geçmiş çekme başlatılamadı"))
        return self.basarili_sonuc(
            f"Telefondan geçmiş çekme başladı (her sohbetten son {adet} mesaj). Sohbet sayına göre birkaç dakika "
            f"sürebilir; 'geçmiş çekme durumu' diye sorabilirsin."
        )

    def _gecmis_cekme_durumu(self) -> dict:
        veri = requests.get(f"{self._taban_url()}/yedekle/durum", timeout=_ZAMAN_ASIMI).json()
        if veri.get("calisiyor"):
            return self.basarili_sonuc(
                f"Geçmiş çekiliyor: {veri.get('islenen', 0)}/{veri.get('toplam', 0)} sohbet işlendi, "
                f"{veri.get('eklenen', 0)} yeni mesaj eklendi, {veri.get('guncellenen', 0)} eski kayıt güncellendi.")
        if veri.get("hata"):
            return self.basarili_sonuc(f"Geçmiş çekme hata ile bitti: {veri['hata']}")
        if veri.get("bitis"):
            return self.basarili_sonuc(
                f"Geçmiş çekme bitti: {veri.get('islenen', 0)}/{veri.get('toplam', 0)} sohbet, "
                f"{veri.get('eklenen', 0)} yeni mesaj eklendi, {veri.get('guncellenen', 0)} eski kayıt güncellendi.")
        return self.basarili_sonuc("Şu an çalışan bir geçmiş çekme yok.")

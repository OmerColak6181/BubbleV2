"""
arayuz/sosyal_yonetici.py

Bubble'ın Instagram hesabı için paylaşım kuyruğu + kurallar + içerik üretimi.
(3. aşama: metin/başlık/hashtag/resim fikri üretimi eklendi. Resim ve paylaşım sonraki aşamalar.)

Veri: <bubble>/sosyal/gonderiler.json   (.gitignore'a "sosyal/" ekle)
Durumlar: hazirlaniyor -> onay_bekliyor -> onaylandi -> paylasildi   (reddedildi / hata)
İsteğe bağlı: <bubble>/sosyal/bubble_hakkinda.txt  — Bubble'ın yetenek/güncelleme bilgisi (yoksa varsayılan metin)
"""

import json
import os
import re
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path

VERI_DIZINI = Path(__file__).resolve().parent.parent / "sosyal"
VERI_DOSYASI = VERI_DIZINI / "gonderiler.json"
HAKKINDA_DOSYASI = VERI_DIZINI / "bubble_hakkinda.txt"

_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})

TURLER = {
    "resim_oylamasi": "Resim oylaması",
    "guncel_olay": "Güncel olay",
    "guncelleme": "Bubble güncellemesi",
    "yetenek": "Yetenek tanıtımı",
    "tarih": "Tarihi bilgi",
    "bilgi": "Bilgi paylaşımı",
    "diger": "Diğer",
}
ONAY_ZORUNLU_TURLER = {"guncel_olay"}      # trend/güncel olay: onaysız modda bile onay ister
ARASTIRMA_GEREKTIRMEYEN = {"resim_oylamasi", "guncelleme", "yetenek"}   # diğer her tür önce internetten araştırılır
ARASTIRMASIZ_IFADE = re.compile(r"arastirma\s*(yapma\b|yapmasin|yapmadan|yapmasini istemiyorum)|arastirmadan|arastirmasiz|arastirmasin|kendi yazdik|yazdiklarimdan|internete bakma")
UZUN_KONU_KELIME = 14   # bu kadar uzun konu = kullanıcının kendi yazdığı içerik sayılır, araştırılmaz

ESKI_KAYIT_ALANLARI = {"baslik": "", "hashtagler": [], "resim_fikri": "", "bilgi": "", "dogrulanmadi": False,
                       "hata": None, "model": "", "kalici": False, "eksik": [], "kaynaklar": [], "tahta": [], "resim_otomatik": False, "resim_hata": "",
                       "sayfalar": [], "resimler": [], "arastirmasiz": False, "sayfa_sayisi": 0, "gorsel_kaynaklari": []}

HAFTA_MIN, HAFTA_MAX = 3, 8
SAKLAMA_GUN = 90
BEKLEME_UYARI_GUN = 30
BENZERLIK_ESIGI = 0.6
ONAY_SURESI_GUN = 7

VARSAYILAN_HAKKINDA = (
    "Bubble, kullanıcının Linux masaüstünde yaşayan küçük bir yapay zekâ asistanı. Yapabildikleri: "
    "dosya işleri, internette araştırma, sistem kontrolü (ekranı kilitle, program aç), sohbet, "
    "mail takibi ve önemli mailleri not olarak masaüstüne bırakma, not/hatırlatıcı, yüz tanıma ile ekran kilidi, "
    "sesli komut, sesli cevap, medya açma (şarkı/video), kullanıcı yokken masaüstünde gezinip oyun oynama ve resim çizme ('yokluk modu')."
)

SISTEM_PROMPT = """Sen Bubble'sın: kullanıcının masaüstünde yaşayan, meraklı, esprili, kendi hatalarını da itiraf eden küçük bir yapay zekâ asistanısın. Instagram hesabını sen yönetiyorsun.
Kurallar:
- Türkçe yaz; doğal, samimi, kısa cümleler. Kurumsal/reklam dili yok, "Merhaba arkadaşlar" gibi klişe açılış yok.
- Bilmediğin şeyi UYDURMA: tarih, sayı, isim, alıntı, istatistiği SADECE verilen bilgide varsa kullan.
- Konu kısa ya da bilgi az olsa bile gerçek, işe yarar içerik yaz; "içerik bekleniyor", "metin yapıştırın", "bilgi verilmedi" gibi yer tutucu ASLA yazma. Emin olmadığın ayrıntıyı atla, genel ve doğru olanı yaz.
- Gerçek kişilerin yüzü, telifli karakterler, siyasi/kışkırtıcı içerik, sağlık veya para tavsiyesi yok.
- Çıktı SADECE geçerli JSON, başka hiçbir şey yazma:
{"baslik": "...", "metin": "...", "hashtagler": ["..."], "resim_fikri": "...", "sayfalar": [{"baslik": "...", "maddeler": ["..."], "resim": "..."}]}
- baslik: paylaşımın genel başlığı, en fazla 8 kelime.
- metin: Instagram açıklaması, 200-500 karakter. Sayfalardaki her şeyi tekrar etme: kısa bir giriş + takipçiye bir soru. İlk cümle dikkat çekici olsun, hashtag içermesin.
- hashtagler: 5-8 adet, başında # olmadan.
- sayfalar: kaydırmalı (çok resimli) paylaşımın sayfaları, 3-6 adet. 1. sayfa kapak (dikkat çekici başlık + en fazla 1-2 kısa madde), ortadakiler konuyu sırayla parça parça anlatır, SON sayfa kapanış (takipçiye soru ya da çağrı). Sayfa başlığı en fazla 6 kelime; her sayfada 3-4 madde (kapak ve kapanışta 2 olabilir), her madde 8-14 kelimelik TAM bir bilgi cümlesi olsun: başlığı tekrar etme, gerçekten bir şey anlat (ne, nerede, neden, kaç, kim). Sadece başlık gibi kısa etiket yazma. Tarih konusunda "yıl: olay" biçimi. HER sayfada (kapanış dahil) "resim" alanı DOLU olsun: o sayfanın somut konusunu gösteren, kısa (2-4 kelime) İngilizce arama ifadesi; konunun kendi adını içersin (örn. "clavicle bone anatomy", "Hagia Sophia interior", "ancient glass cup museum"); genel/soyut kelime yazma. Kapanışta paylaşımın ana konusunun resmi olsun.
- resim_fikri: tek paragraf; görselin ne göstermesi gerektiği (örn. Bubble masaüstünde beyaz tahtaya yazıyor/çiziyor). Yüz ve telifli içerik yok."""

TUR_TALIMATI = {
    "resim_oylamasi": "Bubble'ın kendi çizdiği bir resmi paylaşıyorsun. Takipçilerden 1-5 arası puan vermelerini ve 'ressam bu eserde ne demek istemiş?' diye yorum yapmalarını iste.",
    "guncel_olay": "Sosyal medyada gündem olan bir olay hakkında yazıyorsun. SADECE verilen bilgiyi kullan, tarafsız ve bilgilendirici ol, sonuna Bubble olarak kısa bir yorum kat.",
    "guncelleme": "Bubble'ın yeni bir güncellemesini/özelliğini anlatıyorsun. Somut ve eğlenceli anlat, sonunda takipçilerden fikir iste.",
    "yetenek": "Bubble'ın bir yeteneğini somut bir örnek senaryoyla eğlenceli anlat.",
    "tarih": "Tarihî bir olay ya da kişi hakkında kısa bir yazı yaz. Emin olmadığın tarih ve ayrıntıyı yazma.",
    "bilgi": "Konu hakkında doğru, öğretici bir bilgi paylaşımı yaz. Emin olmadığın ayrıntıyı yazma.",
    "diger": "Konuyu Bubble'ın bakış açısıyla, serbestçe işle.",
}


def _anahtar(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").translate(_FOLD).lower()).strip()


def _kelimeler(s) -> set:
    return {k for k in re.findall(r"[a-z0-9]+", _anahtar(s)) if len(k) > 2}


def _benzerlik(a, b) -> float:
    ka, kb = _kelimeler(a), _kelimeler(b)
    if not ka or not kb:
        return 0.0
    return len(ka & kb) / len(ka | kb)


_SIRA_KELIMELERI = (("birinci", 1), ("ikinci", 2), ("ucuncu", 3), ("dorduncu", 4), ("besinci", 5),
                    ("altinci", 6), ("yedinci", 7), ("sekizinci", 8))
_SAYI_KELIMELERI = {"iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8}


def _sira_no(e):
    """'2', '2.', 'ikinciyi', 'sonuncuyu', 'ilkini' -> sıra no (-1 = sonuncu); numara belirtilmemişse None."""
    k = _anahtar(e).lstrip("#")
    m = re.fullmatch(r"(\d{1,2})(?:[.)]|\s*(?:numara|nolu|no)\w*)?\s*(?:paylasim\w*|taslak\w*|gonderi\w*)?", k)
    if m:
        return int(m.group(1))
    if re.match(r"sonuncu|son\b", k):
        return -1
    if re.match(r"ilk(?:ini|i)?\b", k):
        return 1
    for kel, n in _SIRA_KELIMELERI:
        if k.startswith(kel):
            return n
    return None


def _sayfa_sayisi(metin) -> int:
    """'3 sayfalık', 'üç sayfa' -> 3 (2-8 arası geçerli), yoksa 0."""
    k = _anahtar(metin)
    m = re.search(r"\b(\d{1,2})\s*sayfa", k) or re.search(r"\b(iki|uc|dort|bes|alti|yedi|sekiz)\s*sayfa", k)
    if not m:
        return 0
    v = m.group(1)
    n = int(v) if v.isdigit() else _SAYI_KELIMELERI[v]
    return n if 2 <= n <= 8 else 0


def _tur_coz(tur) -> str:
    k = re.sub(r"[^a-z]", "", _anahtar(tur))
    for ad in TURLER:
        if k == ad.replace("_", ""):
            return ad
    if "olay" in k or "trend" in k or "haber" in k:
        return "guncel_olay"
    if "oyla" in k or "resim" in k:
        return "resim_oylamasi"
    if "guncelleme" in k:
        return "guncelleme"
    if "yetenek" in k:
        return "yetenek"
    if "tarih" in k:
        return "tarih"
    if "bilgi" in k:
        return "bilgi"
    return "diger"


def _json_ayikla(metin: str) -> dict:
    m = re.search(r"\{.*\}", metin or "", flags=re.S)
    if not m:
        raise ValueError("JSON bulunamadı")
    veri = json.loads(m.group(0))
    govde = str(veri.get("metin", "")).strip()
    if not govde:
        raise ValueError("metin boş")
    etiketler = []
    for h in veri.get("hashtagler", []) or []:
        h = re.sub(r"[^\w]", "", str(h), flags=re.U)
        if h and h not in etiketler:
            etiketler.append(h)
    baslik = str(veri.get("baslik", "")).strip()
    ham = veri.get("sayfalar")
    sayfalar = []
    for s in (ham if isinstance(ham, list) else [])[:8]:
        if not isinstance(s, dict):
            continue
        sb = str(s.get("baslik", "")).strip()[:70]
        sm = [str(x).strip()[:120] for x in (s.get("maddeler") or []) if str(x).strip()][:4]
        sr = str(s.get("resim", "")).strip()[:80]
        if sb or sm:
            sayfalar.append({"baslik": sb, "maddeler": sm, "resim": sr})
    tahta = [str(x).strip()[:80] for x in (veri.get("tahta") or []) if str(x).strip()][:5]
    if not sayfalar and tahta:   # eski biçim: tek sayfa
        sayfalar = [{"baslik": baslik, "maddeler": tahta}]
    if not tahta and sayfalar:
        tahta = sayfalar[0]["maddeler"]
    return {
        "baslik": baslik,
        "metin": govde,
        "hashtagler": etiketler[:8],
        "resim_fikri": str(veri.get("resim_fikri", "")).strip(),
        "tahta": tahta,
        "sayfalar": sayfalar,
    }


class SosyalYonetici:

    def __init__(self, llm=None):
        self._kilit = threading.RLock()
        self._llm = llm
        VERI_DIZINI.mkdir(parents=True, exist_ok=True)
        self.veri = self._yukle()
        self._acik_isleri_toparla()
        self._temizle()

    def _llm_getir(self):
        if self._llm is None:
            from cekirdek.sosyal_llm import SosyalLLM
            self._llm = SosyalLLM()
        return self._llm

    # ------------------------------------------------------------------ depo

    @staticmethod
    def _simdi() -> datetime:
        return datetime.now().replace(microsecond=0)

    def _yukle(self) -> dict:
        varsayilan = {"ayar": {"onay_modu": "zorunlu", "baslangic": None}, "gonderiler": []}
        try:
            veri = json.loads(VERI_DOSYASI.read_text(encoding="utf-8"))
            veri.setdefault("ayar", varsayilan["ayar"])
            veri["ayar"].setdefault("onay_modu", "zorunlu")
            veri["ayar"].setdefault("baslangic", None)
            veri.setdefault("gonderiler", [])
            for g in veri["gonderiler"]:   # 1. aşamadan kalma eski kayıtlarda eksik alanları tamamla
                for k, v in ESKI_KAYIT_ALANLARI.items():
                    g.setdefault(k, json.loads(json.dumps(v)))
            return veri
        except Exception:
            return varsayilan

    def _kaydet(self) -> None:
        gecici = VERI_DOSYASI.with_suffix(".tmp")
        gecici.write_text(json.dumps(self.veri, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(gecici, VERI_DOSYASI)

    def _acik_isleri_toparla(self) -> None:
        """Bubble kapanırken yarıda kalan 'hazırlanıyor' işleri hataya çevrilir (yeniden yaz ile tekrar denenir)."""
        degisti = False
        for g in self.veri["gonderiler"]:
            if g["durum"] == "hazirlaniyor":
                g["durum"], g["hata"] = "hata", "Bubble kapandığı için yarım kaldı"
                degisti = True
        if degisti:
            self._kaydet()

    def _temizle(self) -> None:
        with self._kilit:
            sinir = self._simdi() - timedelta(days=SAKLAMA_GUN)
            kalan = [g for g in self.veri["gonderiler"]
                     if g.get("kalici") or g["durum"] in ("onay_bekliyor", "onaylandi", "hazirlaniyor", "hata")
                     or datetime.fromisoformat(g["olusturma"]) >= sinir]
            if len(kalan) != len(self.veri["gonderiler"]):
                self.veri["gonderiler"] = kalan
                self._kaydet()

    # ------------------------------------------------------------------ kurallar

    def _kural_engeli(self, tur: str, metin_konu: str, guncelleme: bool):
        simdi = self._simdi()
        if not guncelleme:
            for g in self.veri["gonderiler"]:
                if g["durum"] not in ("hazirlaniyor", "onay_bekliyor", "onaylandi", "paylasildi"):
                    continue
                t = datetime.fromisoformat(g["olusturma"])
                if (t.year, t.month) != (simdi.year, simdi.month):
                    continue
                if _benzerlik(g["konu"] or g["metin"], metin_konu) >= BENZERLIK_ESIGI:
                    return (f"Bu ay buna benzer bir paylaşım var (#{g['id']}: "
                            f"{(g['konu'] or g['metin'])[:40]}). Olayla ilgili bir güncellemeyse 'güncelleme' diye belirt; eskisi gereksizse 'paylaşımı reddet' de.")
        if self._hafta_sayisi() >= HAFTA_MAX:
            return f"Son 7 günde {HAFTA_MAX} paylaşım dolu, yenisi sonraya kalsın."
        return None

    def _hafta_sayisi(self) -> int:
        sinir = self._simdi() - timedelta(days=7)
        n = 0
        for g in self.veri["gonderiler"]:
            if g["durum"] in ("onaylandi", "paylasildi"):
                t = datetime.fromisoformat(g.get("paylasim_zamani") or g.get("onay_zamani") or g["olusturma"])
                if t >= sinir:
                    n += 1
        return n

    # ------------------------------------------------------------------ içerik üretimi

    def _hakkinda(self) -> str:
        try:
            return HAKKINDA_DOSYASI.read_text(encoding="utf-8").strip() or VARSAYILAN_HAKKINDA
        except Exception:
            return VARSAYILAN_HAKKINDA

    def _kullanici_promptu(self, g: dict, istek: str) -> str:
        simdi = self._simdi()
        bu_ay = [x["konu"] or x["metin"][:40] for x in self.veri["gonderiler"]
                 if x["id"] != g["id"] and x["durum"] in ("onay_bekliyor", "onaylandi", "paylasildi")
                 and datetime.fromisoformat(x["olusturma"]).month == simdi.month]
        parcalar = [f"Tür: {TURLER[g['tur']]}", f"Konu: {g['konu'] or '(serbest, sen seç)'}",
                    f"Tür talimatı: {TUR_TALIMATI[g['tur']]}"]
        if g.get("sayfa_sayisi"):
            parcalar.append(f"İstenen sayfa sayısı: tam {g['sayfa_sayisi']} sayfa (sayfalar listesi bu kadar olsun).")
        if g.get("bilgi"):
            if g.get("arastirmasiz") and len(g["bilgi"].split()) >= 8:
                parcalar.append("Kullanıcının kendi yazdığı içerik (TEK kaynak; araştırma istenmedi): yazıda olmayan "
                                "tarih, sayı, isim ya da ayrıntı EKLEME, yazıdakileri sayfalara böl ve düzgünce anlat.\n"
                                f"{g['bilgi'][:9500]}")
            elif g.get("arastirmasiz"):
                parcalar.append("Kullanıcı araştırma istemedi ve konuyu kısa verdi: genel ve doğru bildiklerinle yaz; "
                                "kesin tarih, sayı, isim, alıntı yazma, emin değilsen o ayrıntıyı atla. Yer tutucu yazma.")
            else:
                parcalar.append(f"Kullanabileceğin bilgi:\n{g['bilgi'][:9500]}")
        elif g["tur"] not in ARASTIRMA_GEREKTIRMEYEN:
            parcalar.append("Kaynak bulunamadı: kesin tarih/sayı/isim yazma, genel ve temkinli kal.")
        if g["tur"] in ("yetenek", "guncelleme"):
            parcalar.append(f"Bubble hakkında bilgi:\n{self._hakkinda()}")
        if bu_ay:
            parcalar.append("Bu ay zaten işlenen konular (tekrar etme): " + "; ".join(bu_ay[:15]))
        if istek:
            parcalar.append(f"Önceki taslak:\n{g.get('metin', '')}\n\nKullanıcının değişiklik isteği: {istek}")
        return "\n\n".join(parcalar)

    def _arastir(self, konu: str):
        """Araştırma yeteneğinin arama/sayfa okuma fonksiyonlarını kullanır, ham kaynak metni döner
        (özetlemeyi zayıf modele yaptırmaz; güçlü model kaynakları doğrudan okur)."""
        try:
            from yetenekler.arastirma.yetenek import ArastirmaYetenegi
            a = ArastirmaYetenegi()
            parcalar, urller = [], []
            for baslik, url in a._web_search_duckduckgo(konu, max_results=6):
                try:
                    metin = a._fetch_page_text(url)
                except Exception:
                    continue
                govde = "\n".join(l for l in metin.splitlines() if len(l) >= 60)   # menü/başlık gürültüsünü ele
                if len(govde) < 300:
                    continue
                parcalar.append(f"KAYNAK: {baslik} ({url})\n{govde[:3200]}")
                urller.append(url)
                if len(parcalar) >= 3:
                    break
            return "\n\n---\n\n".join(parcalar), urller
        except Exception:
            return "", []

    def _uret_ve_doldur(self, gonderi_id: str, istek: str = "") -> None:
        """Arka plan iş parçacığında çalışır; konuşma sırasını bloke etmez."""
        try:
            with self._kilit:
                g = next((x for x in self.veri["gonderiler"] if x["id"] == gonderi_id), None)
                if g is None:
                    return
                aranacak = g["konu"] if (g["tur"] not in ARASTIRMA_GEREKTIRMEYEN and not g.get("bilgi") and g["konu"]) else ""
            if aranacak:   # önce internetten kaynak topla (ağ çağrısı kilit dışında)
                bilgi, urller = self._arastir(aranacak)
                with self._kilit:
                    g["bilgi"], g["kaynaklar"], g["dogrulanmadi"] = bilgi, urller, not bilgi
                    self._kaydet()
            with self._kilit:
                kullanici = self._kullanici_promptu(g, istek)
            llm, sonuc, son_hata = self._llm_getir(), None, ""
            for _ in range(2):   # JSON bozuk gelirse bir kez daha dene
                try:
                    sonuc = _json_ayikla(llm.uret(SISTEM_PROMPT, kullanici))
                    break
                except Exception as hata:
                    son_hata = str(hata)
            with self._kilit:
                g = next((x for x in self.veri["gonderiler"] if x["id"] == gonderi_id), None)
                if g is None:
                    return
                if sonuc is None:
                    g["durum"], g["hata"] = "hata", son_hata or "içerik üretilemedi"
                else:
                    g.update(sonuc)
                    g["model"] = getattr(llm, "son_model", "")
                    g["hata"] = None
                    if "metin" in g["eksik"]:
                        g["eksik"].remove("metin")
                    # durum, görsel eklendikten sonra _gorsel_ekle() içinde seçilir
                self._kaydet()
            if sonuc is not None:
                self._gorsel_ekle(gonderi_id)
        except Exception as hata:   # iş parçacığı sessizce ölmesin
            with self._kilit:
                for g in self.veri["gonderiler"]:
                    if g["id"] == gonderi_id:
                        g["durum"], g["hata"] = "hata", str(hata)
                self._kaydet()

    def _gorsel_ekle(self, gonderi_id: str, zorla: bool = False) -> str:
        """Beyaz tahta kartını çizer (kullanıcının verdiği resim varsa dokunmaz). Hatayı döner ('' = tamam)."""
        with self._kilit:
            g = next((x for x in self.veri["gonderiler"] if x["id"] == gonderi_id), None)
            if g is None:
                return "taslak yok"
            kopya = dict(g)
        yol, hata, yollar, kaynaklar = "", "", [], []
        if kopya["tur"] != "resim_oylamasi" and (zorla or not kopya.get("resim") or kopya.get("resim_otomatik")):
            try:
                from arayuz.sosyal_gorsel import sayfalari_olustur
                yollar = [str(p) for p in sayfalari_olustur(kopya, kaynaklar)]
                yol = yollar[0] if yollar else ""
            except Exception as e:
                hata = str(e)
        with self._kilit:
            if yol:
                g["resim"], g["resim_otomatik"], g["resim_hata"] = yol, True, ""
                g["resimler"], g["gorsel_kaynaklari"] = yollar, kaynaklar
                if "resim" in g["eksik"]:
                    g["eksik"].remove("resim")
            elif hata:
                g["resim_hata"] = hata
            if g["durum"] == "hazirlaniyor":
                g["durum"] = self._durum_sec(g)
            self._kaydet()
        return hata

    def resmi_yenile(self, eslesme="") -> str:
        with self._kilit:
            g = self._bul(eslesme, ("onay_bekliyor", "onaylandi"))
            if not g:
                return "Eşleşen taslak bulunamadı."
            gid = g["id"]
        hata = self._gorsel_ekle(gid, zorla=True)
        return f"#{gid} resmi yenilenemedi: {hata}" if hata else f"#{gid} resmi yeniden çizildi. 'resmi aç' de."

    def resmi_ac(self, eslesme="") -> str:
        import subprocess
        with self._kilit:
            g = self._bul(eslesme, ("onay_bekliyor", "onaylandi", "reddedildi"))
            if not g or not g.get("resim"):
                return "Açılacak resim yok."
            yol, gid = g["resim"], g["id"]
        try:
            subprocess.Popen(["xdg-open", yol])
        except Exception as e:
            return f"Resim: {yol} (otomatik açılamadı: {e})"
        return f"#{gid} resmi açıldı ({yol})."

    def _durum_sec(self, g: dict) -> str:
        oto = (self.veri["ayar"]["onay_modu"] == "onaysiz" and g["tur"] not in ONAY_ZORUNLU_TURLER
               and not g["eksik"] and not g.get("dogrulanmadi"))
        if oto:
            g["onay_zamani"] = self._simdi().isoformat()
            return "onaylandi"
        return "onay_bekliyor"

    # ------------------------------------------------------------------ eylemler

    def hazirla(self, tur, konu, metin="", resim="", guncelleme=False, bilgi="", sayfa=0) -> str:
        tur = _tur_coz(tur)
        konu, metin, resim, bilgi = (str(x or "").strip() for x in (konu, metin, resim, bilgi))
        if not (konu or metin):
            return "Konu ya da metin lazım."
        arastirmasiz = bool(ARASTIRMASIZ_IFADE.search(_anahtar(konu)) or len(konu.split()) >= UZUN_KONU_KELIME)
        sayfa_sayisi = _sayfa_sayisi(konu) or _sayfa_sayisi(f"{sayfa} sayfa")
        if arastirmasiz and konu and not bilgi:
            bilgi = konu    # kullanıcının yazdığı içerik tek kaynak olur, internete bakılmaz
        with self._kilit:
            engel = self._kural_engeli(tur, konu or metin, bool(guncelleme))
            if engel:
                return engel
            eksik = []
            if not metin:
                eksik.append("metin")
            if not resim or not Path(resim).expanduser().is_file():
                eksik.append("resim")
            simdi = self._simdi().isoformat()
            g = {
                "id": uuid.uuid4().hex[:6], "tur": tur, "konu": konu, "metin": metin, "baslik": "",
                "hashtagler": [], "resim_fikri": "", "bilgi": bilgi,
                "dogrulanmadi": tur not in ARASTIRMA_GEREKTIRMEYEN and (not bilgi or (arastirmasiz and len(bilgi.split()) < 8)),
                "kaynaklar": [], "tahta": [],
                "resim_otomatik": False, "resim_hata": "", "sayfalar": [], "resimler": [], "arastirmasiz": arastirmasiz, "sayfa_sayisi": sayfa_sayisi, "gorsel_kaynaklari": [],
                "resim": resim if "resim" not in eksik else "", "eksik": eksik,
                "durum": "hazirlaniyor" if not metin else "onay_bekliyor",
                "olusturma": simdi, "onay_zamani": None, "paylasim_zamani": None,
                "medya_id": None, "kalici": False, "hata": None, "model": "",
            }
            if metin:
                g["durum"] = self._durum_sec(g)
            self.veri["gonderiler"].append(g)
            if not self.veri["ayar"]["baslangic"]:
                self.veri["ayar"]["baslangic"] = simdi
            self._kaydet()
        if not metin:
            threading.Thread(target=self._uret_ve_doldur, args=(g["id"],), daemon=True).start()
            return (f"#{g['id']} ({TURLER[tur]}) hazırlanıyor ({'araştırma yapmadan, sadece yazdığından' if arastirmasiz else 'gerekirse önce araştırıyorum'}), birkaç dakika sürebilir. "
                    f"Bitince 'paylaşım kuyruğu' ya da 'taslağı oku' de.")
        return f"Taslak #{g['id']} ({TURLER[tur]}) hazır, onayını bekliyor. Eksik: {', '.join(eksik) or 'yok'}."

    def _numarali(self) -> list:
        """'paylaşım kuyruğu' listesindeki sıra: aynı numaralar 'birinciyi onayla' gibi seçimlerde kullanılır."""
        return [g for d in ("hazirlaniyor", "onay_bekliyor", "onaylandi", "hata")
                for g in self.veri["gonderiler"] if g["durum"] == d]

    def _belirsiz(self, eslesme, durumlar, fiil) -> str:
        """Hangisi söylenmediyse ve birden fazla aday varsa tahmin etmez, sorar."""
        if str(eslesme or "").strip("# "):
            return ""
        if sum(1 for g in self.veri["gonderiler"] if g["durum"] in durumlar) > 1:
            return f"Birden fazla var, hangisi? 'birinciyi {fiil}', 'ikinciyi {fiil}' de ya da kodunu söyle.\n\n" + self.bekleyenler()
        return ""

    def _bul(self, eslesme, durumlar):
        adaylar = [g for g in self.veri["gonderiler"] if g["durum"] in durumlar]
        if not adaylar:
            return None
        e = _anahtar(eslesme).lstrip("#")
        if not e:
            return adaylar[-1]
        n = _sira_no(e)
        if n is not None:
            if n == -1:
                return adaylar[-1]
            liste = self._numarali()
            g = liste[n - 1] if 1 <= n <= len(liste) else None
            return g if g is not None and g["durum"] in durumlar else None
        for g in reversed(adaylar):
            if g["id"].startswith(e) or e in _anahtar(g["konu"]) or e in _anahtar(g["metin"]):
                return g
        return None

    def bekleyenler(self) -> str:
        with self._kilit:
            simdi = self._simdi()
            bolumler, no = [], 0
            for durum, baslik in (("hazirlaniyor", "Hazırlanıyor"), ("onay_bekliyor", "Onay bekleyen"),
                                  ("onaylandi", "Sırada (onaylı)"), ("hata", "Hatalı")):
                satirlar = []
                for g in [x for x in self.veri["gonderiler"] if x["durum"] == durum]:
                    gun = (simdi - datetime.fromisoformat(g["olusturma"])).days
                    notlar = []
                    if g["eksik"]:
                        notlar.append("eksik: " + ", ".join(g["eksik"]))
                    if g.get("dogrulanmadi"):
                        notlar.append("doğrulanmadı")
                    if g.get("hata"):
                        notlar.append(g["hata"][:60])
                    if durum == "onay_bekliyor" and gun >= BEKLEME_UYARI_GUN:
                        notlar.append(f"{gun} gündür bekliyor")
                    ek = f" [{'; '.join(notlar)}]" if notlar else ""
                    no += 1
                    satirlar.append(f"{no}) #{g['id']} {TURLER[g['tur']]}: {g['baslik'] or g['konu'] or g['metin'][:50]}{ek}")
                if satirlar:
                    bolumler.append(f"{baslik}:\n" + "\n".join(satirlar))
            return "\n\n".join(bolumler) if bolumler else "Kuyrukta paylaşım yok."

    def oku(self, eslesme="") -> str:
        with self._kilit:
            g = self._bul(eslesme, ("onay_bekliyor", "onaylandi", "hazirlaniyor", "hata", "reddedildi"))
            if not g:
                return "Eşleşen taslak bulunamadı."
            if g["durum"] == "hazirlaniyor":
                return f"#{g['id']} hâlâ hazırlanıyor."
            if g["durum"] == "hata" and not g["metin"]:
                return f"#{g['id']} üretilemedi: {g['hata']}. 'taslağı yeniden yaz' ile tekrar dene."
            etiket = " ".join("#" + h for h in g["hashtagler"])
            satirlar = [f"#{g['id']} — {TURLER[g['tur']]} ({g['durum']})",
                        f"Başlık: {g['baslik']}", "", g["metin"], "", etiket, "",
                        f"Resim fikri: {g['resim_fikri'] or '-'}"]
            if g["eksik"]:
                satirlar.append("Eksik: " + ", ".join(g["eksik"]))
            if g.get("sayfalar"):
                satirlar.append(f"Sayfalar ({len(g['sayfalar'])}): " + " | ".join(
                    f"{i}) {s.get('baslik') or '-'}" for i, s in enumerate(g["sayfalar"], 1)))
            if g.get("gorsel_kaynaklari"):
                satirlar.append("Resim kaynakları (paylaşırken açıklamaya eklenecek): " + " | ".join(g["gorsel_kaynaklari"]))
            if g.get("resim"):
                n = len(g.get("resimler") or [])
                satirlar.append(f"Resim: {g['resim']}" + (f" (+{n - 1} sayfa daha)" if n > 1 else ""))
            elif g.get("resim_hata"):
                satirlar.append(f"Resim çizilemedi: {g['resim_hata'][:80]}")
            if g.get("dogrulanmadi"):
                satirlar.append("Uyarı: kaynak bulunamadığı için doğrulanmadı, paylaşmadan önce kontrol et.")
            if g.get("kaynaklar"):
                satirlar.append("Kaynaklar: " + ", ".join(g["kaynaklar"]))
            return "\n".join(satirlar)

    def yeniden_yaz(self, eslesme="", istek="") -> str:
        with self._kilit:
            g = self._bul(eslesme, ("onay_bekliyor", "hata"))
            if not g:
                return "Yeniden yazılacak (onay bekleyen ya da hatalı) taslak bulunamadı."
            g["durum"], g["hata"] = "hazirlaniyor", None
            self._kaydet()
            gid = g["id"]
        threading.Thread(target=self._uret_ve_doldur, args=(gid, str(istek or "").strip() or "Daha iyi, daha özgün yaz."),
                         daemon=True).start()
        return f"#{gid} yeniden yazılıyor."

    def onayla(self, eslesme="") -> str:
        with self._kilit:
            soru = self._belirsiz(eslesme, ("onay_bekliyor",), "onayla")
            if soru:
                return soru
            g = self._bul(eslesme, ("onay_bekliyor",))
            if not g:
                return "Eşleşen, onay bekleyen paylaşım bulunamadı. 'paylaşım kuyruğu' de, numarasına göre seç ('birinciyi onayla')."
            g["durum"], g["onay_zamani"] = "onaylandi", self._simdi().isoformat()
            self._kaydet()
            ek = " (resim eksik, görsel aşaması gelince tamamlanacak)" if "resim" in g["eksik"] else ""
            return f"#{g['id']} onaylandı, paylaşım sırasına alındı.{ek}"

    def reddet(self, eslesme="") -> str:
        with self._kilit:
            soru = self._belirsiz(eslesme, ("onay_bekliyor", "hata", "onaylandi"), "reddet")
            if soru:
                return soru
            g = self._bul(eslesme, ("onay_bekliyor", "hata", "onaylandi"))
            if not g:
                return "Eşleşen paylaşım bulunamadı. 'paylaşım kuyruğu' de, numarasına göre seç ('ikinciyi reddet')."
            g["durum"] = "reddedildi"
            self._kaydet()
            return f"#{g['id']} reddedildi."

    def durum(self) -> str:
        with self._kilit:
            n = self._hafta_sayisi()
            say = lambda d: sum(1 for g in self.veri["gonderiler"] if g["durum"] == d)
            mod = self.veri["ayar"]["onay_modu"]
            s = (f"Son 7 gün: {n} paylaşım (hedef {HAFTA_MIN}-{HAFTA_MAX}). "
                 f"Hazırlanan: {say('hazirlaniyor')}, onay bekleyen: {say('onay_bekliyor')}, sırada: {say('onaylandi')}. "
                 f"Onay modu: {mod}.")
            if n < HAFTA_MIN:
                s += " Haftalık minimumun altındayız."
            bas = self.veri["ayar"]["baslangic"]
            if mod == "zorunlu" and bas and (self._simdi() - datetime.fromisoformat(bas)).days >= ONAY_SURESI_GUN:
                s += " Bir haftalık onay süresi doldu, istersen onaysız moda geçebilirsin."
            return s

    def onay_modu_ayarla(self, mod) -> str:
        k = _anahtar(mod)
        if "onaysiz" in k or "otomatik" in k:
            yeni = "onaysiz"
        elif "zorunlu" in k or "onayli" in k:
            yeni = "zorunlu"
        else:
            return "Mod 'onaysız' ya da 'zorunlu' olmalı."
        with self._kilit:
            self.veri["ayar"]["onay_modu"] = yeni
            self._kaydet()
        ek = " Güncel olay ve doğrulanmamış paylaşımlar yine onay ister." if yeni == "onaysiz" else ""
        return f"Onay modu: {yeni}.{ek}"

    # ------------------------------------------------------------------ beraber yapma oturumu (arayuz/sosyal_oturum.py)

    def oturum_kaydi(self, tur, konu):
        """Oturum için boş taslak açar. (kayıt, '') ya da kural engeli varsa (None, mesaj) döner."""
        tur = _tur_coz(tur)
        with self._kilit:
            engel = self._kural_engeli(tur, konu, False)
            if engel:
                return None, engel
            simdi = self._simdi().isoformat()
            g = {"id": uuid.uuid4().hex[:6], "tur": tur, "konu": konu, "metin": "", "baslik": "",
                 "hashtagler": [], "resim_fikri": "", "bilgi": "", "resim": "", "eksik": ["metin", "resim"],
                 "durum": "hazirlaniyor", "olusturma": simdi, "onay_zamani": None, "paylasim_zamani": None,
                 "medya_id": None, "kalici": False, "hata": None, "model": ""}
            for k, v in ESKI_KAYIT_ALANLARI.items():
                g.setdefault(k, json.loads(json.dumps(v)))
            g["dogrulanmadi"] = False
            self.veri["gonderiler"].append(g)
            if not self.veri["ayar"]["baslangic"]:
                self.veri["ayar"]["baslangic"] = simdi
            self._kaydet()
            return g, ""

    def oturum_kaydet(self) -> None:
        with self._kilit:
            self._kaydet()

    def oturum_bitir(self, gid: str, kullanici_onayi: bool) -> str:
        """Oturum bitti: kullanıcı onayladıysa 'onaylandi', otomatik moddaysa onay moduna göre durum seçilir."""
        with self._kilit:
            g = next((x for x in self.veri["gonderiler"] if x["id"] == gid), None)
            if g is None:
                return ""
            g["eksik"] = [e for e in ("metin", "resim") if not g.get(e)]
            if kullanici_onayi:
                g["durum"], g["onay_zamani"] = "onaylandi", self._simdi().isoformat()
            else:
                g["durum"] = self._durum_sec(g)
            self._kaydet()
            return g["durum"]

    def oturum_sil(self, gid: str) -> None:
        with self._kilit:
            self.veri["gonderiler"] = [x for x in self.veri["gonderiler"] if x["id"] != gid]
            self._kaydet()

    # ------------------------------------------------------------------ sonraki aşamalar için

    def paylasilacaklar(self) -> list:
        with self._kilit:
            return [dict(g) for g in self.veri["gonderiler"] if g["durum"] == "onaylandi"]

    def paylasildi_isaretle(self, gonderi_id: str, medya_id: str = "") -> None:
        with self._kilit:
            for g in self.veri["gonderiler"]:
                if g["id"] == gonderi_id:
                    g["durum"], g["medya_id"] = "paylasildi", medya_id
                    g["paylasim_zamani"] = self._simdi().isoformat()
            self._kaydet()

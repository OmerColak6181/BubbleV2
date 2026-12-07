"""
arayuz/sosyal_oturum.py

"Beraber yapma" modu: bilgi paylaşımını sohbetten + ayrı önizleme penceresinden birlikte hazırlar.

Akış (el yazısı notlardan):
  1. konuyu al
  2. araştırma mı, kullanıcının verdiği bilgi mi (alt başlık verdiyse onlar kullanılır, yoksa tutarlı alt başlıklar üretilir)
  3. her alt başlık ayrı yazılır -> kapak + kapanış + açıklama
  4. en son: tüm metinlerin birbiriyle uyumu, sonra resimlerin metinle uyumu denetlenir
  5. önizleme penceresi: resme/başlığa/yazıya tıklayıp düzenle; sohbetten komut ver; "onayla" ile kuyruğa girer

Özel sohbet modu: oturum açıkken sohbetten gelen HER mesaj buraya gelir (normal sohbet AI'sına gitmez, uydurmaz).
PaylasimliYurutucu.mod_kancalari üzerinden bağlanır; oturum bitince ('onayla', 'iptal', 45 dk boşta) mod kapanır.

Başlatma cümleleri: "bilgi paylaşımı yapalım", "paylaşım hazırlayalım: Linux'un tarihçesi", "beraber paylaşım yapalım".
Kendin hazırla (soru sormadan): "otomatik paylaşım hazırlayalım: konu ...".
"""

import json
import logging
import os
import random
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from arayuz import sosyal_gorsel as gorsel
from arayuz.sosyal_yonetici import _FOLD

logger = logging.getLogger("arayuz.sosyal_oturum")

GECICI_DIZIN = gorsel.KOK / "gecici"
ZAMAN_ASIMI_DK = float(os.environ.get("BUBBLE_OTURUM_ZAMAN_ASIMI_DK", "45"))
ALT_MAKS = 6          # kapak + 6 alt başlık + kapanış = 8 sayfa (Instagram carousel sınırı 10)
UZUN_BILGI_KELIME = 25

BASLAT = re.compile(r"(?:\b(?:beraber|birlikte)\b.*\bpaylasim|\bbilgi paylasimi\b|\bpaylasim\w*\s+(?:yapalim|hazirlayalim|olusturalim|baslayalim)|"
                    r"\b(?:yapalim|hazirlayalim|olusturalim)\b.*\bpaylasim)")
OTOMATIK = re.compile(r"\botomatik\b|\bkendin\b|\bsen (?:hazirla|yap)")
KONU_ISARETI = re.compile(r"(?:\bkonu(?:su)?\b\s*[:\-]?|\bhakkinda\b|\bkonulu\b|[:])\s*(.+)$", re.S)
NOARASTIR = re.compile(r"arastirma\s*(?:yapma|yapmasin|yapmadan|istemiyorum)|arastirmadan|arastirmasiz|arastirmasin|internete bakma|"
                       r"kendi bilgi|gerek yok|\bhayir\b|\byapma\b|ben (?:vereyim|yazacagim|yazayim)")
ARASTIR = re.compile(r"arastir|internete bak|\bara\b|\bbak\b|\bevet\b|\bolur\b|sen bul|tabii|tabi\b|yap\b")
ALT_ISARETI = re.compile(r"alt\s*basl\w*\s*(?:[:\-]|su|olsun|olarak)?\s*", re.S)
ONAY = re.compile(r"^(?:onayla|onayliyorum|tamam|tamamdir|olur|evet|bitir|bitti|devam|kuyruga al|paylasima al|hazir)\b")
IPTAL = re.compile(r"^(?:iptal|vazgec|vazgectim|birak|cik|kapat)\b|paylasimi iptal|oturumu kapat")
YENILE = re.compile(r"yenile|baska (?:bir )?(?:resim|foto)|resmi degistir|fotoyu degistir")
YUKLE = re.compile(r"(?:kendi|ben)\w*.*(?:yukle|ver\w*|koy\w*|sec\w*)|resim yukle|foto yukle|dosya sec")
PENCERE_AC = re.compile(r"onizleme\w*\s*(?:ac|goster)|pencere\w*\s*(?:ac|goster)")
BASLIK_DEGIS = re.compile(r"^\s*(?:baslik|basligi)\s*[:\-]\s*(.+)$|^\s*basligi\s+(.+?)\s+yap\b", re.S)
SIRA = {"birinci": 1, "ikinci": 2, "ucuncu": 3, "dorduncu": 4, "besinci": 5, "altinci": 6, "yedinci": 7, "sekizinci": 8}

KIMLIK = ("Sen Bubble'sın: kullanıcının masaüstünde yaşayan, meraklı, samimi küçük bir yapay zekâ asistanısın; "
          "Instagram paylaşımlarını hazırlıyorsun. Türkçe yaz, kısa ve doğal cümleler, reklam dili yok. "
          "Bilmediğini UYDURMA: tarih, sayı, isim, alıntıyı SADECE verilen bilgide varsa yaz. "
          "Yer tutucu (\"içerik bekleniyor\" gibi) ASLA yazma. Çıktı SADECE geçerli JSON, başka hiçbir şey yazma.")

ALT_SISTEM = (KIMLIK + "\nGörev: verilen konu için kaydırmalı paylaşımın alt başlıklarını belirle. "
              "Biçim: {\"alt_basliklar\": [\"...\"]}. 3-5 adet; her biri en fazla 6 kelime; birbirinden farklı, "
              "konuyu mantıklı sırayla (kronolojik ya da kavramsal) kapsasın. Kaynak bilgi varsa onda olmayan bir şeye başlık açma.")
BASLIK_SISTEM = (KIMLIK + "\nGörev: TEK bir alt başlığı açıkla. Biçim: {\"maddeler\": [\"...\"], \"resim\": \"...\"}. "
                 "3-4 madde; her madde 8-14 kelimelik TAM bir bilgi cümlesi (ne, nerede, neden, kaç, kim); başlığı tekrar etme. "
                 "Diğer alt başlıkların konusuna girme. resim: bu başlığı gösteren kısa (2-4 kelime) İngilizce somut arama ifadesi, "
                 "konunun kendi adını içersin (örn. \"Hagia Sophia interior\").")
KAPAK_SISTEM = (KIMLIK + "\nGörev: paylaşımın kapağını, kapanışını ve Instagram açıklamasını yaz. Biçim: "
                "{\"baslik\": \"...\", \"kapak_maddeler\": [\"...\"], \"kapak_resim\": \"...\", \"kapanis_baslik\": \"...\", "
                "\"kapanis_maddeler\": [\"...\"], \"kapanis_resim\": \"...\", \"metin\": \"...\", \"hashtagler\": [\"...\"]}. "
                "baslik: en fazla 8 kelime, dikkat çekici. kapak_maddeler: 1-2 kısa madde. kapanis_baslik: en fazla 6 kelime; "
                "kapanis_maddeler: 1-2 madde, takipçiye soru ya da çağrı. *_resim: 2-4 kelimelik İngilizce somut arama ifadesi "
                "(kapanışta ana konunun resmi). metin: 200-500 karakter; sayfalardakini tekrarlama, kısa giriş + takipçiye bir soru, hashtag yok. "
                "hashtagler: 5-8 adet, # olmadan.")
UYUM_SISTEM = (KIMLIK + "\nGörev: paylaşımdaki tüm metinleri (başlık, açıklama, sayfalar) birbiriyle ve kaynak bilgiyle tutarlılık "
               "açısından denetle: çelişki, gereksiz tekrar, kaynakta olmayan bilgi, üslup farkı. Sorun yoksa {\"uyumlu\": true}. "
               "Varsa {\"uyumlu\": false, \"sorunlar\": [\"...\"], \"baslik\": \"...\", \"metin\": \"...\", "
               "\"sayfalar\": [{\"baslik\": \"...\", \"maddeler\": [\"...\"], \"resim\": \"...\"}]} biçiminde düzeltilmiş TAM hâlini ver; "
               "sayfa sayısı ve sırası aynı kalsın.")
FOTO_SISTEM = (KIMLIK + "\nGörev: her sayfanın konusu ile ona konan fotoğrafın dosya adı uyuşuyor mu? "
               "Sadece {\"uygunsuz\": [sayfa numaraları]} döndür. Emin değilsen uygun say.")
SAYFA_DUZENLE_SISTEM = (KIMLIK + "\nGörev: tek bir sayfayı kullanıcının isteğine göre yeniden yaz. "
                        "Biçim: {\"baslik\": \"...\", \"maddeler\": [\"...\"], \"resim\": \"...\"} (3-4 madde, 8-14 kelimelik cümleler; "
                        "kapak/kapanışta 1-2 madde olabilir). Kaynakta olmayan bilgi ekleme.")
GENEL_DUZENLE_SISTEM = (KIMLIK + "\nGörev: verilen paylaşımı kullanıcının isteğine göre düzenle. Biçim: {\"baslik\": \"...\", \"metin\": \"...\", "
                        "\"hashtagler\": [\"...\"], \"sayfalar\": [{\"baslik\": \"...\", \"maddeler\": [\"...\"], \"resim\": \"...\"}]}. "
                        "Sayfa sayısı ve sırası aynı kalsın, istek sadece belli bir yeri ilgilendiriyorsa gerisine dokunma. "
                        "Kaynakta olmayan bilgi ekleme.")


def _kat(s) -> str:
    """Türkçe karakterleri sadeleştirir, uzunluğu KORUR (orijinal metinden dilimlemek için)."""
    return str(s or "").translate(_FOLD).lower()


def _jsonla(metin: str):
    m = re.search(r"\{.*\}", metin or "", flags=re.S)
    if not m:
        raise ValueError("JSON bulunamadı")
    return json.loads(m.group(0))


def _temiz_sayfa(d: dict, varsayilan_baslik: str = "") -> dict:
    return {"baslik": str(d.get("baslik") or varsayilan_baslik).strip()[:70],
            "maddeler": [str(x).strip()[:140] for x in (d.get("maddeler") or []) if str(x).strip()][:4],
            "resim": str(d.get("resim") or "").strip()[:80]}


def _liste_ayir(metin: str) -> list:
    parcalar = re.split(r"[,;\n]|\s+-\s+", metin)
    sonuc = []
    for p in parcalar:
        p = re.sub(r"^\s*(?:\d+\s*[.)]|[-*•])\s*", "", p).strip(" .\t")
        if p and p not in sonuc:
            sonuc.append(p[:70])
    return sonuc


class SosyalOturum(QObject):
    guncellendi = pyqtSignal()          # kayıt/resim değişti: önizleme yenilensin
    durum_degisti = pyqtSignal(str)     # önizleme penceresindeki durum satırı
    dosya_iste = pyqtSignal(int)        # sohbetten "3. resmi ben yükleyeceğim": pencerede dosya seçtir
    kapandi = pyqtSignal()
    _anaya = pyqtSignal(object)

    def __init__(self, yonetici):
        super().__init__()
        self.y = yonetici
        self._anaya.connect(self._cagir)
        self.tepsi = None
        self.pencere = None
        self.aktif = False
        self.mesgul = False
        self.durum_metni = ""
        self.aktif_sayfa = 0           # önizlemede şu an gösterilen sayfa (0 tabanlı)
        self.son_hareket = time.time()
        self._sifirla()
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._zaman_kontrol)
        self._zamanlayici.start(60_000)

    def _sifirla(self) -> None:
        self.g = None
        self.mod = "beraber"
        self.asama = ""
        self.bilgi = ""
        self.arastir = None
        self.alt = []
        self.alt_bubble = False
        self.sayfalar = []
        self._rnd = random.Random()

    def tepsi_baglan(self, tepsi) -> None:
        self.tepsi = tepsi

    @staticmethod
    def _cagir(f) -> None:
        try:
            f()
        except Exception:
            logger.exception("ana thread çağrısı hatası")

    # ------------------------------------------------------------------ sohbet kancası

    def kanca(self, mesaj, yanit, hata, bitti) -> bool:
        k = _kat(mesaj)
        if not self.aktif and not BASLAT.search(k):
            return False

        def cevap(metin: str) -> None:
            def f():
                for cb, arg in ((yanit, metin), (bitti, None)):
                    try:
                        cb(arg) if arg is not None else cb()
                    except Exception:
                        logger.exception("cevap callback hatası")
            self._anaya.emit(f)

        self.son_hareket = time.time()
        if self.mesgul:
            cevap(f"Şu an çalışıyorum ({self.durum_metni or 'bir iş sürüyor'}), bitince yazarım.")
            return True
        if not self.aktif:
            self._baslat(mesaj, k, cevap)
        else:
            self._asama_isle(mesaj, k, cevap)
        return True

    def _calistir(self, is_fn, cevap) -> None:
        """Uzun işi arka planda yürütür; bitince tek cevap gönderir."""
        self.mesgul = True

        def govde():
            try:
                metin = is_fn()
            except Exception as hata:
                logger.exception("oturum işi hatası")
                metin = f"Bir hata oldu: {str(hata)[:200]}. Tekrar dene ya da 'iptal' de."
                self._durum("")
            finally:
                self.mesgul = False
            cevap(metin or "Tamam.")
        threading.Thread(target=govde, daemon=True).start()

    # ------------------------------------------------------------------ başlangıç

    def _baslat(self, mesaj: str, k: str, cevap) -> None:
        self._sifirla()
        self.aktif = True
        self.mod = "otomatik" if OTOMATIK.search(k) else "beraber"
        konu = self._konu_cek(mesaj, k)
        self.asama = "konu"
        if konu and len(konu.split()) >= 1:
            self._konu_ayarla(konu, cevap)
        else:
            cevap("Tamam, birlikte hazırlıyoruz. Paylaşımın konusu ne? (Vazgeçersen 'iptal' de.)")

    @staticmethod
    def _konu_cek(mesaj: str, k: str) -> str:
        m = re.match(r"\s*(.+?)\s+(?:hakkinda|konulu|uzerine)\b", k)
        if m and BASLAT.search(k[m.end():]):
            return mesaj[m.start(1):m.end(1)].strip()
        m = KONU_ISARETI.search(k)
        if m:
            kuyruk = mesaj[m.start(1):].strip(" :-\n\t")
            return "" if BASLAT.search(_kat(kuyruk)) else kuyruk
        return ""

    def _konu_ayarla(self, konu: str, cevap) -> None:
        tur = "tarih" if re.search(r"tarih", _kat(konu)) else "bilgi"
        g, engel = self.y.oturum_kaydi(tur, konu)
        if g is None:
            self.asama = "konu"
            cevap(engel + "\nBaşka bir konu yaz ya da 'iptal' de.")
            return
        self.g = g
        self.asama = "kaynak"
        if self.mod == "beraber":
            self._pencere_ac()
        self._durum("Konu alındı")
        if self.mod == "otomatik":
            self.arastir = True
            self._calistir(self._boru_basliklar, cevap)
            return
        cevap(f"Konu: {konu}. Araştırma yapayım mı, yoksa sen bilgiyi mi vereceksin?\n"
              "• 'araştır' → internetten ben bakarım\n"
              "• 'araştırma yapma' + bilgiyi yaz → sadece yazdıklarından hazırlarım\n"
              "Alt başlıkların varsa da yaz ('alt başlıklar: a, b, c'), yoksa ben seçerim.")

    # ------------------------------------------------------------------ aşama yönlendirme

    def _asama_isle(self, mesaj: str, k: str, cevap) -> None:
        if IPTAL.search(k):
            self._kapat("iptal")
            cevap("Paylaşım hazırlama iptal edildi, taslak silindi. Normal sohbete döndüm.")
            return
        if PENCERE_AC.search(k):
            self._pencere_ac()
            cevap("Önizleme penceresini açtım.")
            return
        if self.asama == "konu":
            self._konu_ayarla(mesaj.strip(" :-\n\t"), cevap)
        elif self.asama == "kaynak":
            self._kaynak_isle(mesaj, k, cevap)
        elif self.asama == "bilgi":
            self._bilgi_isle(mesaj, k, cevap)
        elif self.asama == "alt_onay":
            self._alt_onay_isle(mesaj, k, cevap)
        elif self.asama == "duzenle":
            self._duzenle_isle(mesaj, k, cevap)
        else:
            cevap("Bir şey ters gitti, 'iptal' deyip baştan başlayabiliriz.")

    def _alt_ayikla(self, mesaj: str, k: str):
        """('alt başlıklar: ...' kısmı çıkarılmış mesaj, alt başlık listesi)"""
        m = ALT_ISARETI.search(k)
        if not m:
            return mesaj, []
        alt = _liste_ayir(mesaj[m.end():])
        return mesaj[:m.start()].strip(), alt[:ALT_MAKS]

    def _kaynak_isle(self, mesaj: str, k: str, cevap) -> None:
        govde, alt = self._alt_ayikla(mesaj, k)
        if alt:
            self.alt, self.alt_bubble = alt, False
        kg = _kat(govde)
        kelime = len(govde.split())
        if NOARASTIR.search(kg):
            self.arastir = False
            temiz = re.sub(NOARASTIR, " ", kg)
            bilgi = govde if len(re.sub(r"\W+", " ", temiz).split()) >= 8 else ""
            if bilgi:
                self.bilgi = bilgi.strip()
                self._calistir(self._boru_basliklar, cevap)
            else:
                self.asama = "bilgi"
                cevap("Peki, internete bakmıyorum. Bilgiyi buraya yaz ya da yapıştır; sadece ondan yazacağım. "
                      "(Bilgi vermeyeceksen 'yeter' de, genel bilgimle temkinli yazarım.)")
        elif kelime >= UZUN_BILGI_KELIME and not ARASTIR.search(kg[:40]):
            self.arastir, self.bilgi = False, govde.strip()   # uzun yazı = kendi içeriği
            self._calistir(self._boru_basliklar, cevap)
        elif ARASTIR.search(kg) or alt:
            self.arastir = True
            self._calistir(self._boru_basliklar, cevap)
        else:
            cevap("Araştırayım mı? 'araştır' ya da 'araştırma yapma' de (bilgiyi de yazabilirsin).")

    def _bilgi_isle(self, mesaj: str, k: str, cevap) -> None:
        govde, alt = self._alt_ayikla(mesaj, k)
        if alt:
            self.alt, self.alt_bubble = alt, False
        if not re.fullmatch(r"\s*(?:yeter|bu kadar|baska yok)\W*", _kat(govde)):
            self.bilgi = (self.bilgi + "\n" + govde).strip() if govde.strip() else self.bilgi
        self._calistir(self._boru_basliklar, cevap)

    def _alt_onay_isle(self, mesaj: str, k: str, cevap) -> None:
        govde, alt = self._alt_ayikla(mesaj, k)
        if not alt and ("," in mesaj or "\n" in mesaj.strip()):
            alt = _liste_ayir(mesaj)[:ALT_MAKS]
        if alt:
            self.alt, self.alt_bubble = alt, False
        elif not ONAY.search(k):
            cevap("Alt başlıklara 'olur' de ya da virgülle yeni listeyi yaz ('alt başlıklar: a, b, c').")
            return
        self._calistir(self._boru_sayfalar, cevap)

    # ------------------------------------------------------------------ üretim boru hattı

    def _durum(self, metin: str) -> None:
        self.durum_metni = metin
        self.durum_degisti.emit(metin)

    def _gecici_yaz(self) -> None:
        """Araştırma geçici olarak kaydedilir; oturum bitince silinir."""
        try:
            GECICI_DIZIN.mkdir(parents=True, exist_ok=True)
            (GECICI_DIZIN / f"{self.g['id']}.txt").write_text(self.bilgi, encoding="utf-8")
        except Exception:
            logger.exception("geçici araştırma yazılamadı")

    def _llm_json(self, sistem: str, kullanici: str, deneme: int = 2) -> dict:
        llm, son = self.y._llm_getir(), ""
        for _ in range(deneme):
            try:
                return _jsonla(llm.uret(sistem, kullanici))
            except Exception as hata:
                son = str(hata)
        raise RuntimeError(son or "model yanıtı çözülemedi")

    def _baglam(self) -> str:
        g = self.g
        if self.bilgi:
            kaynak = ("Kullanıcının verdiği bilgi (TEK kaynak; yazıda olmayan tarih/sayı/isim ekleme):\n" if not self.arastir
                      else "İnternet araştırması (kaynak):\n") + self.bilgi[:9000]
        else:
            kaynak = "Kaynak yok: genel ve doğru bildiklerinle yaz; kesin tarih, sayı, isim, alıntı yazma, emin değilsen o ayrıntıyı atla."
        return f"Konu: {g['konu']}\n\n{kaynak}"

    def _boru_basliklar(self) -> str:
        g = self.g
        if self.arastir and not self.bilgi:
            self._durum("İnternetten araştırıyorum…")
            bilgi, urller = self.y._arastir(g["konu"])
            self.bilgi = bilgi
            with self.y._kilit:
                g["kaynaklar"] = urller
            if bilgi:
                self._gecici_yaz()
        with self.y._kilit:
            g["arastirmasiz"] = not self.arastir
            g["dogrulanmadi"] = not self.bilgi
        uyari = ""
        if self.arastir and not self.bilgi:
            uyari = "Araştırmadan kaynak çıkmadı, genel bilgimle temkinli yazacağım (taslak 'doğrulanmadı' işaretli kalır). "
        if not self.alt:
            self._durum("Alt başlıkları belirliyorum…")
            d = self._llm_json(ALT_SISTEM, self._baglam())
            self.alt = _liste_ayir("\n".join(str(x) for x in d.get("alt_basliklar", [])))[:ALT_MAKS]
            self.alt_bubble = True
            if len(self.alt) < 2:
                raise RuntimeError("alt başlık üretilemedi")
        self.asama = "alt_onay"
        if self.mod == "beraber" and self.alt_bubble:
            self._durum("Alt başlıklar onay bekliyor")
            sayilar = "\n".join(f"{i}) {a}" for i, a in enumerate(self.alt, 1))
            return (f"{uyari}Alt başlıklar:\n{sayilar}\n\nOlur mu? 'olur' de, ya da yeni listeyi yaz ('alt başlıklar: a, b, c').")
        return self._boru_sayfalar(uyari)

    def _boru_sayfalar(self, uyari: str = "") -> str:
        g = self.g
        baglam = self._baglam()
        alt = list(self.alt)

        def yaz(i_ab):
            i, ab = i_ab
            self._durum(f"Alt başlık yazılıyor: {ab}")
            diger = "; ".join(a for a in alt if a != ab)
            d = self._llm_json(BASLIK_SISTEM, f"{baglam}\n\nTüm alt başlıklar (sıra): {'; '.join(alt)}\n"
                                              f"Şimdi açıklanacak: {ab}\nDiğerleri (tekrar etme): {diger}")
            sy = _temiz_sayfa(d, ab)
            sy["baslik"] = ab[:70]
            if not sy["maddeler"]:
                raise RuntimeError(f"'{ab}' için içerik üretilemedi")
            return sy

        with ThreadPoolExecutor(max_workers=3) as havuz:
            orta = list(havuz.map(yaz, list(enumerate(alt, 1))))

        self._durum("Kapak ve açıklama yazılıyor…")
        ozet = "\n".join(f"- {s['baslik']}: " + " ".join(s["maddeler"]) for s in orta)
        d = self._llm_json(KAPAK_SISTEM, f"{baglam}\n\nSayfalar:\n{ozet}")
        kapak = _temiz_sayfa({"baslik": d.get("baslik"), "maddeler": d.get("kapak_maddeler"), "resim": d.get("kapak_resim")}, g["konu"])
        kapanis = _temiz_sayfa({"baslik": d.get("kapanis_baslik"), "maddeler": d.get("kapanis_maddeler"),
                                "resim": d.get("kapanis_resim")}, "Sence?")
        etiketler = [re.sub(r"[^\w]", "", str(h), flags=re.U) for h in (d.get("hashtagler") or [])]
        with self.y._kilit:
            g["baslik"] = kapak["baslik"]
            g["metin"] = str(d.get("metin", "")).strip()
            g["hashtagler"] = [h for h in dict.fromkeys(etiketler) if h][:8]
            g["model"] = getattr(self.y._llm_getir(), "son_model", "")
            self.sayfalar = [kapak] + orta + [kapanis]
            self._senkron()
        if not g["metin"]:
            raise RuntimeError("açıklama metni üretilemedi")
        self.guncellendi.emit()

        self._uyum_kontrol(baglam)
        self._durum("Sayfalar çiziliyor…")
        self._ciz_hepsi()
        self._foto_denetle()
        self._durum("Hazır")
        self.asama = "duzenle"
        if self.mod == "otomatik":
            gid, n = g["id"], len(self.sayfalar)
            durum = self._bitir(False)
            return f"Paylaşım #{gid} hazır ({n} sayfa), durumu: {durum}. 'paylaşım kuyruğu' ile görebilirsin."
        self.guncellendi.emit()
        return (f"{uyari}Taslak hazır ({len(self.sayfalar)} sayfa), önizleme penceresinde. Resme, başlığa ya da yazıya tıklayıp "
                "düzenleyebilirsin; buradan da yazabilirsin: '3. resmi yenile', '2. resmi ben yükleyeceğim', "
                "'başlık: ...', ya da düzeltme isteğini düz yaz. Her şey tamamsa 'onayla'.")

    # ---- uyum denetimi (metinler), sonra resim denetimi

    def _uyum_kontrol(self, baglam: str) -> None:
        self._durum("Metinlerin uyumunu denetliyorum…")
        g = self.g
        try:
            tam = {"baslik": g["baslik"], "metin": g["metin"],
                   "sayfalar": [{k: s[k] for k in ("baslik", "maddeler", "resim")} for s in self.sayfalar]}
            d = self._llm_json(UYUM_SISTEM, f"{baglam}\n\nPaylaşım:\n{json.dumps(tam, ensure_ascii=False)}", deneme=1)
            if d.get("uyumlu", True):
                return
            ham = d.get("sayfalar")
            if not isinstance(ham, list) or len(ham) != len(self.sayfalar):
                return
            yeni = [_temiz_sayfa(x, self.sayfalar[i]["baslik"]) for i, x in enumerate(ham) if isinstance(x, dict)]
            if len(yeni) != len(self.sayfalar) or any(not s["maddeler"] for s in yeni):
                return
            with self.y._kilit:
                for s, n in zip(self.sayfalar, yeni):
                    s.update(baslik=n["baslik"], maddeler=n["maddeler"], resim=n["resim"] or s["resim"])
                g["baslik"] = str(d.get("baslik") or g["baslik"]).strip()
                self.sayfalar[0]["baslik"] = g["baslik"][:70]
                g["metin"] = str(d.get("metin") or g["metin"]).strip()
                self._senkron()
        except Exception:
            logger.exception("uyum denetimi atlandı")

    def _foto_denetle(self) -> None:
        """Sayfa metni ile Commons dosya adı uyuşmayan fotoğrafları bir kez yeniler."""
        try:
            liste = [{"no": i + 1, "konu": s["baslik"] + ": " + " ".join(s["maddeler"])[:160], "dosya": s.get("foto_baslik", "")}
                     for i, s in enumerate(self.sayfalar) if s.get("foto_baslik") and s.get("foto_baslik") != "kullanici"]
            if not liste:
                return
            self._durum("Resimlerin metinle uyumunu denetliyorum…")
            d = self._llm_json(FOTO_SISTEM, json.dumps(liste, ensure_ascii=False), deneme=1)
            for no in d.get("uygunsuz", []):
                if isinstance(no, int) and 1 <= no <= len(self.sayfalar):
                    self._ciz(no - 1, ara=True, yenile=True)
        except Exception:
            logger.exception("resim denetimi atlandı")

    # ---- çizim + kayıt senkronu

    def _ciz(self, i: int, ara: bool = False, yenile: bool = False) -> None:
        with self.y._kilit:
            sy = self.sayfalar[i]
            n = len(self.sayfalar)
            onceki = [s.get("stil") for s in self.sayfalar[:i]]
            gk = {"id": self.g["id"], "tur": self.g["tur"], "konu": self.g["konu"], "baslik": self.g["baslik"]}
        dizin = gorsel.RESIM_DIZINI / self.g["id"]
        hedef = gorsel.tek_sayfa_olustur(gk, sy, i + 1, n, dizin, self._rnd, onceki, ara, yenile)
        with self.y._kilit:
            sy["dosya"] = str(hedef)
            self._senkron()
        self.guncellendi.emit()

    def _ciz_hepsi(self) -> None:
        n = len(self.sayfalar)
        for i in range(n):
            self._durum(f"Sayfa {i + 1}/{n} çiziliyor…")
            self._ciz(i, ara=True)

    def _senkron(self) -> None:
        """Oturum durumunu kayda yazar (y._kilit altında çağrılır)."""
        g = self.g
        dosyalar = [s.get("dosya", "") for s in self.sayfalar if s.get("dosya")]
        g["sayfalar"] = [dict(s) for s in self.sayfalar]
        g["tahta"] = list(self.sayfalar[0]["maddeler"]) if self.sayfalar else []
        g["resimler"] = dosyalar
        g["gorsel_kaynaklari"] = [s["kredi"] for s in self.sayfalar if s.get("kredi")]
        g["resim_otomatik"] = True
        if dosyalar:
            g["resim"] = dosyalar[0]
            if "resim" in g["eksik"]:
                g["eksik"].remove("resim")
        if g.get("metin") and "metin" in g["eksik"]:
            g["eksik"].remove("metin")
        self.y.oturum_kaydet()

    def kayit_kopyasi(self) -> dict:
        """Önizleme penceresi için güvenli kopya."""
        with self.y._kilit:
            g = self.g or {}
            return {"id": g.get("id", ""), "baslik": g.get("baslik", ""), "metin": g.get("metin", ""),
                    "hashtagler": list(g.get("hashtagler", [])), "sayfalar": [dict(s) for s in self.sayfalar],
                    "asama": self.asama, "mod": self.mod, "mesgul": self.mesgul, "durum": self.durum_metni}

    # ------------------------------------------------------------------ düzenleme (sohbet komutları)

    def _sayfa_no(self, k: str):
        n = len(self.sayfalar)
        if re.search(r"son sayfa|kapanis|sonuncu", k):
            return n
        if re.search(r"\bkapak\b|ilk sayfa", k):
            return 1
        m = re.search(r"\b(\d{1,2})\s*\.?\s*(?:sayfa|resm|foto|slayt)", k)
        if m:
            return int(m.group(1)) if 1 <= int(m.group(1)) <= n else None
        for kel, v in SIRA.items():
            if re.search(kel + r"\w*\s*(?:sayfa|resm|foto)", k):
                return v if v <= n else None
        return None

    def _duzenle_isle(self, mesaj: str, k: str, cevap) -> None:
        no = self._sayfa_no(k)
        sayfa = (no or self.aktif_sayfa + 1)
        if ONAY.search(k) and len(k.split()) <= 4:
            self._calistir(lambda: self._onayla_ic(), cevap)
            return
        m = BASLIK_DEGIS.search(k)
        if m:
            sp = m.span(1) if m.group(1) else m.span(2)
            yeni = mesaj[sp[0]:sp[1]].strip()
            self._calistir(lambda: self._baslik_ic(yeni), cevap)
            return
        alt_m = re.match(r"^\s*alt\s*basl\w*\s*[:\-]", k)
        if alt_m:
            alt = _liste_ayir(mesaj[alt_m.end():])[:ALT_MAKS]
            if len(alt) >= 2:
                self.alt, self.alt_bubble = alt, False
                self._calistir(self._boru_sayfalar, cevap)
                return
        if re.search(r"resm|foto", k) and YENILE.search(k):
            self._calistir(lambda: self._resim_yenile_ic(sayfa - 1), cevap)
            return
        if re.search(r"resm|foto|dosya", k) and YUKLE.search(k):
            self.dosya_iste.emit(sayfa - 1)
            cevap(f"{sayfa}. sayfa için önizleme penceresinde dosya seçme açıldı; seçip ✓ ile onayla.")
            return
        if no:
            self._calistir(lambda: self._sayfa_duzenle_ic(no - 1, mesaj), cevap)
        else:
            self._calistir(lambda: self._genel_duzenle_ic(mesaj), cevap)

    def _onayla_ic(self) -> str:
        gid = self.g["id"]
        durum = self._bitir(True)
        return f"Paylaşım #{gid} onaylandı ({durum}), kuyruğa alındı. Normal sohbete döndüm."

    def _baslik_ic(self, yeni: str) -> str:
        yeni = yeni.strip(" \"'")[:80]
        if not yeni:
            return "Yeni başlığı yaz: 'başlık: ...'"
        self.baslik_guncelle(yeni)
        return f"Başlık güncellendi: {yeni}"

    def _resim_yenile_ic(self, i: int) -> str:
        self._durum(f"{i + 1}. sayfanın resmi yenileniyor…")
        self._ciz(i, ara=True, yenile=True)
        self._durum("Hazır")
        s = self.sayfalar[i]
        return f"{i + 1}. sayfa yenilendi" + ("" if s.get("foto") else " (uygun telifsiz resim bulamadım, tahta/poster olarak çizdim)") + "."

    def _sayfa_duzenle_ic(self, i: int, istek: str) -> str:
        s = self.sayfalar[i]
        self._durum(f"{i + 1}. sayfa yeniden yazılıyor…")
        d = self._llm_json(SAYFA_DUZENLE_SISTEM, f"{self._baglam()}\n\nMevcut sayfa: {json.dumps({k: s[k] for k in ('baslik', 'maddeler', 'resim')}, ensure_ascii=False)}\n"
                                                  f"Kullanıcının isteği: {istek}")
        yeni = _temiz_sayfa(d, s["baslik"])
        if not yeni["maddeler"]:
            return "Bu isteği uygulayamadım, başka türlü söyler misin?"
        with self.y._kilit:
            s.update(baslik=yeni["baslik"], maddeler=yeni["maddeler"])
            if yeni["resim"] and yeni["resim"] != s.get("resim"):
                s["resim"] = yeni["resim"]
            if i == 0:
                self.g["baslik"] = s["baslik"]
        self._ciz(i, ara=False)
        self._durum("Hazır")
        return f"{i + 1}. sayfa güncellendi, önizlemeye bak."

    def _genel_duzenle_ic(self, istek: str) -> str:
        g = self.g
        self._durum("Düzeltme uygulanıyor…")
        tam = {"baslik": g["baslik"], "metin": g["metin"], "hashtagler": g["hashtagler"],
               "sayfalar": [{k: s[k] for k in ("baslik", "maddeler", "resim")} for s in self.sayfalar]}
        d = self._llm_json(GENEL_DUZENLE_SISTEM, f"{self._baglam()}\n\nMevcut paylaşım:\n{json.dumps(tam, ensure_ascii=False)}\n\nİstek: {istek}")
        ham = d.get("sayfalar")
        if not isinstance(ham, list) or len(ham) != len(self.sayfalar):
            return "Düzeltmeyi uygulayamadım. Hangi sayfa ya da açıklama olduğunu söyle (örn. '2. sayfayı kısalt')."
        yeni = [_temiz_sayfa(x, self.sayfalar[i]["baslik"]) for i, x in enumerate(ham) if isinstance(x, dict)]
        if len(yeni) != len(self.sayfalar) or any(not s["maddeler"] for s in yeni):
            return "Düzeltme eksik geldi, uygulamadım. Biraz daha net söyler misin?"
        degisen = []
        with self.y._kilit:
            for i, (s, n) in enumerate(zip(self.sayfalar, yeni)):
                if (s["baslik"], s["maddeler"]) != (n["baslik"], n["maddeler"]):
                    degisen.append(i)
                s.update(baslik=n["baslik"], maddeler=n["maddeler"])
                if n["resim"] and n["resim"] != s.get("resim"):
                    s["resim"], s["kullanici_foto"] = n["resim"], s.get("kullanici_foto")
            g["baslik"] = str(d.get("baslik") or g["baslik"]).strip()[:80]
            self.sayfalar[0]["baslik"] = g["baslik"][:70]
            g["metin"] = str(d.get("metin") or g["metin"]).strip()
            if isinstance(d.get("hashtagler"), list):
                g["hashtagler"] = [h for h in dict.fromkeys(re.sub(r"[^\w]", "", str(x), flags=re.U) for x in d["hashtagler"]) if h][:8]
            self._senkron()
        for i in (degisen or []):
            self._durum(f"Sayfa {i + 1} çiziliyor…")
            self._ciz(i, ara=False)
        self.guncellendi.emit()
        self._durum("Hazır")
        return "Güncelledim, önizlemeye bak." + (f" Değişen sayfalar: {', '.join(str(i + 1) for i in degisen)}." if degisen else "")

    # ------------------------------------------------------------------ önizleme penceresinden gelen düzenlemeler
    # (ana thread'den çağrılır; ağır kısım arka planda)

    def _arka(self, is_fn) -> None:
        if self.mesgul or self.g is None:
            self._durum("Meşgulüm, bir saniye…")
            return
        self.mesgul = True

        def govde():
            try:
                is_fn()
            except Exception:
                logger.exception("pencere düzenlemesi hatası")
            finally:
                self.mesgul = False
                self._durum("Hazır")
        threading.Thread(target=govde, daemon=True).start()

    def sayfa_metni_guncelle(self, i: int, baslik: str, maddeler: list) -> None:
        if not (0 <= i < len(self.sayfalar)) or not (baslik.strip() or maddeler):
            return
        with self.y._kilit:
            self.sayfalar[i].update(baslik=baslik.strip()[:70], maddeler=[m.strip()[:140] for m in maddeler if m.strip()][:4])
            if i == 0:
                self.g["baslik"] = self.sayfalar[i]["baslik"]
            self._senkron()
        self._arka(lambda: self._ciz(i, ara=False))

    def sayfa_resmi_yenile(self, i: int) -> None:
        if 0 <= i < len(self.sayfalar):
            with self.y._kilit:
                self.sayfalar[i].pop("kullanici_foto", None)
            self._arka(lambda: self._ciz(i, ara=True, yenile=True))

    def sayfa_resmi_yukle(self, i: int, yol: str) -> None:
        if not (0 <= i < len(self.sayfalar)) or not Path(yol).is_file():
            return
        hedef_dizin = gorsel.RESIM_DIZINI / self.g["id"] / "kullanici"
        hedef_dizin.mkdir(parents=True, exist_ok=True)
        hedef = hedef_dizin / f"{i + 1}{Path(yol).suffix.lower() or '.jpg'}"
        shutil.copyfile(yol, hedef)
        with self.y._kilit:
            self.sayfalar[i]["kullanici_foto"] = str(hedef)
        self._arka(lambda: self._ciz(i, ara=False))

    def aciklama_guncelle(self, metin: str) -> None:
        if metin.strip():
            with self.y._kilit:
                self.g["metin"] = metin.strip()
                self._senkron()
            self.guncellendi.emit()

    def etiket_guncelle(self, metin: str) -> None:
        with self.y._kilit:
            self.g["hashtagler"] = [h for h in dict.fromkeys(re.sub(r"[^\w]", "", x, flags=re.U) for x in metin.split()) if h][:8]
            self._senkron()
        self.guncellendi.emit()

    def baslik_guncelle(self, yeni: str) -> None:
        with self.y._kilit:
            self.g["baslik"] = yeni[:80]
            if self.sayfalar:
                self.sayfalar[0]["baslik"] = yeni[:70]
            self._senkron()
        if self.sayfalar:
            self._ciz(0, ara=False)

    def onayla_pencere(self) -> None:
        """Pencerenin ✓ Onayla düğmesi."""
        if self.g is None or self.asama != "duzenle":
            return
        self._arka(lambda: self._bildir(self._onayla_ic()))

    def iptal_pencere(self) -> None:
        if self.g is not None:
            self._kapat("iptal")
            self._bildir("Paylaşım hazırlama iptal edildi, taslak silindi.")

    def _bildir(self, metin: str) -> None:
        if self.tepsi is not None:
            self._anaya.emit(lambda: self.tepsi.showMessage("Bubble", metin, self.tepsi.MessageIcon.Information, 5000))

    # ------------------------------------------------------------------ pencere + kapanış

    def _pencere_ac(self) -> None:
        def f():
            from arayuz.sosyal_onizleme import OnizlemePenceresi
            if self.pencere is None:
                self.pencere = OnizlemePenceresi(self)
            self.pencere.goster()
        self._anaya.emit(f)

    def _bitir(self, kullanici_onayi: bool) -> str:
        gid = self.g["id"]
        with self.y._kilit:
            self._senkron()
            self.g["bilgi"] = ""   # araştırma geçiciydi: kayıtta tutulmaz
        durum = self.y.oturum_bitir(gid, kullanici_onayi)
        self._kapat("bitti", sil=False)
        return durum

    def _kapat(self, neden: str, sil: bool = True) -> None:
        g = self.g
        if g is not None:
            try:
                (GECICI_DIZIN / f"{g['id']}.txt").unlink(missing_ok=True)
            except Exception:
                pass
            if sil and neden == "iptal":
                self.y.oturum_sil(g["id"])
                shutil.rmtree(gorsel.RESIM_DIZINI / g["id"], ignore_errors=True)
            elif sil and neden == "zaman":
                if g.get("sayfalar") and g.get("metin"):     # taslak hazırdı: onay bekleyen olarak kalsın
                    self.y.oturum_bitir(g["id"], False)
                    g["durum"] = "onay_bekliyor"
                    self.y.oturum_kaydet()
                else:
                    self.y.oturum_sil(g["id"])
        self.aktif = False
        self.mesgul = False
        self._sifirla()
        self.durum_metni = ""
        pencere, self.pencere = self.pencere, None

        def kapat_pencere():
            if pencere is not None:
                pencere.hide()
                pencere.deleteLater()
            self.kapandi.emit()
        self._anaya.emit(kapat_pencere)

    def _zaman_kontrol(self) -> None:
        if self.aktif and not self.mesgul and time.time() - self.son_hareket > ZAMAN_ASIMI_DK * 60:
            self._kapat("zaman")
            self._bildir("Paylaşım hazırlama modu boşta kaldığı için kapandı.")

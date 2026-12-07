"""
arayuz/sorun_yonetici.py

Bubble "sorun çözücü": hata resmi / sorun metni -> aşama aşama, arka planda, kayıtlı ilerleyen iş.

Bu teslimdeki aşama:  1) TEŞHİS  (resmi oku -> arama sorguları -> internetten araştır -> olası nedenler)
Teşhis bitince DURUR ve nedenleri listeler. Sonraki aşamalar (çözüm planı, uygulama, doğrulama, onay)
AŞAMALAR / SIRA tablosuna eklenir; motor hazır.

Sohbet kancası (PaylasimliYurutucu.mod_kancalari): SADECE sorunla ilgili cümleleri yakalar, diğer mesajlar
normal sohbete gider (iş dakikalarca sürerken sohbet kullanılabilir). Komutlar doğal cümle, alt tire yok:
  "bu hatayı çözelim" (+ resim)  | "sorunun durumu" | "sorunun sonucu" | "ek bilgi: ..."
  "sorunu sürdür"                | "sorunu iptal et" | "sorun kayıtlarını sil"
İlerleme/sonuç tepsi bildirimiyle gelir; tam metin "sorunun sonucu" ile.
Bu aşamada sistemde HİÇBİR şey değiştirilmez/çalıştırılmaz (sadece okuma + internet araştırması).
"""

import json
import logging
import os
import re
import signal
import subprocess
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from cekirdek.sorun_is import IsDeposu
from cekirdek.sorun_llm import SorunLLM, SorunLLMHatasi, SorunLimitHatasi, SorunIptal

logger = logging.getLogger("arayuz.sorun_yonetici")

_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})

BASLAT = re.compile(r"\b(?:sorun|hata|problem)\w*\s+(?:coz|incele|arastir)\w*|\bsorun\s+(?:cozme|cozucu|giderme)\b")
SORUN_KELIMESI = re.compile(r"\b(?:hata|sorun|problem|bozuk|acilmiyor|calismiyor)")
DURUM = re.compile(r"\bsorun\w*\s+(?:durum\w*|ne\s+alemde|ne\s+durumda)|\bsorun\w*\s+(?:nerede|neye geldi)")
SONUC = re.compile(r"\bsorun\w*\s+(?:sonuc\w*|ozet\w*|rapor\w*)")
NEDEN = re.compile(r"\bsorun\w*\s+nedenler\w*|\bnedenleri\s+(?:goster|listele|say)")
CEVAP_ATLA = re.compile(r"\b(?:atla\w*|hayir|olmaz|yapma\w*|istemiyorum)\b")
CEVAP_EVET = re.compile(r"\b(?:evet|onayla\w*|olur|tamam|yap|calistir\w*|uygula\w*|dene\w*|baslat\w*)\b")
CEVAP_YAPTIM = re.compile(r"\b(?:yaptim|yapildi|bitti|tamam|calistirdim|oldu)\b")
CEVAP_COZULMEDI = re.compile(r"\b(?:cozulmedi|duzelmedi|olmadi|hala|ayni\s+hata|calismiyor|degil)\b")
CEVAP_COZULDU = re.compile(r"\b(?:cozuldu|duzeldi|calisti|oldu|evet|tamam)\b")
SURDUR = re.compile(r"\bsorun\w*\s+(?:surdur\w*|devam\w*)")
IPTAL = re.compile(r"\bsorun\w*\s+(?:iptal\w*|birak\w*|durdur\w*)")
PLAN = re.compile(r"\bsorun\w*\s+(?:plan\w*|yapilacak\w*|cozumler\w*)")
SIL = re.compile(r"\bsorun\w*\s+(?:kayit\w*|is\w*)\s*(?:sil\w*|temizle\w*)|\bsorunlari\s+sil")
EK_BILGI = re.compile(r"^\s*ek\s+bilgi\s*[:\-]?\s*(.+)$", re.S | re.I)
EK_BLOGU = re.compile(r"\n*Ekli dosyalar \(diskte kayıtlı\):\n(.*)$", re.S)
RESIM_SATIRI = re.compile(r"^- (/.+?) \(", re.M)
RESIM_YOLU = re.compile(r"(/[^\s'\"]+\.(?:png|jpe?g|webp|gif))", re.I)

GORSEL_SISTEM = ("Ekran görüntüsündeki hata/sorunu OKU. Görünen yazıyı aynen aktar, TAHMİN YÜRÜTME, yorum katma. "
                 "Çıktı SADECE JSON: {\"hata_metni\": \"görünen hata yazısı aynen\", \"program\": \"hangi program/sistem/site\", "
                 "\"goruntu_ozeti\": \"1-2 cümle\", \"okunamayan\": \"okunamayan kısım varsa ne\"}")
SORGU_SISTEM = ("Bir bilgisayar sorununu araştırmak için arama sorguları üret. Çıktı SADECE JSON: {\"sorgular\": [\"...\"]}. "
                "2-3 sorgu; her biri 2-8 kelime; hata metnini ve program adını içersin; en az biri İngilizce olsun; "
                "sürüm/işletim sistemi biliniyorsa ekle, bilinmiyorsa uydurma.")
NEDEN_SISTEM = ("Bilgisayar sorunu teşhis uzmanısın. Sorunu ve numaralı KAYNAKLARI al, olası nedenleri çıkar. "
                "KURALLAR: Sadece kaynaklarda ya da sorunun kendisinde dayanağı olan nedenleri yaz; dayanak yoksa "
                "\"kaynak\": [] bırak ve açıklamada 'kaynaklarda doğrulanmadı' de. Komut, sürüm, dosya yolu UYDURMA. "
                "Bilmiyorsan 'emin değilim' yaz. Çıktı SADECE JSON: {\"nedenler\": [{\"ad\": \"kısa\", \"aciklama\": "
                "\"1-2 cümle\", \"olasilik\": \"yuksek|orta|dusuk\", \"kaynak\": [kaynak numaraları], "
                "\"dogrulama\": \"bu nedenin doğru olup olmadığı hangi kontrolle anlaşılır (kısa)\"}], "
                "\"eksik_bilgi\": [\"çözümü netleştirmek için eksik olan bilgi\"]}. 3-6 neden, en olası başta.")

# ---- komut risk sınıflandırması (kod karar verir, model değil) --------------------------------------------
# YASAK: plana hiç girmez. "muzik" = korunan servis (muzik.service asla durdurulamaz/dokunulamaz).
YASAK = re.compile(r"rm\s+-\S*\s+(?:/|~|\$HOME|\*)(?:\s|$)|:\(\)\s*\{|\bmkfs|\bdd\s+.*of=/dev/|--no-preserve-root|"
                   r"(?:curl|wget)[^|]*\|\s*(?:sudo\s+)?(?:ba)?sh\b|>\s*/dev/sd|muzik", re.I)
TEHLIKELI = re.compile(r"\b(?:rm|rmdir|dd|shred|kill|killall|pkill|reboot|shutdown|poweroff|halt|fdisk|parted|wipefs|truncate)\b|"
                       r"\bsystemctl\s+(?:stop|disable|mask|restart)\b|\bapt(?:-get)?\s+(?:remove|purge|autoremove)\b|"
                       r"\b(?:chmod|chown)\s+-R|\bpip3?\s+uninstall|\b(?:snap|flatpak)\s+(?:remove|uninstall)", re.I)
DEGISTIRICI = re.compile(r"\bsudo\b|\b(?:apt(?:-get)?|snap|flatpak|pip3?|npm|cargo)\s+(?:install|update|upgrade|refresh)\b|"
                         r"\b(?:mv|cp|mkdir|touch|tee|chmod|chown|ln|sed\s+-i)\b|\bsystemctl\s+(?:start|enable|reload)\b|"
                         r"(?<![<>])>{1,2}(?!>)|\bgit\s+(?:clone|pull|checkout|reset)\b", re.I)
RISK_SIRASI = {"oku": 0, "degistir": 1, "tehlikeli": 2}


def risk_belirle(komut: str, model_riski: str = "oku") -> str:
    kod = "tehlikeli" if TEHLIKELI.search(komut) else "degistir" if DEGISTIRICI.search(komut) else "oku"
    model_riski = model_riski if model_riski in RISK_SIRASI else "degistir"
    return max(kod, model_riski, key=lambda r: RISK_SIRASI[r])


PLAN_SQ_SISTEM = ("Bilgisayar sorunu için ÇÖZÜM arama sorguları üret. Çıktı SADECE JSON: {\"sorgular\": [\"...\"]}. "
                  "En olası 2-3 nedenin her biri için 'nasıl düzeltilir' türü kısa (2-8 kelime) sorgu; biri İngilizce olsun. "
                  "Uydurma sürüm/komut yazma.")
PLAN_SISTEM = ("Linux (Ubuntu/KDE) sorun çözme planlayıcısısın. Sorunu, olası nedenleri ve numaralı KAYNAKLARI al; "
               "ÇÖZÜM PLANI yaz. KURALLAR: 2-5 çözüm; sıra = en olası ve en az riskli olan önce; her çözümde en fazla 4 komut; "
               "komutlar listesine SADECE çözümü uygulayan komutları yaz; 'zaten kurulu mu', 'sürüm kaç' gibi ön kontrol "
               "komutlarını KOYMA (kontrol için doğrulama alanı var); "
               "komutlar kaynaklarda/sorunda dayanak bulmalı, UYDURMA komut/paket/yol yazma, dayanak yoksa \"kaynak\": [] bırak; "
               "silme/durdurma/sistem geneli değişikliği ancak gerçekten gerekliyse ve sona doğru koy; her çözüme, sorunun düzelip "
               "düzelmediğini ölçen ZARARSIZ (yalnızca okuyan) bir doğrulama komutu yaz, komutla ölçülemiyorsa 'elle' alanına "
               "kullanıcıya ne yaptırılacağını yaz; her çözüme geri alma yolu yaz. Çıktı SADECE JSON: {\"cozumler\": [{\"ad\": \"kısa\", "
               "\"neden_no\": 1, \"aciklama\": \"1-2 cümle\", \"komutlar\": [{\"komut\": \"...\", \"aciklama\": \"ne yapar\", "
               "\"risk\": \"oku|degistir|tehlikeli\"}], \"dogrulama\": {\"komut\": \"...\", \"basari\": \"hangi çıktı/çıkış kodu = "
               "çözüldü\", \"elle\": \"\"}, \"geri_alma\": \"...\", \"kaynak\": [numaralar]}], \"eksik_bilgi\": [\"...\"]}")

DOGRULAMA_SISTEM = ("Bir çözümün sorunu giderip gidermediğini komut çıktısına bakarak değerlendir. SADECE çıktıdaki kanıta dayan, "
                    "tahmin yürütme; çıktıdan karar verilemiyorsa null de. Çıktı SADECE JSON: "
                    "{\"cozuldu\": true|false|null, \"gerekce\": \"1 cümle\"}")
APT_Y = re.compile(r"\b(apt(?:-get)?)\s+(install|upgrade|full-upgrade)\b(?!.*\s(?:-y|--yes|-qq)\b)")
SUDO_SIFRE = re.compile(r"password is required|a terminal is required|no tty present|sudo: a password", re.I)


def _kat(s) -> str:
    return str(s or "").translate(_FOLD).lower()


def _jsonla(metin: str):
    m = re.search(r"\{.*\}", metin or "", flags=re.S)
    if not m:
        raise ValueError("JSON yok")
    return json.loads(m.group(0))


def ekleri_ayikla(mesaj: str):
    """(ek bloğu çıkarılmış metin, diskte var olan resim yolları)"""
    resimler = []
    m = EK_BLOGU.search(mesaj)
    govde = mesaj
    if m:
        govde = mesaj[:m.start()].strip()
        resimler += [y for y in RESIM_SATIRI.findall(m.group(1))]
    resimler += RESIM_YOLU.findall(govde)
    sonuc = []
    for y in resimler:
        if y not in sonuc and Path(y).is_file():
            sonuc.append(y)
    return govde, sonuc


class SorunYonetici(QObject):
    _anaya = pyqtSignal(object)

    def __init__(self, arastirma_yetenegi=None, llm=None, depo=None):
        super().__init__()
        self._anaya.connect(self._cagir)
        self.arastirma = arastirma_yetenegi
        self.llm = llm or SorunLLM()
        self.depo = depo or IsDeposu()
        self.tepsi = None
        self._thread = None
        self._iptal = threading.Event()
        self._soru = None                      # bekleyen soru türü: onay | elle | son
        self._cevap = None
        self._cevap_olayi = threading.Event()
        # Aşama tablosu: yeni aşama = bir fonksiyon + SIRA'ya ad eklemek. Fonksiyon "devam" ya da "bekle" döner.
        self.asamalar = {"teshis": self._asama_teshis, "plan": self._asama_plan, "uygula": self._asama_uygula}
        self.sira = ["teshis", "plan", "uygula"]

    # ------------------------------------------------------------------ yardımcılar

    @staticmethod
    def _cagir(f) -> None:
        try:
            f()
        except Exception:
            logger.exception("ana thread çağrısı hatası")

    def tepsi_baglan(self, tepsi) -> None:
        self.tepsi = tepsi

    def _bildir(self, metin: str) -> None:
        if self.tepsi is None:
            return
        kisa = metin if len(metin) <= 230 else metin[:227] + "..."
        self._anaya.emit(lambda: self.tepsi.showMessage("Bubble · sorun", kisa, self.tepsi.MessageIcon.Information, 6000))

    def _calisiyor_mu(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def acilista_kontrol(self) -> None:
        """Bubble yeniden başladığında yarım kalan iş varsa haber ver (kendiliğinden başlatmaz)."""
        is_ = self.depo.sonuncu()
        if is_ and is_.get("durum") in ("calisiyor", "limit_bekliyor", "onay_bekliyor"):
            is_["durum"] = "yarim"
            self.depo.olay(is_, "Bubble yeniden başladı, iş yarım kaldı")
            self._bildir("Yarım kalan bir sorun işi var. Devam etmek için 'sorunu sürdür' de.")

    # ------------------------------------------------------------------ sohbet kancası

    def kanca(self, mesaj, yanit, hata, bitti) -> bool:
        govde, resimler = ekleri_ayikla(mesaj)
        k = _kat(govde)

        def cvp(metin: str) -> bool:
            for cb, arg in ((yanit, metin), (bitti, None)):
                try:
                    cb(arg) if arg is not None else cb()
                except Exception:
                    logger.exception("cevap callback hatası")
            return True

        son = self.depo.sonuncu()
        if SIL.search(k):
            return cvp(self._sil())
        if IPTAL.search(k):
            return cvp(self._iptal_et(son))
        if self._soru and self._calisiyor_mu():
            a = self._cevap_coz(k, self._soru)
            if a:
                self._cevap = a
                self._cevap_olayi.set()
                return cvp("Tamam, devam ediyorum.")
        if SURDUR.search(k):
            return cvp(self._surdur(son))
        if NEDEN.search(k):
            return cvp((son or {}).get("teshis_metni") or "Henüz teşhis sonucu yok. 'sorunun durumu' diyebilirsin.")
        if PLAN.search(k):
            return cvp((son or {}).get("plan_metni") or "Henüz bir çözüm planı yok. 'sorunun durumu' diyebilirsin.")
        if SONUC.search(k):
            return cvp((son or {}).get("sonuc_metni") or "Henüz gösterecek bir sonuç yok. 'sorunun durumu' diyebilirsin.")
        if DURUM.search(k):
            return cvp(self._durum_metni(son))
        m = EK_BILGI.match(govde)
        if m and son and son.get("durum") in ("bitti", "ek_bilgi_bekliyor", "yarim", "hata"):
            return cvp(self._ek_bilgi(son, m.group(1).strip()))
        if BASLAT.search(k) or (resimler and SORUN_KELIMESI.search(k)):
            return cvp(self._yeni(govde, resimler))
        return False

    # ------------------------------------------------------------------ komutlar

    def _yeni(self, metin: str, resimler: list) -> str:
        if self._calisiyor_mu():
            return "Şu an bir sorun üzerinde çalışıyorum. 'sorunun durumu' de ya da bitince yenisini ver."
        if not resimler and len(BASLAT.sub(" ", _kat(metin)).split()) < 3:
            return "Hangi sorun? Hata resmini ekle ya da sorunu yaz, sonra 'bu hatayı çözelim' de."
        is_ = self.depo.yeni(metin.strip(), resimler, self.sira[0])
        self._baslat_is(is_["id"])
        return ("Sorunu aldım, arka planda inceliyorum" + (f" ({len(resimler)} resim)" if resimler else "") +
                ". Dakikalar sürebilir; sohbete devam edebilirsin. Bitince tepsiden haber veririm, "
                "ilerleme için 'sorunun durumu' de.")

    def _surdur(self, son) -> str:
        if not son:
            return "Sürdürülecek bir sorun işi yok."
        if self._calisiyor_mu():
            b = son.get("bekleme") or {}
            kalan = int(b.get("bitis", 0) - time.time())
            return "Zaten çalışıyorum" + (f" (API limiti için ~{kalan} sn bekliyorum)." if kalan > 0 else ".")
        if son.get("durum") in ("bitti", "iptal"):
            return "Bu iş zaten bitmiş/iptal edilmiş."
        self._baslat_is(son["id"])
        return "Kaldığım yerden sürdürüyorum."

    def _iptal_et(self, son) -> str:
        if not son or son.get("durum") in ("bitti", "iptal"):
            return "İptal edilecek aktif bir sorun işi yok."
        self._iptal.set()
        if not self._calisiyor_mu():
            son["durum"] = "iptal"
            self.depo.olay(son, "Kullanıcı iptal etti")
        return "Durduruyorum. Kayıtlar (neler denendi) silinmeden duruyor; silmek istersen 'sorun kayıtlarını sil' de."

    def _sil(self) -> str:
        if self._calisiyor_mu():
            return "Çalışan bir iş var; önce 'sorunu iptal et' de."
        n = self.depo.bitenleri_sil()
        return f"{n} biten/iptal sorun kaydı silindi." if n else "Silinecek biten kayıt yok."

    def _ek_bilgi(self, is_: dict, bilgi: str) -> str:
        if self._calisiyor_mu():
            return "Şu an çalışıyorum, bitince 'ek bilgi: ...' ile tekrar ekle."
        is_["girdi"]["ek_bilgi"].append(bilgi[:1500])
        for ad in ("sorgular", "kaynaklar", "nedenler", "plan_sorgular", "plan_kaynaklar", "plan", "uygulama"):   # teşhisi yeni bilgiyle baştan düşün (resim okuması kalır)
            is_["adimlar"].pop(ad, None)
        is_["asama"] = self.sira[0]
        is_["durum"] = "calisiyor"
        self.depo.olay(is_, "Ek bilgi eklendi, teşhis yenileniyor")
        self._baslat_is(is_["id"])
        return "Ek bilgiyi ekledim, teşhisi yeniliyorum."

    def _durum_metni(self, is_) -> str:
        if not is_:
            return "Kayıtlı bir sorun işi yok."
        durumlar = {"calisiyor": "çalışıyor", "limit_bekliyor": "API limiti için bekliyor", "ek_bilgi_bekliyor": "senden bilgi bekliyor",
                    "bitti": "bitti", "iptal": "iptal edildi", "hata": "hata ile durdu", "yarim": "yarım kaldı ('sorunu sürdür' de)", "onay_bekliyor": "senden cevap bekliyor"}
        s = f"Aşama: {is_.get('asama')} · Durum: {durumlar.get(is_.get('durum'), is_.get('durum'))}."
        b = is_.get("bekleme")
        if is_.get("durum") == "limit_bekliyor" and b:
            s += f" ~{max(0, int(b['bitis'] - time.time()))} sn sonra tekrar deneyecek."
        if is_.get("bekleyen_onay"):
            s += "\nSORU: " + is_["bekleyen_onay"]["metin"]
        son = is_.get("kayit", [])[-4:]
        if son:
            s += "\nSon adımlar:\n" + "\n".join(f"• {x['zaman']} {x['olay']}" for x in son)
        return s

    # ------------------------------------------------------------------ iş motoru

    def _baslat_is(self, is_id: str) -> None:
        self._iptal.clear()
        self._thread = threading.Thread(target=self._yurut, args=(is_id,), daemon=True)
        self._thread.start()

    def _yurut(self, is_id: str) -> None:
        is_ = self.depo.yukle(is_id)
        if is_ is None:
            return
        try:
            while is_["asama"] in self.asamalar:
                is_["durum"] = "calisiyor"
                is_["bekleme"] = None
                self.depo.olay(is_, f"{is_['asama']} aşaması başladı")
                sonuc = self.asamalar[is_["asama"]](is_)
                if sonuc == "bekle":
                    return
                is_["asama_gecmisi"].append({"asama": is_["asama"], "bitis": time.strftime("%H:%M:%S")})
                i = self.sira.index(is_["asama"])
                if i + 1 >= len(self.sira):
                    break
                is_["asama"] = self.sira[i + 1]
            is_["durum"] = "bitti"
            self.depo.olay(is_, "Aşamalar bitti")
            self._bildir((is_.get("uygulama_ozeti") or is_.get("plan_ozeti") or "Sorun işi bitti.") + " Rapor: 'sorunun sonucu'.")
        except SorunIptal:
            is_["durum"] = "iptal"
            self.depo.olay(is_, "İptal edildi")
            self._bildir("Sorun işi iptal edildi.")
        except SorunLimitHatasi as h:
            is_["durum"] = "limit_bekliyor"
            self.depo.olay(is_, f"Limit geçmedi, durdu: {str(h)[:120]}")
            self._bildir("API limiti uzun sürdü, işi kaydettim. Sonra 'sorunu sürdür' de.")
        except Exception as h:
            logger.exception("sorun işi hatası")
            is_["durum"] = "hata"
            self.depo.olay(is_, f"Hata: {str(h)[:200]}")
            self._bildir(f"Sorun işi hata ile durdu: {str(h)[:120]}. Kayıtlı, 'sorunu sürdür' diyebilirsin.")

    def _uret(self, is_: dict, asama: str, sistem: str, kullanici: str, **kw) -> str:
        def durum_cb(sebep, sn, bitis):
            is_["durum"] = "limit_bekliyor"
            is_["bekleme"] = {"sebep": sebep, "bitis": bitis}
            self.depo.olay(is_, f"API {'limiti' if sebep == 'limit' else 'geçici hata'}: {sn} sn bekleniyor")
            if sn >= 60:
                self._bildir(f"API limiti: ~{sn // 60} dk bekleyip kaldığım yerden devam edeceğim.")
        metin = self.llm.uret(asama, sistem, kullanici, iptal=self._iptal, durum_cb=durum_cb, **kw)
        if is_.get("durum") == "limit_bekliyor":
            is_["durum"] = "calisiyor"
            is_["bekleme"] = None
            self.depo.olay(is_, "Bekleme bitti, devam")
        return metin

    # ------------------------------------------------------------------ AŞAMA 1: TEŞHİS

    def _asama_teshis(self, is_: dict) -> str:
        A, girdi, d = is_["adimlar"], is_["girdi"], self.depo
        ek = "\n".join(girdi["ek_bilgi"])

        # a) hata resmini oku
        if girdi["resimler"] and "gorsel" not in A:
            okunan = []
            for yol in girdi["resimler"][:3]:
                try:
                    ham = self._uret(is_, "gorsel", GORSEL_SISTEM, "Bu ekran görüntüsündeki hatayı oku.",
                                     gorseller=[yol], max_token=1200, sicaklik=0.1)
                    try:
                        okunan.append(_jsonla(ham))
                    except ValueError:
                        okunan.append({"hata_metni": ham[:800]})
                except SorunLLMHatasi as h:
                    okunan.append({"okunamadi": str(h)[:150]})
                    d.olay(is_, f"Resim okunamadı: {str(h)[:100]}")
            A["gorsel"] = okunan
            d.olay(is_, f"{len(okunan)} resim okundu")

        okunanlar = [o for o in A.get("gorsel", []) if not o.get("okunamadi")]
        bilgili_metin = len(re.sub(BASLAT, " ", _kat(girdi["metin"])).split()) >= 4
        if not bilgili_metin and not okunanlar and not ek:
            is_["durum"] = "ek_bilgi_bekliyor"
            d.olay(is_, "Sorun metni/okunan resim yok, kullanıcıdan bilgi bekleniyor")
            self._bildir("Resmi okuyamadım. Hatayı yaz: 'ek bilgi: ...'")
            return "bekle"

        ozet = (f"Kullanıcının sorunu: {girdi['metin'] or '(yazılmadı)'}\n"
                f"Resimden okunan: {json.dumps(okunanlar, ensure_ascii=False)[:1500] if okunanlar else '(yok)'}\n"
                f"Ek bilgi: {ek or '(yok)'}")

        # b) arama sorguları
        if "sorgular" not in A:
            try:
                A["sorgular"] = [str(x)[:100] for x in _jsonla(self._uret(
                    is_, "sorgu", SORGU_SISTEM, ozet, max_token=400, sicaklik=0.2)).get("sorgular", [])][:3]
            except (ValueError, SorunLLMHatasi):
                A["sorgular"] = [(girdi["metin"] or ek)[:80]]
            d.olay(is_, "Arama sorguları: " + " | ".join(A["sorgular"]))

        # c) internetten araştır (LLM yok; sonuçlar kaydedilir, yeniden indirilmez)
        if "kaynaklar" not in A:
            A["kaynaklar"] = self._ara(A["sorgular"])
            d.olay(is_, f"{len(A['kaynaklar'])} kaynak okundu")
        if self._iptal.is_set():
            raise SorunIptal()

        # d) olası nedenler
        if "nedenler" not in A:
            kaynak_metni = "\n\n".join(f"[{k['no']}] {k['baslik']} ({k['url']})\n{k['metin']}" for k in A["kaynaklar"]) \
                or "(internetten kaynak alınamadı; dayanaksız nedenleri 'kaynaklarda doğrulanmadı' diye işaretle)"
            ham = self._uret(is_, "teshis", NEDEN_SISTEM, f"{ozet}\n\nKAYNAKLAR:\n{kaynak_metni}", max_token=3000)
            try:
                A["nedenler"] = _jsonla(ham)
            except ValueError:
                A["nedenler"] = {"nedenler": [], "eksik_bilgi": [], "ham": ham[:1500]}
            d.olay(is_, f"{len(A['nedenler'].get('nedenler', []))} olası neden çıkarıldı ({self.llm.son_model})")

        is_["teshis_metni"] = self._sonuc_yaz(A)
        is_["sonuc_metni"] = is_["teshis_metni"]
        d.kaydet(is_)
        return "devam"

    def _ara(self, sorgular: list, onceki: list = None) -> list:
        """Yeni kaynakları döner; numaralar `onceki` kaynakların devamından başlar, aynı URL tekrar okunmaz."""
        if self.arastirma is None:
            return []
        onceki = onceki or []
        gorulen, kaynaklar = {k['url'] for k in onceki}, []
        for q in sorgular:
            if self._iptal.is_set():
                raise SorunIptal()
            try:
                sonuclar = self.arastirma._web_search_duckduckgo(q, max_results=4)
            except Exception:
                continue
            for baslik, url in sonuclar:
                if url in gorulen or len(kaynaklar) >= 5:
                    continue
                gorulen.add(url)
                try:
                    metin = self.arastirma._fetch_page_text(url)
                except Exception:
                    continue
                if len(metin.strip()) < 80:
                    continue
                kaynaklar.append({"no": len(onceki) + len(kaynaklar) + 1, "baslik": baslik[:100], "url": url, "metin": metin[:2500]})
        return kaynaklar

    @staticmethod
    def _sonuc_yaz(A: dict) -> str:
        n = A.get("nedenler", {})
        satirlar = ["OLASI NEDENLER (teşhis aşaması; sistemde hiçbir şey değiştirilmedi)"]
        if not n.get("nedenler"):
            satirlar.append("Net bir neden çıkaramadım." + (f"\n{n['ham']}" if n.get("ham") else ""))
        for i, x in enumerate(n.get("nedenler", []), 1):
            kay = x.get("kaynak") or []
            satirlar.append(f"{i}) {x.get('ad', '?')} — olasılık: {x.get('olasilik', '?')}\n   {x.get('aciklama', '')}"
                            f"\n   Kaynak: {', '.join(f'[{k}]' for k in kay) if kay else 'kaynaklarda doğrulanmadı'}"
                            + (f"\n   Doğrulama: {x['dogrulama']}" if x.get("dogrulama") else ""))
        if n.get("eksik_bilgi"):
            satirlar.append("Eksik bilgi (verirsen 'ek bilgi: ...' de): " + "; ".join(n["eksik_bilgi"]))
        kay = A.get("kaynaklar", [])
        if kay:
            satirlar.append("Okunan kaynaklar: " + " ".join(f"[{k['no']}] {k['url']}" for k in kay))
        return "\n".join(satirlar)


    # ------------------------------------------------------------------ AŞAMA 2: ÇÖZÜM PLANI

    def _asama_plan(self, is_: dict) -> str:
        A, d = is_["adimlar"], self.depo
        nedenler = (A.get("nedenler") or {}).get("nedenler") or []
        if not nedenler:
            is_["durum"] = "ek_bilgi_bekliyor"
            d.olay(is_, "Teşhisten neden çıkmadı, plan yapılamıyor; kullanıcıdan bilgi bekleniyor")
            self._bildir("Net bir neden çıkmadığı için plan yapamadım. Biraz daha bilgi ver: 'ek bilgi: ...'")
            return "bekle"
        ek = "\n".join(is_["girdi"]["ek_bilgi"])
        okunan = [o for o in A.get("gorsel", []) if not o.get("okunamadi")]
        ozet = (f"Sorun: {is_['girdi']['metin'] or '(yazılmadı)'}\n"
                f"Resimden okunan: {json.dumps(okunan, ensure_ascii=False)[:1200] if okunan else '(yok)'}\n"
                f"Ek bilgi: {ek or '(yok)'}\n"
                "OLASI NEDENLER:\n" + "\n".join(
                    f"{i}) {n.get('ad')} [{n.get('olasilik')}] {n.get('aciklama')} (doğrulama: {n.get('dogrulama', '-')})"
                    for i, n in enumerate(nedenler, 1)))

        # a) çözüm araması (teşhisten gelen kaynaklara eklenir, numaralar devam eder)
        if "plan_sorgular" not in A:
            try:
                A["plan_sorgular"] = [str(x)[:100] for x in _jsonla(self._uret(
                    is_, "plansorgu", PLAN_SQ_SISTEM, ozet, max_token=400, sicaklik=0.2)).get("sorgular", [])][:3]
            except (ValueError, SorunLLMHatasi):
                A["plan_sorgular"] = [f"{nedenler[0].get('ad', '')} fix"[:80]]
            d.olay(is_, "Çözüm sorguları: " + " | ".join(A["plan_sorgular"]))
        if "plan_kaynaklar" not in A:
            A["plan_kaynaklar"] = self._ara(A["plan_sorgular"], A.get("kaynaklar", []))
            d.olay(is_, f"{len(A['plan_kaynaklar'])} yeni kaynak okundu")
        if self._iptal.is_set():
            raise SorunIptal()

        # b) plan
        if "plan" not in A:
            tum = A.get("kaynaklar", []) + A["plan_kaynaklar"]
            kaynak_metni = "\n\n".join(f"[{k['no']}] {k['baslik']} ({k['url']})\n{k['metin'][:2000]}" for k in tum) \
                or "(kaynak yok; komutları 'kaynak: []' ile işaretle ve emin olmadığını belirt)"
            ham = self._uret(is_, "plan", PLAN_SISTEM, f"{ozet}\n\nKAYNAKLAR:\n{kaynak_metni}", max_token=4000)
            try:
                A["plan"] = self._plan_temizle(_jsonla(ham))
            except ValueError:
                A["plan"] = {"cozumler": [], "eksik_bilgi": [], "ham": ham[:1500]}
            d.olay(is_, f"{len(A['plan']['cozumler'])} çözümlü plan çıkarıldı ({self.llm.son_model})")

        is_["plan_metni"] = self._plan_yaz(A, is_["girdi"])
        is_["plan_ozeti"] = f"{len(A['plan']['cozumler'])} çözüm önerisi hazır."
        is_["sonuc_metni"] = is_.get("teshis_metni", "") + "\n\n" + is_["plan_metni"]
        d.kaydet(is_)
        return "devam"

    @staticmethod
    def _plan_temizle(plan: dict) -> dict:
        """Modelin planını koda güven: yasak komutları at, riski kodla belirle, sınırları uygula."""
        temiz = []
        for c in (plan.get("cozumler") or [])[:5]:
            komutlar = []
            for k in (c.get("komutlar") or [])[:4]:
                kom = str(k.get("komut", "")).strip()
                if not kom or "\n" in kom:
                    continue
                if YASAK.search(kom):
                    c["not"] = (c.get("not", "") + f" • Güvensiz/korunan komut plandan çıkarıldı: {kom[:60]}").strip()
                    continue
                komutlar.append({"komut": kom[:300], "aciklama": str(k.get("aciklama", ""))[:150],
                                 "risk": risk_belirle(kom, str(k.get("risk", "oku"))), "sudo": "sudo" in kom})
            dog = c.get("dogrulama") or {}
            dkom = str(dog.get("komut", "")).strip()
            if dkom and (YASAK.search(dkom) or risk_belirle(dkom) != "oku" or "\n" in dkom):
                dog["elle"] = (str(dog.get("elle", "")) + f" (otomatik doğrulama komutu güvenli olmadığı için kaldırıldı: {dkom[:60]})").strip()
                dkom = ""
            dog["komut"] = dkom[:300]
            if not komutlar and not dog.get("elle"):
                continue   # ne komutu ne elle adımı olan çözüm işe yaramaz
            temiz.append({"sira": len(temiz) + 1, "ad": str(c.get("ad", "?"))[:80], "neden_no": c.get("neden_no"),
                          "aciklama": str(c.get("aciklama", ""))[:300], "komutlar": komutlar, "dogrulama": dog,
                          "geri_alma": str(c.get("geri_alma", ""))[:200], "kaynak": c.get("kaynak") or [],
                          "not": c.get("not", ""), "durum": "bekliyor"})
        return {"cozumler": temiz, "eksik_bilgi": [str(x)[:150] for x in (plan.get("eksik_bilgi") or [])][:5]}

    @staticmethod
    def _plan_yaz(A: dict, girdi: dict) -> str:
        p = A.get("plan", {})
        s = ["ÇÖZÜM PLANI (henüz hiçbir şey çalıştırılmadı; sırayla denenecek, biri işe yararsa durulur)"]
        if not p.get("cozumler"):
            s.append("Güvenilir bir plan çıkaramadım." + (f"\n{p['ham']}" if p.get("ham") else ""))
        for c in p.get("cozumler", []):
            kay = c.get("kaynak") or []
            s.append(f"{c['sira']}) {c['ad']}" + (f" [neden {c['neden_no']}]" if c.get("neden_no") else "")
                     + f"\n   {c['aciklama']}")
            for k in c["komutlar"]:
                s.append(f"   • {k['komut']}   ({k['risk']}{', sudo şifre ister' if k['sudo'] else ''})")
            d = c["dogrulama"]
            if d.get("komut"):
                s.append(f"   Doğrulama: {d['komut']} → {d.get('basari', '?')}")
            if d.get("elle"):
                s.append(f"   Elle kontrol: {d['elle']}")
            if c.get("geri_alma"):
                s.append(f"   Geri alma: {c['geri_alma']}")
            s.append("   Kaynak: " + (", ".join(f"[{x}]" for x in kay) if kay else "kaynaksız (model bilgisi, dikkat)"))
            if c.get("not"):
                s.append(f"   Not: {c['not']}")
        if p.get("eksik_bilgi"):
            s.append("Eksik bilgi ('ek bilgi: ...' ile verirsen plan yenilenir): " + "; ".join(p["eksik_bilgi"]))
        s.append("Planı sırayla uygulamaya geçiyorum: değişiklik içeren çözümler için önce senden onay isteyeceğim.")
        return "\n".join(s)


    # ------------------------------------------------------------------ AŞAMA 3: UYGULAMA + DOĞRULAMA + ONAY

    @staticmethod
    def _cevap_coz(k: str, tur: str):
        if len(k.split()) > 8:
            return None
        if tur == "onay":
            return "atla" if CEVAP_ATLA.search(k) else "evet" if CEVAP_EVET.search(k) else None
        if tur == "elle":
            return "atla" if CEVAP_ATLA.search(k) else "yaptim" if CEVAP_YAPTIM.search(k) else None
        if tur == "son":
            return "cozulmedi" if CEVAP_COZULMEDI.search(k) else "cozuldu" if CEVAP_COZULDU.search(k) else None
        return None

    def _sor(self, is_: dict, tur: str, metin: str) -> str:
        """Kullanıcıya soru sorar (tepsi + 'sorunun durumu'), cevabı bekler. Soru kayıtlı kalır."""
        is_["bekleyen_onay"] = {"tur": tur, "metin": metin}
        is_["durum"] = "onay_bekliyor"
        self.depo.olay(is_, f"Soru bekliyor ({tur})")
        self._cevap = None
        self._cevap_olayi.clear()
        self._soru = tur
        self._bildir(metin + " (tam metin: 'sorunun durumu')")
        try:
            while not self._cevap_olayi.wait(1.0):
                if self._iptal.is_set():
                    raise SorunIptal()
        finally:
            self._soru = None
        cevap = self._cevap
        is_["bekleyen_onay"] = None
        is_["durum"] = "calisiyor"
        self.depo.olay(is_, f"Cevap: {cevap}")
        return cevap

    @staticmethod
    def _hazirla(komut: str) -> str:
        """apt install/upgrade soru sormasın diye -y ekler (kullanıcıya gösterilen komut da bu)."""
        return APT_Y.sub(r"\1 \2 -y", komut, count=1)

    def _calistir(self, komut: str, sure: int = None) -> dict:
        k = re.sub(r"\bsudo\b(?!\s+-n)", "sudo -n", komut)   # parola sormasın; gerekirse kullanıcıya elle yaptırılır
        sure = sure or (900 if re.search(r"\b(?:apt|apt-get|pip3?|snap|flatpak|npm|cargo)\b", k) else 180)
        ortam = {**os.environ, "DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C.UTF-8"}
        t0 = time.monotonic()
        p = subprocess.Popen(["bash", "-c", k], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace", cwd=str(Path.home()), env=ortam, start_new_session=True)
        zaman_asimi = False
        while True:
            try:
                cikti, _ = p.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                durdur = self._iptal.is_set()
                if durdur or time.monotonic() - t0 > sure:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except OSError:
                        pass
                    cikti, _ = p.communicate()
                    if durdur:
                        raise SorunIptal()
                    zaman_asimi = True
                    break
        rc = 124 if zaman_asimi else p.returncode
        cikti = (cikti or "").strip()[-1500:]
        return {"rc": rc, "cikti": ("(zaman aşımı) " if zaman_asimi else "") + cikti, "sure": int(time.monotonic() - t0),
                "elle": rc != 0 and "sudo" in komut and bool(SUDO_SIFRE.search(cikti))}

    def _asama_uygula(self, is_: dict) -> str:
        A, d = is_["adimlar"], self.depo
        cozumler = (A.get("plan") or {}).get("cozumler") or []
        if not cozumler:
            is_["durum"] = "ek_bilgi_bekliyor"
            d.olay(is_, "Uygulanacak çözüm yok; kullanıcıdan bilgi bekleniyor")
            self._bildir("Uygulanacak çözüm çıkmadı. Daha fazla bilgi ver: 'ek bilgi: ...'")
            return "bekle"
        for c in cozumler:
            if c.get("durum") not in ("bekliyor", "calisiyor"):
                continue   # daha önce denenmiş/atlanmış (yeniden başlatmada tekrar çalıştırılmaz)
            sonuc = self._cozumu_dene(is_, c, len(cozumler))
            d.olay(is_, f"Çözüm {c['sira']} ({c['ad']}): {c['durum']}")
            if sonuc == "cozuldu":
                A["uygulama"] = {"sonuc": "cozuldu", "cozum_no": c["sira"]}
                is_["uygulama_ozeti"] = f"Sorun çözüldü: {c['ad']}."
                break
        else:
            A["uygulama"] = {"sonuc": "cozulemedi"}
            is_["uygulama_ozeti"] = "Çözüm bulunamadı; denenenler raporda."
        is_["uygulama_metni"] = self._rapor_yaz(A)
        is_["sonuc_metni"] = is_["uygulama_metni"]
        d.kaydet(is_)
        return "devam"

    def _cozumu_dene(self, is_: dict, c: dict, toplam: int) -> str:
        d = self.depo
        komutlar = [self._hazirla(k["komut"]) for k in c["komutlar"]]
        if c["durum"] == "bekliyor":
            if any(k["risk"] != "oku" for k in c["komutlar"]):
                satirlar = "\n".join(f"  • {kom}   ({k['risk']})" for kom, k in zip(komutlar, c["komutlar"]))
                soru = (f"Çözüm {c['sira']}/{toplam}: {c['ad']}\nSistemde değişiklik yapacak komutlar:\n{satirlar}\n"
                        + (f"Geri alma: {c['geri_alma']}\n" if c.get("geri_alma") else "")
                        + "Çalıştırayım mı? 'evet' ya da 'atla' de.")
                if self._sor(is_, "onay", soru) == "atla":
                    c["durum"] = "atlandi"
                    return "basarisiz"
            c["durum"] = "calisiyor"
            c["calistirilan"] = []
            c["tamamlanan_komut"] = 0
            d.kaydet(is_)
        for i in range(c.get("tamamlanan_komut", 0), len(komutlar)):
            kom = komutlar[i]
            if YASAK.search(kom):
                c["durum"] = "komut_hatasi"
                return "basarisiz"
            r = self._calistir(kom)
            if r["elle"]:
                cevap = self._sor(is_, "elle", f"Bu komut yönetici şifresi istiyor, ben giremem. Terminalde kendin çalıştır:\n  {c['komutlar'][i]['komut']}\n"
                                              "Bitince 'yaptım', çalıştıramazsan 'atla' de.")
                if cevap == "atla":
                    c["durum"] = "atlandi"
                    return "basarisiz"
                r = {"rc": 0, "cikti": "(kullanıcı elle çalıştırdı)", "sure": 0, "elle": False}
            c["calistirilan"].append({"komut": kom, "rc": r["rc"], "cikti": r["cikti"][-300:], "sure": r["sure"]})
            c["tamamlanan_komut"] = i + 1
            d.olay(is_, f"Komut: {kom[:80]} → rc {r['rc']}")
            if r["rc"] != 0:
                if c["komutlar"][i]["risk"] == "oku":
                    # Okuyan komut (ön kontrol, "kurulu mu?" gibi) hata verebilir: bu çözümü bozmaz, devam.
                    d.olay(is_, "Okuyan komut hata verdi (ön kontrol sayıldı), devam ediliyor")
                    continue
                c["durum"] = "komut_hatasi"
                return "basarisiz"
        return self._dogrula(is_, c)

    def _dogrula(self, is_: dict, c: dict) -> str:
        """Bitti mi? Önce komutla (varsa) Bubble ölçer, sonra kullanıcı onaylar: ikisi de evet demeden çözüldü sayılmaz."""
        dog = c.get("dogrulama") or {}
        bubble = None
        if dog.get("komut"):
            r = self._calistir(dog["komut"], sure=120)
            c["dogrulama_sonucu"] = {"rc": r["rc"], "cikti": r["cikti"][-300:]}
            self.depo.olay(is_, f"Doğrulama: {dog['komut'][:80]} → rc {r['rc']}")
            try:
                hukum = _jsonla(self._uret(is_, "dogrulama", DOGRULAMA_SISTEM,
                                           f"Sorun: {is_['girdi']['metin'] or '(resimde)'}\nÇözüm: {c['ad']}\nDoğrulama komutu: {dog['komut']}\n"
                                           f"Başarı ölçütü: {dog.get('basari', '?')}\nÇıkış kodu: {r['rc']}\nÇıktı:\n{r['cikti']}",
                                           max_token=300, sicaklik=0.1))
                bubble = hukum.get("cozuldu")
                self.depo.olay(is_, f"Bubble kararı: {bubble} ({str(hukum.get('gerekce', ''))[:100]})")
            except (ValueError, SorunLLMHatasi):
                bubble = (r["rc"] == 0)
            if bubble is False:
                c["durum"] = "dogrulama_basarisiz"
                return "basarisiz"
        durum = "Bubble'a göre çözüldü" if bubble else "Otomatik doğrulayamadım"
        kontrol = f"Şunu kontrol et: {dog['elle']}" if dog.get("elle") else "Sorun sende de düzeldi mi?"
        cevap = self._sor(is_, "son", f"Çözüm {c['sira']} ({c['ad']}) uygulandı. {durum}. {kontrol} 'çözüldü' ya da 'çözülmedi' de.")
        if cevap == "cozuldu":
            c["durum"] = "cozdu"
            return "cozuldu"
        c["durum"] = "kullanici_onaylamadi"
        return "basarisiz"

    @staticmethod
    def _rapor_yaz(A: dict) -> str:
        etiket = {"cozdu": "ÇÖZDÜ", "komut_hatasi": "komut hata verdi", "dogrulama_basarisiz": "Bubble doğrulayamadı (sorun sürüyor)",
                  "kullanici_onaylamadi": "kullanıcı 'çözülmedi' dedi", "atlandi": "atlandı", "bekliyor": "denenmedi", "calisiyor": "yarım kaldı"}
        sonuc = (A.get("uygulama") or {}).get("sonuc")
        s = ["UYGULAMA RAPORU"]
        if sonuc == "cozuldu":
            n = A["uygulama"]["cozum_no"]
            ad = next((c["ad"] for c in A["plan"]["cozumler"] if c["sira"] == n), "?")
            s.append(f"SONUÇ: ÇÖZÜLDÜ — Çözüm {n}: {ad} (Bubble doğruladı/denedi, sen onayladın)")
        else:
            s.append("SONUÇ: Çözümü bulamadım. Yaptıklarım aşağıda; sistemde yapılan değişikliklere ve kayıtlara dokunmadım.")
        s.append("Denenenler:")
        for c in A["plan"]["cozumler"]:
            s.append(f"{c['sira']}) {c['ad']} — {etiket.get(c.get('durum'), c.get('durum'))}")
            for k in c.get("calistirilan", []):
                s.append(f"   • {k['komut']} → rc {k['rc']}" + (f" | {k['cikti'][-120:].replace(chr(10), ' ')}" if k["rc"] != 0 else ""))
            if c.get("calistirilan") and c.get("durum") != "cozdu" and c.get("geri_alma"):
                s.append(f"   Geri alma (yapmadım, istersen sen): {c['geri_alma']}")
        s.append("Kayıtları silmek için 'sorun kayıtlarını sil' de (sistemde yapılan değişiklikleri geri almaz). "
                 "Nedenler: 'sorunun nedenleri', plan: 'sorunun planı'.")
        return "\n".join(s)

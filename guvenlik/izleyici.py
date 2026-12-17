"""
guvenlik/izleyici.py

Periyodik (varsayılan 8.3 dk) kamera kontrolü. Sadece BUBBLE sesle konuşur,
cevaplar hep ekrandan yazıyla / düğmeyle alınır.

  sahip tek başına                  -> hiçbir şey
  kimse yok                         -> sesli uyarı + "KAMERAYA BAK" perdesi, 8 sn
                                       bekler; gelen yoksa KİLİT
  sahip + başka biri                -> sesle sorar, yazıyla cevap. Var derse
                                       sonraki taramada tekrar sormaz. Yok derse KİLİT
  sahip yok + tanımadığı biri       -> "İzniniz var mı?" Hayır -> KİLİT.
                                       Evet -> adını yazdırır, yüzünü gösterttirir;
                                       kayıtlı + izinli misafir değilse yüzünü
                                       ayrı "davetsiz" modele kaydeder -> KİLİT
  izinli misafir                    -> hiçbir şey

KİLİT SIRASI: önce işletim sistemi ekran kilidi (loginctl). O kilit açılınca
(şifreyi biri öğrenmiş olsa bile) üstüne bizim protokol kilidi gelir.
"""

import os
import random
import subprocess
import threading
import time
from collections import Counter

from PyQt6.QtCore import QCoreApplication, QObject, QThread, QTimer, pyqtSignal

from cekirdek import ayarlar
from cekirdek import platform_uyum
from guvenlik.yuz_tanima import YuzTanima
from guvenlik.kamera import kare_yakala, kareler_yakala, KameraOturumu
try:                                   # protokol kilidi sadece sahibin kurulumunda var (GitHub'a gitmez)
    from guvenlik.kilit_ekrani import KilitEkrani
except ImportError:
    KilitEkrani = None
from guvenlik.misafir import Misafirler, anahtar
from guvenlik.izin_diyalogu import Soru, Uyari

try:                                   # yokluk modu (Bubble oyun/çizim/terminal gösterileri) varsa
    from yokluk.ortak import yoklukAktifMi, sonDurum
except Exception:                      # yoksa kilit sistemi eskisi gibi çalışır
    def yoklukAktifMi():
        return False

    def sonDurum():
        return {}

_VARSAYILAN_ARALIK_DK = 8.3
def _ad() -> str:
    """Sahibin adı: ilk açılışta sorulur (cekirdek/ayarlar.py), koda gömülü değil."""
    return ayarlar.sahip_adi() or "Sahibim"


def _buyuk(metin: str) -> str:
    return metin.replace("i", "İ").replace("ı", "I").upper()
YUZ_YOK_BEKLEME_SN = 8
SORU_ZAMAN_ASIMI_SN = 20
YANINDA_BIRI_ATLA = 1          # "var" denince kaç tarama sorulmasın
KILIT_BEKLEME_SN = 12          # OS kilidinin devreye girmesi için azami bekleme

YUZ_YOK_SESLERI = [
    "{ad}, yüzünü göremiyorum.",
    "{ad}, neredesin? Seni göremiyorum.",
    "{ad}, kameraya bak. Yüzünü göremiyorum.",
]
SON_UYARI_SESLERI = ["Son uyarı. Kameraya bak.", "Kilitliyorum. Son şansın."]
YABANCI_SESLERI = [
    "Dur. Seni tanımıyorum. Bu bilgisayarı kullanmaya iznin var mı?",
    "Tanımadığım biri bilgisayarın başında. İzniniz var mı?",
]
YANINDA_SESLERI = [
    "{ad}, yanında biri var ve ekrana bakıyor. Bu kişinin izni var mı?",
    "{ad}, yanındaki kişinin bu bilgisayara bakmaya izni var mı?",
]
IZINSIZ_SESLERI = [
    "İzniniz bulunamadı. Ekran kilitleniyor.",
    "Yetkiniz yok. Bu bilgisayar benim gözetimimde.",
    "İzin yok. Kilitliyorum.",
]
DAVETSIZ_SESLERI = ["Seni tanıyorum. Yetkin yok, kilitliyorum.", "Yine mi? Kilitliyorum."]


def _kilitli_mi():
    """True/False; tespit edilemezse None."""
    if os.name == "nt":
        return platform_uyum.kilitli_mi()
    sid = os.environ.get("XDG_SESSION_ID")
    if sid:
        try:
            r = subprocess.run(["loginctl", "show-session", sid, "-p", "LockedHint", "--value"],
                               capture_output=True, text=True, timeout=3)
            v = r.stdout.strip().lower()
            if v in ("yes", "no"):
                return v == "yes"
        except Exception:
            pass
    for komut in ("qdbus6", "qdbus"):
        try:
            r = subprocess.run([komut, "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                                "GetActive"], capture_output=True, text=True, timeout=3)
            v = r.stdout.strip().lower()
            if v in ("true", "false"):
                return v == "true"
        except Exception:
            continue
    return None


class YuzIzleyici(QObject):
    onayIstegi = pyqtSignal(object)    # başka iş parçacığından gelen onay isteğini ana iş parçacığında açar

    def __init__(self, aralik_dakika: float = None):
        super().__init__()
        self._tanima = YuzTanima()
        self._misafirler = Misafirler()
        self._ses = None
        self._ertelenmis_kadar = 0.0
        self._kilit_ekrani = None
        self._akis = None            # None | "yuzyok" | "yaninda" | "yabanci" | "kilit"
        self._atla = 0
        self._widgetler = []
        self._bekleme = None
        self._bekleme_zamanlayici = None
        self._kontrol_durumu = None
        self._kontrol_zamanlayici = None
        self._kilit_durum = None
        self._kilit_zamanlayici = None

        # Yüz kilidi VARSAYILAN KAPALI (GitHub'dan kuranlarda çıkmasın).
        # Açmak için .env dosyasına YUZ_KILIDI=1 yaz.
        self._etkin = (os.environ.get("YUZ_KILIDI", "0").strip() == "1"
                       and KilitEkrani is not None)

        aralik = aralik_dakika if aralik_dakika is not None else float(
            os.environ.get("YUZ_KILIDI_ARALIK_DK", _VARSAYILAN_ARALIK_DK)
        )
        self._aralik_ms = int(aralik * 60 * 1000)
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._kontrol_et)

        self.onayIstegi.connect(self._onay_ac)
        self._yokluk_islendi = time.time()
        self._yokluk_zamanlayici = QTimer(self)
        self._yokluk_zamanlayici.timeout.connect(self._yokluk_izle)
        if self._etkin:
            self._zamanlayici.start(self._aralik_ms)
            self._yokluk_zamanlayici.start(1500)

    # ------------------------------------------------------------ dış API
    def etkin_mi(self) -> bool:
        """YUZ_KILIDI=1 değilse yüz kilidi hiç çalışmaz."""
        return self._etkin

    def ses_baglan(self, ses) -> None:
        self._ses = ses

    @property
    def misafirler(self) -> Misafirler:
        return self._misafirler

    def ertele(self, dakika: float) -> None:
        self._ertelenmis_kadar = time.time() + dakika * 60

    def yuzumu_kaydet(self, ekle: bool = False) -> dict:
        kareler = kareler_yakala(adet=20)
        if not kareler:
            return {"basarili": False, "hata": "kameraya erişilemedi."}
        return self._tanima.kaydet(kareler, ekle=ekle)

    def kayitli_mi(self) -> bool:
        return self._tanima.kayitli_mi()

    def sahip_dogrula(self) -> bool:
        """Misafir izni gibi komutlar için sahip onayı. Önce sessiz kamera kontrolü; olmazsa
        ekranda onay ekranı açılır (yüz taraması ya da protokol kodu) — bkz. sahip_onayi()."""
        if not self._tanima.kayitli_mi():
            return False
        for _ in range(2):
            kare = kare_yakala()
            if kare is None:
                break
            s = self._tanima.dogrula(kare)
            if s["yuz_bulundu"] and s["eslesme"]:
                return True
        return self.sahip_onayi()

    def sahip_onayi(self, zaman_asimi: float = 120.0) -> bool:
        """Onay ekranını (yüz taraması + protokol kodu) açar ve sonucu bekler. Ana iş parçacığı
        dışından çağrılmalı (yürütücü/worker); ana iş parçacığındaysa bloklayamayız -> False."""
        app = QCoreApplication.instance()
        if app is None or QThread.currentThread() == app.thread():
            return False
        donus = {"ev": threading.Event(), "sonuc": False}
        self.onayIstegi.emit(donus)
        donus["ev"].wait(zaman_asimi)
        return bool(donus["sonuc"])

    def _onay_ac(self, donus) -> None:
        if self._mesgul():
            donus["ev"].set()
            return

        def _sonuc(basarili: bool) -> None:
            self._kilit_ekrani = None
            donus["sonuc"] = bool(basarili)
            donus["ev"].set()

        self._kilit_ekrani = KilitEkrani(self._tanima, on_kapandi=_sonuc,
                                         baslik="Onay gerekiyor", onay_metni="Onaylandı.")
        self._kilit_ekrani.goster()

    def _yokluk_izle(self) -> None:
        """Yokluk modu gerçek girdiyle (sen gelince) bittiyse hemen yüz kontrolü yap:
        oynarken masaüstü açıktı, başkası dokunmuş olabilir."""
        d = sonDurum()
        if (d.get("durum") == "uyanik" and d.get("neden") == "gercek girdi"
                and d.get("zaman", 0) > self._yokluk_islendi):
            self._yokluk_islendi = d["zaman"]
            if time.time() - d["zaman"] < 20 and not self._mesgul() and _kilitli_mi() is not True:
                self._kontrol_et()

    def misafir_ekle(self, isim: str) -> dict:
        """Bloklar (~7 sn): sesle uyarır, 4 sn bekler, yüzü kaydeder."""
        self._konus(f"{isim}, kameraya bak. Yüzünü kaydediyorum.")
        time.sleep(4)
        kareler = kareler_yakala(adet=20)
        if not kareler:
            return {"basarili": False, "hata": "kameraya erişilemedi."}
        return self._misafirler.ekle(isim, kareler)

    # ------------------------------------------------------------ yardımcı
    def _konus(self, metin: str) -> None:
        try:
            if self._ses is not None:
                self._ses.konus(metin)
        except Exception as hata:
            print(f"[izleyici] ses hatası: {hata}")

    def _sec(self, liste: list) -> str:
        return random.choice(liste).format(ad=_ad())

    def _mesgul(self) -> bool:
        return self._akis is not None or self._kilit_ekrani is not None

    def _kapat_widgetler(self) -> None:
        for w in self._widgetler:
            try:
                w.kapat()
            except Exception:
                pass
        self._widgetler = []

    def _yuzleri_al(self, kare) -> list:
        tum = self._tanima.yuzleri_coz(kare)
        if not tum:
            return []
        en_buyuk = max(y["alan"] for y in tum)
        return [y for y in tum if y["alan"] >= 0.35 * en_buyuk]   # arkadaki küçük sahte yüzleri ele

    # ------------------------------------------------------------ ana kontrol
    def _kontrol_et(self) -> None:
        if not self._etkin:
            return
        if time.time() < self._ertelenmis_kadar or self._mesgul() or yoklukAktifMi():
            return
        if not self._tanima.kayitli_mi():
            return
        kare = kare_yakala()
        if kare is None:
            return
        yuzler = self._yuzleri_al(kare)
        if not yuzler:
            self._yuz_yok_akisi()
        else:
            self._yuzleri_degerlendir(yuzler)

    def _yuzleri_degerlendir(self, yuzler: list) -> None:
        sahip_var = any(y["sahip"] for y in yuzler)
        bilinmeyen, davetsiz = [], False
        for y in yuzler:
            if y["sahip"]:
                continue
            isim, _g = self._misafirler.tani(y["kirpik"])
            if isim and self._misafirler.izinli_mi(isim):
                continue
            if self._misafirler.davetsiz_mi(y["kirpik"]):
                davetsiz = True
            bilinmeyen.append(y)
        if not bilinmeyen:
            return                                   # sahip tek ya da hepsi izinli misafir
        if sahip_var:
            if self._atla > 0:
                self._atla -= 1
                return
            self._yaninda_biri_akisi()
        elif davetsiz:
            self._konus(self._sec(DAVETSIZ_SESLERI))
            self._kilitle_sirayla()
        else:
            self._yabanci_akisi()

    # ------------------------------------------------------------ kimse yok
    def _yuz_yok_akisi(self) -> None:
        self._akis = "yuzyok"
        self._konus(self._sec(YUZ_YOK_SESLERI))
        uyari = Uyari(f"{_buyuk(_ad())} KAMERAYA BAK", "YOKSA KİLİTLERİM")
        self._widgetler.append(uyari)
        uyari.goster()
        oturum = KameraOturumu()
        oturum.ac()
        self._bekleme = {"oturum": oturum, "uyari": uyari, "bitis": time.time() + YUZ_YOK_BEKLEME_SN,
                         "son_uyari": False}
        self._bekleme_zamanlayici = QTimer(self)
        self._bekleme_zamanlayici.timeout.connect(self._yuz_yok_tik)
        self._bekleme_zamanlayici.start(1000)

    def _yuz_yok_bitir(self) -> None:
        if self._bekleme_zamanlayici is not None:
            self._bekleme_zamanlayici.stop()
        if self._bekleme is not None:
            self._bekleme["oturum"].kapat()
        self._kapat_widgetler()
        self._bekleme = None
        self._akis = None

    def _yuz_yok_tik(self) -> None:
        b = self._bekleme
        if b is None:
            return
        if not b["oturum"].acik:                      # kamera açılamadı: kilitleme, sessizce çık
            self._yuz_yok_bitir()
            return
        kare = b["oturum"].kare()
        if kare is not None:
            yuzler = self._yuzleri_al(kare)
            if yuzler:
                self._yuz_yok_bitir()
                self._yuzleri_degerlendir(yuzler)     # sahip döndüyse sessiz, biri geldiyse sorar
                return
        kalan = b["bitis"] - time.time()
        if kalan <= 0:
            self._yuz_yok_bitir()
            self._kilitle_sirayla()
        elif kalan <= YUZ_YOK_BEKLEME_SN / 2 and not b["son_uyari"]:
            b["son_uyari"] = True
            self._konus(self._sec(SON_UYARI_SESLERI))

    # ------------------------------------------------------------ sahip + başka biri
    def _yaninda_biri_akisi(self) -> None:
        self._akis = "yaninda"
        self._konus(self._sec(YANINDA_SESLERI))

        def _cevap(deger, _metin):
            self._akis = None
            if deger == "evet":
                self._atla = YANINDA_BIRI_ATLA
            else:                                      # hayır ya da süre doldu
                self._izinsiz_bitir()

        soru = Soru("Yanında biri var", "Bu kişinin bu bilgisayara bakmaya izni var mı?",
                    [("Var", "evet"), ("Yok", "hayir")], SORU_ZAMAN_ASIMI_SN, _cevap,
                    metin_modu="evet_hayir", yer_tutucu="var ya da yok yaz, Enter")
        self._widgetler.append(soru)
        soru.goster()

    # ------------------------------------------------------------ sahip yok, yabancı
    def _yabanci_akisi(self) -> None:
        self._akis = "yabanci"
        self._konus(self._sec(YABANCI_SESLERI))

        def _cevap(deger, _metin):
            if deger == "evet":
                self._isim_sor()
            elif deger == "sahip":
                self._akis = None
                self._kilit_ekranini_ac()
            else:
                self._izinsiz_bitir()

        soru = Soru("Bilgisayarın başında kimsin?", "Bubble seni tanımıyor. İzniniz var mı?",
                    [("Evet, iznim var", "evet"), ("Hayır", "hayir"), (f"Ben {_ad()}", "sahip")],
                    SORU_ZAMAN_ASIMI_SN, _cevap)
        self._widgetler.append(soru)
        soru.goster()

    def _isim_sor(self) -> None:
        self._konus("Adınızı yazın. Doğru yazın.")

        def _cevap(deger, metin):
            isim = (metin or "").strip()
            if deger is None or not isim:
                self._izinsiz_bitir()
            else:
                self._yuz_kontrol_baslat(isim)

        soru = Soru("Adın ne?", "Not defterine adını doğru yaz.", [("Tamam", "tamam")], 40, _cevap,
                    metin_modu="isim", yer_tutucu="Ad Soyad")
        self._widgetler.append(soru)
        soru.goster()

    def _yuz_kontrol_baslat(self, isim: str) -> None:
        self._konus("Lütfen kameraya yüzünüzü gösterin.")
        uyari = Uyari("KAMERAYA BAK", "Lütfen yüzünüzü gösterin")
        self._widgetler.append(uyari)
        uyari.goster()
        oturum = KameraOturumu()
        if not oturum.ac():
            uyari.kapat()
            self._izinsiz_bitir()
            return
        self._kontrol_durumu = {"oturum": oturum, "uyari": uyari, "isim": isim,
                                "bitis": time.time() + 7, "kareler": [], "yuzler": []}
        self._kontrol_zamanlayici = QTimer(self)
        self._kontrol_zamanlayici.timeout.connect(self._yuz_kontrol_tik)
        self._kontrol_zamanlayici.start(350)

    def _yuz_kontrol_tik(self) -> None:
        d = self._kontrol_durumu
        if d is None:
            return
        kare = d["oturum"].kare()
        if kare is not None:
            yuzler = self._yuzleri_al(kare)
            if yuzler:
                d["kareler"].append(kare)
                d["yuzler"].append(max(yuzler, key=lambda y: y["alan"]))
        if len(d["yuzler"]) >= 8 or time.time() >= d["bitis"]:
            self._yuz_kontrol_bitir()

    def _yuz_kontrol_bitir(self) -> None:
        d = self._kontrol_durumu
        self._kontrol_durumu = None
        if self._kontrol_zamanlayici is not None:
            self._kontrol_zamanlayici.stop()
        d["oturum"].kapat()
        d["uyari"].kapat()
        yuzler, isim = d["yuzler"], d["isim"]

        if len(yuzler) < 3:                            # yüz gösterilmedi, kaydedecek bir şey yok
            self._izinsiz_bitir()
            return
        if sum(1 for y in yuzler if y["sahip"]) >= len(yuzler) / 2:   # aslında sahip
            self._akis = None
            self._konus(f"Pardon {_ad()}, seni tanıyamadım. Hoş geldin.")
            return
        adlar = [a for a in (self._misafirler.tani(y["kirpik"])[0] for y in yuzler) if a]
        if adlar:
            ad, sayi = Counter(adlar).most_common(1)[0]
            if (sayi >= len(yuzler) / 2 and anahtar(ad) == anahtar(isim)
                    and self._misafirler.izinli_mi(ad)):
                self._akis = None
                self._konus(f"Hoş geldin {ad}.")
                return
        # İzin yok: yüzü önce kontrol et, daha önce kayıtlı değilse onay sormadan kaydet/eğit.
        if not self._misafirler.davetsiz_mi(yuzler[0]["kirpik"]):
            self._misafirler.davetsiz_kaydet(isim, d["kareler"])
        self._izinsiz_bitir()

    def _izinsiz_bitir(self) -> None:
        self._konus(self._sec(IZINSIZ_SESLERI))
        self._kilitle_sirayla()

    # ------------------------------------------------------------ kilit sırası
    def _os_kilitle(self) -> None:
        platform_uyum.os_kilitle()

    def _kilitle_sirayla(self, komut: bool = True) -> None:
        """1) işletim sistemi kilidi  2) o açılınca protokol kilidi."""
        self._kapat_widgetler()
        self._akis = "kilit"
        if komut:
            self._os_kilitle()
        self._kilit_durum = {"faz": 1, "baslangic": time.time()}
        if self._kilit_zamanlayici is None:
            self._kilit_zamanlayici = QTimer(self)
            self._kilit_zamanlayici.timeout.connect(self._kilit_tik)
        self._kilit_zamanlayici.start(1500)

    def _kilit_tik(self) -> None:
        d = self._kilit_durum
        if d is None:
            self._kilit_zamanlayici.stop()
            return
        kilitli = _kilitli_mi()
        gecen = time.time() - d["baslangic"]
        if d["faz"] == 1:
            if kilitli is True:
                d["faz"] = 2
            elif (kilitli is None and gecen > 3) or gecen > KILIT_BEKLEME_SN:
                self._protokole_gec()                 # kilit tespit edilemedi / kilitlenmedi
        elif kilitli is not True:
            if yoklukAktifMi():                       # kilidi Bubble (yokluk modu) açtı: protokol çıkmasın
                self._kilit_zamanlayici.stop()
                self._kilit_durum = None
                self._akis = None
                return
            self._protokole_gec()                     # OS kilidi açıldı

    def _protokole_gec(self) -> None:
        self._kilit_zamanlayici.stop()
        self._kilit_durum = None
        QTimer.singleShot(700, self._kilit_ekranini_ac)

    def _kilit_ekranini_ac(self) -> None:
        if self._kilit_ekrani is not None:
            return
        self._kilit_ekrani = KilitEkrani(self._tanima, on_kapandi=self._kilit_ekrani_kapandi)
        self._akis = None
        self._kilit_ekrani.goster()

    def _kilit_ekrani_kapandi(self, basarili: bool = False) -> None:
        self._kilit_ekrani = None
        if not basarili:
            # 5 yanlış kod: KilitEkrani OS kilidini zaten gönderdi -> açılınca yine protokol.
            self._kilitle_sirayla(komut=False)

    # ------------------------------------------------------------ tepsi menüsü
    def izleme_aktif_mi(self) -> bool:
        return self._zamanlayici.isActive()

    def izlemeyi_ac(self) -> None:
        if self._etkin and not self._zamanlayici.isActive():
            self._zamanlayici.start()

    def izlemeyi_kapat_onayla(self, basarili_cb=None, basarisiz_cb=None) -> None:
        """Yüz izlemeyi kapatmadan önce protokol/kod ekranından onay ister.
        Doğru kod/yüz -> izleme durur, basarili_cb(). Yanlış kod limiti aşılırsa
        OS kilidine düşülür, izleme KAPANMAZ, basarisiz_cb()."""
        if self._mesgul():
            return

        def _sonuc(basarili: bool) -> None:
            self._kilit_ekrani = None
            if basarili:
                self._zamanlayici.stop()
                if basarili_cb:
                    basarili_cb()
            elif basarisiz_cb:
                basarisiz_cb()

        self._kilit_ekrani = KilitEkrani(self._tanima, on_kapandi=_sonuc)
        self._kilit_ekrani.goster()

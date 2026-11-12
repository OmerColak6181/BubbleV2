"""
arayuz/hologram_sunucu.py

bubble_hologram.py (pygame, tam ekran, ayrı bir process) ile çekirdek
arasındaki köprü. QTcpServer kullanır - Qt event loop'una doğal olarak
entegre olur.

Protokol: satır satır JSON (her paket "\n" ile biter).

hologramdan gelen paketler:
  {"tip": "mesaj", "metin": "..."}       - kullanıcı sohbet mesajı gönderdi
  {"tip": "onay_cevap", "onay": bool}    - riskli adım onay cevabı

çekirdekten hologrma giden paketler:
  {"tip": "yanit", "metin": "..."}       - Bubble'ın cevabı
  {"tip": "hata", "metin": "..."}        - hata mesajı
  {"tip": "onay_sor", "mesaj": "..."}    - riskli adım onayı isteniyor
  {"tip": "mail_listesi", "mailler": [...]}  - tüm önemli mail listesi
                                          (yeni bağlantıda VE her yeni
                                          önemli mail bulunduğunda
                                          tam liste olarak gönderilir)

hologramdan gelen ek paket:
  {"tip": "mail_yildizla", "id": "...", "yildiz": true/false}
  {"tip": "mail_okundu", "id": "...", "okundu": true/false}
  {"tip": "mail_sustur", "id": "..."}    - o mailin göndericisinden bildirimi kapat
  {"tip": "mail_ac", "id": "..."}        - maili aç (okundu olur) -> "mail_icerik" döner
  {"tip": "parcacik_koy", "tur": "mail", "id": "...", "renk": [r, g, b]}
  {"tip": "parcacik_kaldir", "tur": "mail", "id": "..."}
  {"tip": "parcacik_renk", "tur": "mail", "id": "...", "renk": [r, g, b]}

çekirdekten ek paket:
  {"tip": "mail_icerik", "id", "kimden", "konu", "tarih", "ozet", "govde"}  govde None olabilir (eski kayıt)
  {"tip": "mail_icerik", "id", "hata": "..."}
  {"tip": "bilgi", "metin": "..."}        - kısa durum bilgisi (örn. isteğin sıraya alındı)
  {"tip": "parcaciklar", "ogeler": [{"tur", "id", "baslik", "renk": [r, g, b], "okunmamis"}]}
                                          - hologramda küre etrafında dönecek öğeler (kullanıcının seçtikleri)
  {"tip": "mail_bilgi", "metin": "..."}   - mail panelinde gösterilecek kısa bilgi/uyarı

Mail listesi girdileri: id, anahtar, kimden, adres, konu, ozet, tarih, yildiz,
okundu, bildirildi, susturuldu. Hologram eski alanlarla çalışmaya devam eder,
yeni alanları (okundu/susturuldu) görmezden gelebilir.

Mail listesi hologram_sunucu.py'de KALICI olarak tutulur (bkz. altta
_MAIL_DOSYASI) - bubble_hologram.py penceresi kapanıp yeniden açılsa
bile (kendi state'i sıfırlanan ayrı bir process olduğu için) yeni
bağlantı kurulduğunda _yeni_baglanti tam listeyi tekrar gönderir.

Mesaj işleme artık PaylasimliYurutucu üzerinden - hologram ve WhatsApp
köprüsü aynı paylaşılan worker slotunu kullanıyor (bkz.
paylasimli_yurutucu.py), böylece ikisi aynı anda çalışıp paylaşımlı
BaglamYoneticisi'ni bozamaz. Riskli adımlar için onay_sor SADECE
buradan (hologramdan) sorulabiliyor - WhatsApp üzerinden gelen riskli
bir komut olursa onayı hologram penceresinde açılır (bilinen bir
sınırlama, WhatsApp'tan onay isteme henüz eklenmedi).
"""

import json
import sys
import uuid
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtNetwork import QTcpServer, QHostAddress

from yetenekler.gui.yetenek import OnayKoprusuArayuzu
import threading

_MAIL_DOSYASI = Path.home() / ".cache" / "masaustu-pet" / "mail_listesi.json"
_MAIL_LIMIT = 500  # yıldızlı olmayanlar bu sayıyı geçince en eskiden silinir
_SUSTURULAN_DOSYASI = Path.home() / ".cache" / "masaustu-pet" / "mail_susturulan.json"
_GOVDE_KLASORU = Path.home() / ".cache" / "masaustu-pet" / "mail_govde"  # <id>.txt - mailin tam metni
_SABIT_DOSYASI = Path.home() / ".cache" / "masaustu-pet" / "hologram_sabit.json"  # hologramda dönen öğeler
_PARCACIK_LIMIT = 8
_RENKLER = {
    "kırmızı": (255, 60, 60), "kirmizi": (255, 60, 60), "mavi": (70, 140, 255),
    "yeşil": (70, 230, 120), "yesil": (70, 230, 120), "sarı": (255, 214, 92), "sari": (255, 214, 92),
    "turuncu": (255, 150, 50), "mor": (168, 96, 255), "pembe": (255, 96, 226),
    "beyaz": (240, 236, 255), "turkuaz": (60, 230, 230), "altın": (255, 200, 60), "altin": (255, 200, 60),
}


class OnayKoprusu(QObject, OnayKoprusuArayuzu):
    """Worker thread'i threading.Event ile bekletir, cevap ana thread'den
    (burada: soket paketi geldiğinde) gelir."""

    onay_istendi = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._event = threading.Event()
        self._sonuc = False

    ONAY_ZAMAN_ASIMI = 90.0  # sn - kimse cevap vermezse reddedilmiş sayılır

    def sor(self, mesaj: str) -> bool:
        self._event.clear()
        self._sonuc = False
        self.onay_istendi.emit(mesaj)
        # Eskiden zaman aşımsız bekliyordu: hologram kapalıyken (ya da WhatsApp'tan
        # gelen riskli bir adımda) cevap hiç gelmiyor, worker sonsuza dek takılıp
        # PaylasimliYurutucu'nun tek slotu kalıcı "meşgul" kalıyordu.
        if not self._event.wait(timeout=self.ONAY_ZAMAN_ASIMI):
            return False
        return self._sonuc

    def cevapla(self, onay: bool) -> None:
        self._sonuc = onay
        self._event.set()


class HologramSunucu(QObject):
    # worker thread'lerden ana thread'de iş çalıştırmak için (bkz. ana_thread_de)
    _ana_thread_istegi = pyqtSignal(object, object)

    def __init__(self, paylasimli_yurutucu, kucuk_bubble=None,
                 host: str = "127.0.0.1", port: int = 8765):
        super().__init__()
        self.paylasimli = paylasimli_yurutucu
        self._kucuk_bubble = kucuk_bubble
        self._istemci = None
        self._arabellekler = {}

        self.onay_koprusu = OnayKoprusu()
        self.onay_koprusu.onay_istendi.connect(self._onay_sor_gonder)

        self._mail_listesi = self._mail_listesini_yukle()
        self._susturulanlar = self._susturulanlari_yukle()
        self._son_hatirlatilan_adres = ""
        self._son_acilan_mail = ""
        self._sabit = self._sabitleri_yukle()
        self._ana_thread_istegi.connect(self._ana_thread_calistir)

        self._sunucu = QTcpServer(self)
        self._sunucu.newConnection.connect(self._yeni_baglanti)
        if not self._sunucu.listen(QHostAddress(host), port):
            raise RuntimeError(
                f"Hologram soket sunucusu {host}:{port} üzerinde başlatılamadı: "
                f"{self._sunucu.errorString()}"
            )

    # ------------------------------------------------------------------

    def _yeni_baglanti(self):
        soket = self._sunucu.nextPendingConnection()
        if soket is None:
            return
        if self._istemci is not None:
            self._istemci.disconnectFromHost()
        self._istemci = soket
        soket.readyRead.connect(lambda: self._veri_geldi(soket))
        soket.disconnected.connect(lambda: self._baglanti_koptu(soket))
        self._arabellekler[soket] = b""
        # hologram penceresi (bağımsız bir process) yeni açıldı/yeniden
        # bağlandı - kendi mail state'i sıfır olduğu için tam listeyi
        # burada tekrar gönderiyoruz.
        self._mail_listesini_gonder()
        # hologram kapalıyken gelen, henüz hatırlatılmamış mailler için
        QTimer.singleShot(1500, self._bekleyen_hatirlatma)

    def _baglanti_koptu(self, soket):
        if self._istemci is soket:
            self._istemci = None
        self._arabellekler.pop(soket, None)
        soket.deleteLater()

    def _veri_geldi(self, soket):
        self._arabellekler[soket] += bytes(soket.readAll())
        while b"\n" in self._arabellekler[soket]:
            satir, kalan = self._arabellekler[soket].split(b"\n", 1)
            self._arabellekler[soket] = kalan
            if not satir.strip():
                continue
            try:
                paket = json.loads(satir.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            self._paketi_isle(paket)

    def _gonder(self, paket: dict) -> None:
        if self._istemci is None:
            return
        veri = (json.dumps(paket, ensure_ascii=False) + "\n").encode("utf-8")
        self._istemci.write(veri)

    # ------------------------------------------------------------------

    def _paketi_isle(self, paket: dict) -> None:
        tip = paket.get("tip")
        if tip == "mesaj":
            self._mesaj_isle(paket.get("metin", ""))
        elif tip == "onay_cevap":
            self.onay_koprusu.cevapla(bool(paket.get("onay", False)))
        elif tip == "mail_yildizla":
            self._mail_yildizla(paket.get("id"), bool(paket.get("yildiz", False)))
        elif tip == "mail_okundu":
            self._mail_okundu(paket.get("id"), bool(paket.get("okundu", True)))
        elif tip == "parcacik_koy":
            self._parcacik_paketi("koy", paket)
        elif tip == "parcacik_kaldir":
            self._parcacik_paketi("kaldir", paket)
        elif tip == "parcacik_renk":
            self._parcacik_paketi("renk", paket)
        elif tip == "mail_ac":
            self._mail_ac(paket.get("id"))
        elif tip == "mail_sustur":
            self._mail_sustur_paket(paket.get("id"))

    def _mesaj_isle(self, mesaj: str) -> None:
        mesaj = mesaj.strip()
        if not mesaj:
            return

        def yanit_hazir(metin):
            self._gonder({"tip": "yanit", "metin": metin})

        def hata_olustu(hata):
            self._gonder({"tip": "hata", "metin": hata})

        def bitti():
            # sırada başka istek varsa Bubble "konuşuyor" kalsın
            self._konusuyor_ayarla(not self.paylasimli.bos_mu())

        def sirada(n):
            self._gonder({"tip": "bilgi", "metin": f"İsteğin sıraya alındı ({n}. sırada)."})

        self._konusuyor_ayarla(True)
        kabul = self.paylasimli.mesaj_baslat(mesaj, yanit_hazir, hata_olustu, bitti, sirada_cb=sirada)
        if not kabul:
            self._konusuyor_ayarla(not self.paylasimli.bos_mu())
            self._gonder({"tip": "hata", "metin": "Bubble çok yoğun, bekleyen çok istek var. Biraz sonra tekrar dene."})

    def _konusuyor_ayarla(self, deger: bool) -> None:
        if self._kucuk_bubble is not None:
            self._kucuk_bubble.set_konusuyor(deger)

    def _onay_sor_gonder(self, mesaj: str) -> None:
        if self._istemci is None:
            # Hologram kapalı - onayı soracak kimse yok. Worker'ı beklemeye sokma,
            # doğrudan reddet (adım "kullanıcı onaylamadı" olarak atlanır).
            self.onay_koprusu.cevapla(False)
            return
        self._gonder({"tip": "onay_sor", "mesaj": mesaj})

    def bagli_mi(self) -> bool:
        """Hologram penceresi şu an bağlı mı? (hatırlatmaların nereye gideceğine karar vermek için)"""
        return self._istemci is not None

    def proaktif_soyle(self, metin: str) -> None:
        """Kullanıcı hiçbir şey sormadan, kendiliğinden bir şey söylemek
        için (örn. gozlem yeteneği). Normal 'yanit' paketiyle aynı yola
        gider, hologram tarafında ekstra bir işlem gerekmez."""
        self._konusuyor_ayarla(True)
        self._gonder({"tip": "yanit", "metin": metin})
        self._konusuyor_ayarla(False)

    # ------------------------------------------------------------------
    # Ana thread köprüsü: yetenekler (worker thread) soket ve mail listesine
    # doğrudan dokunmasın - her şey ana Qt thread'inde çalışsın.

    def ana_thread_de(self, fn, zaman_asimi: float = 15.0):
        """fn'i ana thread'de çalıştırıp sonucunu döner (zaten ana thread'deysek direkt)."""
        if QThread.currentThread() is self.thread():
            return fn()
        olay = threading.Event()
        kutu = {}
        self._ana_thread_istegi.emit(fn, (olay, kutu))
        if not olay.wait(zaman_asimi):
            raise TimeoutError("ana thread cevap vermedi")
        if "hata" in kutu:
            raise kutu["hata"]
        return kutu.get("sonuc")

    def _ana_thread_calistir(self, fn, olay_kutu) -> None:
        olay, kutu = olay_kutu
        try:
            kutu["sonuc"] = fn()
        except Exception as e:
            kutu["hata"] = e
        finally:
            olay.set()

    # ------------------------------------------------------------------
    # Mail listesi - kalıcı, hologram penceresi kapanıp açılsa bile kalır.
    # Girdi: id, anahtar, kimden, adres, konu, ozet, tarih, yildiz, okundu,
    # bildirildi (hatırlatma gerçekten iletildi mi), susturuldu.

    @staticmethod
    def _json_kaydet(yol: Path, veri) -> None:
        yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_suffix(yol.suffix + ".tmp")
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(veri, f, ensure_ascii=False)
        gecici.replace(yol)

    def _mail_listesini_yukle(self) -> list:
        try:
            with open(_MAIL_DOSYASI, encoding="utf-8") as f:
                liste = json.load(f)
        except Exception:
            return []
        for m in liste:
            # Eski kayıtlarda okundu/bildirim bilgisi yoktu: okunmuş ve bildirilmiş say,
            # yoksa yükseltmede hepsi birden "yeni" gibi hatırlatılırdı.
            m.setdefault("okundu", True)
            m.setdefault("bildirildi", True)
            m.setdefault("susturuldu", False)
            m.setdefault("adres", parseaddr(m.get("kimden", ""))[1].lower())
        return liste

    def _mail_listesini_kaydet(self) -> None:
        try:
            self._json_kaydet(_MAIL_DOSYASI, self._mail_listesi)
        except Exception as e:
            print(f"[mail_sunucu] liste kaydedilemedi: {e}", file=sys.stderr)

    def _mail_listesini_gonder(self) -> None:
        self._gonder({"tip": "mail_listesi", "mailler": self._mail_listesi})
        self._parcaciklari_gonder()  # okundu durumu değişince parçacığın parlaması da güncellensin

    def _mail_degisti(self) -> None:
        self._mail_listesini_kaydet()
        self._mail_listesini_gonder()

    def _susturulanlari_yukle(self) -> set:
        try:
            with open(_SUSTURULAN_DOSYASI, encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()

    def _susturulanlari_kaydet(self) -> None:
        try:
            self._json_kaydet(_SUSTURULAN_DOSYASI, sorted(self._susturulanlar))
        except Exception as e:
            print(f"[mail_sunucu] susturulanlar kaydedilemedi: {e}", file=sys.stderr)

    def _mail_listesini_sinirla(self) -> None:
        if len(self._mail_listesi) <= _MAIL_LIMIT:
            return
        yildizli = sum(1 for m in self._mail_listesi if self._korunur(m))
        izin = max(_MAIL_LIMIT - yildizli, 0)
        sayac, kalan = 0, []
        for m in self._mail_listesi:  # yeni -> eski sıralı
            if self._korunur(m):
                kalan.append(m)
            elif sayac < izin:
                kalan.append(m)
                sayac += 1
        kalan_idler = {m["id"] for m in kalan}
        for m in self._mail_listesi:
            if m["id"] not in kalan_idler:
                self._govdeyi_sil(m["id"])
        self._mail_listesi = kalan

    def _mail_var_mi(self, aday: dict) -> bool:
        for e in self._mail_listesi:
            if e.get("anahtar"):
                if e["anahtar"] == aday["anahtar"]:
                    return True
            elif e.get("kimden") == aday["kimden"] and e.get("konu") == aday["konu"]:
                return True  # anahtarı olmayan eski kayıt
        return False

    @staticmethod
    def _kisa_gonderen(kimden: str) -> str:
        ad, adres = parseaddr(kimden or "")
        return ad or adres or kimden or "?"

    def mailleri_ekle(self, yeniler: list, ilk_aktarim: bool = False, hatirlat: bool = True) -> list:
        """Filtresiz: gelen HER yeni mail listeye girer. Susturulmuş göndericilerin
        mailleri de girer ama okunmuş sayılır ve hatırlatılmaz. İlk içe aktarmada
        (ve posta kutusunda zaten okunmuş olanlarda) hatırlatma yapılmaz."""
        eklenenler = []
        for a in yeniler:
            if self._mail_var_mi(a):
                continue
            susturuldu = a.get("adres", "") in self._susturulanlar
            zaten_okunmus = bool(a.get("okundu_imap"))
            kayit = {
                "id": uuid.uuid4().hex,
                "anahtar": a["anahtar"],
                "kimden": a["kimden"],
                "adres": a.get("adres", ""),
                "konu": a["konu"],
                "ozet": a.get("ozet") or a["konu"],
                "tarih": a.get("tarih") or datetime.now().isoformat(timespec="seconds"),
                "yildiz": False,
                "okundu": zaten_okunmus or susturuldu,
                "bildirildi": bool(ilk_aktarim) or zaten_okunmus or susturuldu,
                "susturuldu": susturuldu,
            }
            self._govdeyi_yaz(kayit["id"], a.get("govde"))
            eklenenler.append(kayit)
        if not eklenenler:
            return []

        self._mail_listesi = eklenenler + self._mail_listesi
        self._mail_listesi.sort(key=lambda m: m.get("tarih", ""), reverse=True)
        self._mail_listesini_sinirla()
        self._mail_degisti()

        if hatirlat and not ilk_aktarim:
            bildirilecek = [m for m in eklenenler if not m["bildirildi"]]
            if bildirilecek:
                self._hatirlat(bildirilecek, f"{len(bildirilecek)} yeni mailin var:")
        return eklenenler

    def mail_bildir(self, kimden: str, konu: str, ozet: str) -> None:
        """Eski arayüz (geriye uyumluluk) - tek mail ekler."""
        self.mailleri_ekle([{
            "anahtar": uuid.uuid4().hex,
            "kimden": kimden,
            "adres": parseaddr(kimden)[1].lower(),
            "konu": konu,
            "ozet": ozet,
            "okundu_imap": False,
        }])

    def _hatirlat(self, mailler: list, bas: str) -> bool:
        """Hologram bağlıysa kısa bir hatırlatma söyler ve bildirildi=True yapar.
        Bağlı değilse hiçbir şey yapmaz (bildirildi=False kalır, hologram açılınca verilir)."""
        if self._istemci is None or not mailler:
            return False
        mailler = sorted(mailler, key=lambda m: m.get("tarih", ""), reverse=True)
        satirlar = [f"- {self._kisa_gonderen(m.get('kimden', ''))}: {m.get('konu') or '(konu yok)'}"
                    for m in mailler[:5]]
        if len(mailler) > 5:
            satirlar.append(f"... ve {len(mailler) - 5} tane daha")
        self.proaktif_soyle(bas + "\n" + "\n".join(satirlar))
        for m in mailler:
            m["bildirildi"] = True
        self._son_hatirlatilan_adres = mailler[0].get("adres", "")
        self._mail_listesini_kaydet()
        return True

    def _bekleyen_hatirlatma(self) -> None:
        bekleyen = [m for m in self._mail_listesi
                    if not m.get("bildirildi") and not m.get("okundu") and not m.get("susturuldu")]
        if bekleyen:
            self._hatirlat(bekleyen, f"Sen yokken {len(bekleyen)} yeni mail geldi:")

    # --- okundu durumu --------------------------------------------------

    def mail_okunmamislar(self) -> list:
        return [m for m in self._mail_listesi if not m.get("okundu")]

    def mail_okundu_isaretle(self, eslesme: str) -> list:
        """Gönderen adı/adresi ya da konudan bir parça. Eşleşen OKUNMAMIŞ mailleri okundu yapar."""
        e = (eslesme or "").strip().lower()
        if not e:
            return []
        hedef = [m for m in self._mail_listesi if not m.get("okundu") and (
            e in m.get("kimden", "").lower() or e in m.get("adres", "") or e in m.get("konu", "").lower())]
        for m in hedef:
            m["okundu"] = True
        if hedef:
            self._mail_degisti()
        return hedef

    def mail_hepsini_okundu(self) -> int:
        sayac = 0
        for m in self._mail_listesi:
            if not m.get("okundu"):
                m["okundu"] = True
                sayac += 1
        if sayac:
            self._mail_degisti()
        return sayac

    def _mail_okundu(self, mail_id, okundu: bool) -> None:
        for m in self._mail_listesi:
            if m.get("id") == mail_id:
                m["okundu"] = okundu
                self._mail_listesini_kaydet()
                return

    # --- susturma -------------------------------------------------------

    def mail_gondericiyi_sustur(self, gonderen: str = "") -> dict:
        """gonderen: ad/adres parçası. Boş ya da 'bu/son/bundan' ise en son hatırlatılan
        mailin göndericisi. Sadece GELECEKTEKİ mailleri etkiler."""
        g = (gonderen or "").strip().lower()
        if g in ("", "son", "bu", "bunu", "bundan", "bu gönderici", "bu kişi", "bu kisi"):
            adres = self._son_hatirlatilan_adres or (
                self._mail_listesi[0].get("adres", "") if self._mail_listesi else "")
            if not adres:
                return {"ok": False, "hata": "Hangi göndericiyi susturacağımı bilemedim, adını ya da adresini söyle."}
        elif "@" in g:
            adres = parseaddr(g)[1] or g
        else:
            adaylar = {}
            for m in self._mail_listesi:
                if m.get("adres") and (g in m.get("kimden", "").lower() or g in m["adres"]):
                    adaylar.setdefault(m["adres"], self._kisa_gonderen(m.get("kimden", "")))
            if not adaylar:
                return {"ok": False, "hata": f'"{gonderen}" ile eşleşen bir gönderici bulamadım.'}
            if len(adaylar) > 1:
                return {"ok": False, "hata": "Birden fazla gönderici eşleşti.",
                        "adaylar": [f"{ad} <{a}>" for a, ad in list(adaylar.items())[:5]]}
            adres = next(iter(adaylar))
        self._susturulanlar.add(adres)
        self._susturulanlari_kaydet()
        return {"ok": True, "adres": adres}

    def mail_susturmayi_kaldir(self, gonderen: str = "") -> dict:
        g = (gonderen or "").strip().lower()
        if g in ("hepsi", "hepsini", "tümü", "tümünü", "tumu", "tumunu"):
            eslesen = sorted(self._susturulanlar)
        else:
            eslesen = sorted(a for a in self._susturulanlar if g and g in a)
        if not eslesen:
            return {"ok": False, "hata": "Eşleşen susturulmuş gönderici bulamadım."}
        for a in eslesen:
            self._susturulanlar.discard(a)
        self._susturulanlari_kaydet()
        return {"ok": True, "adresler": eslesen}

    def mail_susturulanlar(self) -> list:
        return sorted(self._susturulanlar)

    def _mail_sustur_paket(self, mail_id) -> None:
        for m in self._mail_listesi:
            if m.get("id") == mail_id and m.get("adres"):
                self.mail_gondericiyi_sustur(m["adres"])
                return

    # --- mail içeriği (tam metin diskte, listede değil) -------------------

    def _govdeyi_yaz(self, mail_id: str, govde) -> None:
        if not govde:
            return
        try:
            _GOVDE_KLASORU.mkdir(parents=True, exist_ok=True)
            (_GOVDE_KLASORU / f"{mail_id}.txt").write_text(govde, encoding="utf-8")
        except Exception as e:
            print(f"[mail_sunucu] gövde yazılamadı: {e}", file=sys.stderr)

    def _govdeyi_oku(self, mail_id: str):
        try:
            return (_GOVDE_KLASORU / f"{mail_id}.txt").read_text(encoding="utf-8")
        except Exception:
            return None

    def _govdeyi_sil(self, mail_id: str) -> None:
        try:
            (_GOVDE_KLASORU / f"{mail_id}.txt").unlink(missing_ok=True)
        except Exception:
            pass

    def _mail_ac(self, mail_id) -> None:
        """Hologram bir maile tıkladı: içeriği gönder, okundu yap."""
        for m in self._mail_listesi:
            if m.get("id") == mail_id:
                self._son_acilan_mail = mail_id
                self._gonder({"tip": "mail_icerik", "id": mail_id, "kimden": m.get("kimden", ""),
                              "konu": m.get("konu", ""), "tarih": m.get("tarih", ""),
                              "ozet": m.get("ozet", ""), "govde": self._govdeyi_oku(mail_id)})
                if not m.get("okundu"):
                    m["okundu"] = True
                    self._mail_degisti()
                return
        self._gonder({"tip": "mail_icerik", "id": mail_id, "hata": "Mail bulunamadı."})

    # --- hologramda dönen parçacıklar (kullanıcının SEÇTİĞİ öğeler) -------
    # Girdi: {"tur": "mail" (ileride "not"), "id": ..., "renk": [r, g, b]}

    @staticmethod
    def renk_coz(metin):
        """'kırmızı', '#ff8800', '255,136,0' ya da [r, g, b] -> [r, g, b]; anlaşılmazsa None."""
        if isinstance(metin, (list, tuple)):
            try:
                return [max(0, min(255, int(c))) for c in metin][:3] if len(metin) == 3 else None
            except (TypeError, ValueError):
                return None
        t = str(metin or "").strip().lower()
        if not t:
            return None
        if t in _RENKLER:
            return list(_RENKLER[t])
        try:
            if t.startswith("#") and len(t) in (4, 7):
                h = t[1:] if len(t) == 7 else "".join(c * 2 for c in t[1:])
                return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
            if "," in t:
                parca = [int(x) for x in t.split(",")]
                return [max(0, min(255, c)) for c in parca] if len(parca) == 3 else None
        except ValueError:
            return None
        return None

    def _sabit_idler(self) -> set:
        return {o["id"] for o in self._sabit if o.get("tur") == "mail"}

    def _korunur(self, m: dict) -> bool:
        """Yıldızlı ya da hologramda duran mailler sınır aşılınca da silinmez."""
        return bool(m.get("yildiz")) or m.get("id") in self._sabit_idler()

    def _sabitleri_yukle(self) -> list:
        try:
            with open(_SABIT_DOSYASI, encoding="utf-8") as f:
                return [o for o in json.load(f) if o.get("id") and o.get("tur")]
        except Exception:
            return []

    def _sabitleri_kaydet(self) -> None:
        try:
            self._json_kaydet(_SABIT_DOSYASI, self._sabit)
        except Exception as e:
            print(f"[mail_sunucu] hologram öğeleri kaydedilemedi: {e}", file=sys.stderr)

    def _parcaciklari_gonder(self) -> None:
        ogeler = []
        for o in list(self._sabit):
            if o.get("tur") != "mail":
                continue
            m = next((x for x in self._mail_listesi if x.get("id") == o["id"]), None)
            if m is None:
                continue
            ogeler.append({
                "tur": "mail", "id": o["id"], "renk": o.get("renk") or list(_RENKLER["kırmızı"]),
                "baslik": f"{self._kisa_gonderen(m.get('kimden', ''))}: {m.get('konu') or '(konu yok)'}",
                "okunmamis": not m.get("okundu"),
            })
        self._gonder({"tip": "parcaciklar", "ogeler": ogeler})

    def _mail_coz(self, eslesme: str, havuz: list = None) -> dict:
        """Mail seç: id, 'bu/şu/son' (en son açılan -> en yeni okunmamış -> en yeni) ya da
        gönderen/konu parçası. Döner: {"mail": m} ya da {"hata": ..., "adaylar": [...]}."""
        havuz = self._mail_listesi if havuz is None else havuz
        if not havuz:
            return {"hata": "Eşleşecek mail yok."}
        g = (eslesme or "").strip().lower()
        for m in havuz:
            if m.get("id") == eslesme:
                return {"mail": m}
        if g in ("", "son", "bu", "şu", "bunu", "şunu", "bu mail", "şu mail", "bu maili", "şu maili", "son mail"):
            m = (next((x for x in havuz if x.get("id") == self._son_acilan_mail), None)
                 or next((x for x in havuz if not x.get("okundu")), None) or havuz[0])
            return {"mail": m}
        adaylar = [m for m in havuz if g in m.get("kimden", "").lower()
                   or g in m.get("adres", "") or g in m.get("konu", "").lower()]
        if not adaylar:
            return {"hata": f'"{eslesme}" ile eşleşen bir mail bulamadım.'}
        if len(adaylar) > 1:
            return {"hata": "Birden fazla mail eşleşti, göndericiyi ya da konuyu biraz daha net söyle.",
                    "adaylar": [f"{self._kisa_gonderen(m.get('kimden', ''))}: {m.get('konu', '')}" for m in adaylar[:5]]}
        return {"mail": adaylar[0]}

    def _mail_bilgi(self, metin: str) -> None:
        self._gonder({"tip": "mail_bilgi", "metin": metin})

    def mail_parcacik_koy(self, eslesme: str = "", renk=None) -> dict:
        rgb = list(_RENKLER["kırmızı"]) if renk in (None, "") else self.renk_coz(renk)
        if rgb is None:
            return {"ok": False, "hata": "renk"}
        s = self._mail_coz(eslesme)
        if "mail" not in s:
            return {"ok": False, **s}
        m = s["mail"]
        mevcut = next((o for o in self._sabit if o["tur"] == "mail" and o["id"] == m["id"]), None)
        if mevcut is None:
            if len(self._sabit) >= _PARCACIK_LIMIT:
                return {"ok": False, "hata": f"Hologramda en fazla {_PARCACIK_LIMIT} parçacık olabilir, önce birini kaldır."}
            self._sabit.append({"tur": "mail", "id": m["id"], "renk": rgb})
        elif renk not in (None, ""):
            mevcut["renk"] = rgb
        self._sabitleri_kaydet()
        self._parcaciklari_gonder()
        return {"ok": True, "mail": m, "renk": rgb, "zaten": mevcut is not None}

    def mail_parcacik_kaldir(self, eslesme: str = "") -> dict:
        if (eslesme or "").strip().lower() in ("hepsi", "hepsini", "tümü", "tümünü", "tumu", "tumunu"):
            sayi = len(self._sabit)
            self._sabit = []
            self._sabitleri_kaydet()
            self._parcaciklari_gonder()
            return {"ok": True, "sayi": sayi}
        havuz = [m for m in self._mail_listesi if m.get("id") in self._sabit_idler()]
        s = self._mail_coz(eslesme, havuz)
        if "mail" not in s:
            return {"ok": False, **s}
        self._sabit = [o for o in self._sabit if not (o["tur"] == "mail" and o["id"] == s["mail"]["id"])]
        self._sabitleri_kaydet()
        self._parcaciklari_gonder()
        return {"ok": True, "mail": s["mail"], "sayi": 1}

    def mail_parcacik_renk(self, eslesme: str, renk) -> dict:
        rgb = self.renk_coz(renk)
        if rgb is None:
            return {"ok": False, "hata": "renk"}
        havuz = [m for m in self._mail_listesi if m.get("id") in self._sabit_idler()]
        s = self._mail_coz(eslesme, havuz)
        if "mail" not in s:
            return {"ok": False, **s}
        for o in self._sabit:
            if o["tur"] == "mail" and o["id"] == s["mail"]["id"]:
                o["renk"] = rgb
        self._sabitleri_kaydet()
        self._parcaciklari_gonder()
        return {"ok": True, "mail": s["mail"], "renk": rgb}

    def mail_parcaciklari_listele(self) -> list:
        sonuc = []
        for o in self._sabit:
            m = next((x for x in self._mail_listesi if x.get("id") == o["id"]), None)
            if m is not None:
                sonuc.append(f"{self._kisa_gonderen(m.get('kimden', ''))}: {m.get('konu') or '(konu yok)'}")
        return sonuc

    def _parcacik_paketi(self, islem: str, paket: dict) -> None:
        """Hologramdaki düğme/renk seçiminden gelen istek."""
        if paket.get("tur", "mail") != "mail":
            return
        mid = paket.get("id") or ""
        if islem == "koy":
            s = self.mail_parcacik_koy(mid, paket.get("renk"))
            self._mail_bilgi("Hologramda parçacık olarak eklendi, panel kapanınca küre etrafında dönecek."
                             if s.get("ok") else s.get("hata", "Eklenemedi."))
        elif islem == "kaldir":
            s = self.mail_parcacik_kaldir(mid)
            self._mail_bilgi("Hologramdan kaldırıldı." if s.get("ok") else s.get("hata", "Kaldırılamadı."))
        elif islem == "renk":
            self.mail_parcacik_renk(mid, paket.get("renk"))

    def _mail_yildizla(self, mail_id, yildiz: bool) -> None:
        for mail in self._mail_listesi:
            if mail.get("id") == mail_id:
                mail["yildiz"] = yildiz
                self._mail_listesini_kaydet()
                return

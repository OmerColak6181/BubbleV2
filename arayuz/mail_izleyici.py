"""
arayuz/mail_izleyici.py

Periyodik olarak (varsayılan 10 dakikada bir) IMAP üzerinden son N günün
(varsayılan 10) TÜM maillerine bakar ve daha önce görmediklerini FİLTRELEMEDEN
hologram_sunucu.py'deki kalıcı mail listesine ekler.

ESKİSİNDEN FARKLARI
- LLM'le "önemli mi?" eleme KALKTI. (Eskiden önemsiz bulunanlar hiç gösterilmiyordu;
  üstelik LLM isteği başarısız olunca o turdaki bütün mailler "görüldü" sayılıp sessizce
  kayboluyordu.) Özet artık mailin ilk satırlarından çıkarılır, ağ isteği yok.
- Tarama ARKA PLAN thread'inde yapılır (eskiden ana Qt thread'ini donduruyordu);
  sonuç sinyalle ana thread'e döner.
- Mailler sunucudan önce sadece BAŞLIK olarak çekilir, gövde yalnızca YENİ mailler
  için ve en fazla ilk 60 KB (ek dosyalar tekrar tekrar indirilmiyor).
- Görülen mail önbelleği sıralı tutuluyor (eskiden set'ti, 500 sınırı rastgele siliyordu).

HATIRLATMA / OKUNDU / SUSTURMA
- Yeni gelen mailler (susturulmuş göndericiler ve posta kutusunda zaten okunmuş
  olanlar hariç) hologram açıksa hemen, kapalıysa hologram açılınca hatırlatılır.
- Okundu/okunmadı bilgisi ve susturulan göndericiler hologram_sunucu.py'de kalıcı
  tutulur. Bubble'daki "okundu" SADECE Bubble'ın kendi kaydıdır: posta kutusu salt-okunur
  açılır (readonly + BODY.PEEK), hiçbir bayrak değişmez. Bir mailin BAŞLANGIÇ durumu
  posta kutusundaki "okunmuş" bayrağından alınır.

Ortam değişkenleri (.env):
  MAIL_ADRES               zorunlu - imap hesabı
  MAIL_UYGULAMA_SIFRESI    zorunlu - Gmail ise "Uygulama Şifresi"
  MAIL_IMAP_SUNUCU         varsayılan: imap.gmail.com
  MAIL_IMAP_PORT           varsayılan: 993
  MAIL_KONTROL_ARALIK_DK   varsayılan: 10
  MAIL_GECMIS_GUN          varsayılan: 10  (kaç günlük mail taransın)
  MAIL_KLASOR              varsayılan: INBOX
"""

import email
import imaplib
import json
import os
import re
import sys
import threading
from datetime import datetime, timedelta
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from cekirdek import ayarlar_deposu as _ayar

_VARSAYILAN_ARALIK_DK = 10.0
_VARSAYILAN_KLASOR = "INBOX"
# v2: yeni önbellek dosyası - ilk çalışmada son N günün TÜM mailleri içeri alınır
# (eski sürümde "önemsiz" bulunup atlanmış mailler de dahil).
_ONBELLEK_YOLU = Path.home() / ".cache" / "masaustu-pet" / "mail_gorulen_v2.json"
_ONBELLEK_LIMIT = 3000
_OZET_UZUNLUK = 160
_GOVDE_KARAKTER_SINIRI = 20000
_GOVDE_BAYT_SINIRI = 60000
_BASLIK_PARCA = 100


def _html_den_metin(govde: str) -> str:
    govde = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", govde)
    metin = re.sub(r"<[^>]+>", " ", govde)
    metin = re.sub(r"\s+", " ", metin)
    return metin.strip()


def _kisa_gonderen(kimden: str) -> str:
    ad, adres = parseaddr(kimden or "")
    return ad or adres or kimden or "?"


class MailIzleyici(QObject):
    tarama_bitti = pyqtSignal(object)  # {"adaylar": [...], "hata": str | None}

    def __init__(self, hologram_sunucu, aralik_dakika: float = None):
        super().__init__()
        self._hologram = hologram_sunucu
        self._aktif = _ayar.arka_plan_acik_mi("mail_izleme", True)
        self._not_kancasi = None
        self._ilk_aktarim = not _ONBELLEK_YOLU.exists()
        self._gorulenler = self._onbellegi_yukle()
        self._tarama_kilidi = threading.Lock()
        self.tarama_bitti.connect(self._tarama_sonucunu_isle)

        aralik = aralik_dakika if aralik_dakika is not None else float(
            os.environ.get("MAIL_KONTROL_ARALIK_DK", _VARSAYILAN_ARALIK_DK)
        )
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._zamanlayici_kontrolu)
        if self._aktif:
            self._zamanlayici.start(int(aralik * 60 * 1000))
        else:  # kapalıyken hiç başlamaz (RAM/CPU yemez); sonradan açılınca bu aralık kullanılır
            self._zamanlayici.setInterval(int(aralik * 60 * 1000))
        # ilk tarama 10 dk beklemesin
        QTimer.singleShot(15000, self._zamanlayici_kontrolu)

    # ------------------------------------------------------------------
    # Sohbet yeteneğinin çağırdığı arayüz (worker thread'den çağrılırlar)

    def not_kancasi_baglan(self, kanca) -> None:
        """Yeni mailler için MailNotCikarici.isle(yeniler, ilk_aktarim) çağrılır."""
        self._not_kancasi = kanca

    def ana_ac(self) -> None:
        """Ana thread'de çağrılır (tepsi menüsü)."""
        self._aktif = True
        _ayar.arka_plan_ayarla("mail_izleme", True)
        if not self._zamanlayici.isActive():
            self._zamanlayici.start()
        QTimer.singleShot(2000, self._zamanlayici_kontrolu)

    def ana_kapat(self) -> None:
        self._zamanlayici.stop()
        self._aktif = False
        _ayar.arka_plan_ayarla("mail_izleme", False)

    def izlemeyi_ac(self) -> None:
        self._hologram.ana_thread_de(self.ana_ac)

    def izlemeyi_kapat(self) -> None:
        self._hologram.ana_thread_de(self.ana_kapat)

    def simdi_kontrol_et(self) -> str:
        """Sohbetten elle tetiklenince: senkron tarar (birkaç saniye sürebilir),
        yeni mailleri listeler. Hologramdan ayrıca sesli hatırlatma YAPILMAZ
        (zaten sohbette cevap veriyoruz)."""
        if not self._tarama_kilidi.acquire(timeout=60):
            return "Mail taraması zaten sürüyor, birazdan tekrar dene."
        try:
            try:
                adaylar, hata = self._yeni_mailleri_getir()
            except Exception as e:
                adaylar, hata = [], f"beklenmeyen hata: {e}"
            sonuc = self._hologram.ana_thread_de(
                lambda: self._sonucu_isle(adaylar, hata, hatirlat=False))
        except Exception as e:
            return f"Mail kontrolü sırasında beklenmeyen bir hata oldu: {e}"
        finally:
            self._tarama_kilidi.release()

        if sonuc["hata"]:
            return f"Maillere bakamadım: {sonuc['hata']}"
        yeni = sonuc["yeni"]
        if not yeni:
            return "Yeni mail yok."
        satirlar = [f"- {_kisa_gonderen(m['kimden'])}: {m['konu']}" for m in yeni[:8]]
        if len(yeni) > 8:
            satirlar.append(f"... ve {len(yeni) - 8} tane daha")
        return f"{len(yeni)} yeni mail var:\n" + "\n".join(satirlar)

    def okunmamislari_listele(self) -> str:
        mailler = self._hologram.ana_thread_de(self._hologram.mail_okunmamislar)
        if not mailler:
            return "Okunmamış mailin yok."
        satirlar = [f"- {_kisa_gonderen(m.get('kimden', ''))}: {m.get('konu') or '(konu yok)'}"
                    for m in mailler[:15]]
        if len(mailler) > 15:
            satirlar.append(f"... ve {len(mailler) - 15} tane daha")
        return f"{len(mailler)} okunmamış mail:\n" + "\n".join(satirlar)

    def okundu_isaretle(self, eslesme: str) -> str:
        eslesme = (eslesme or "").strip()
        if not eslesme:
            return "Hangi mailleri okundu yapayım? Göndericinin adını ya da konudan bir parça söyle."
        hedef = self._hologram.ana_thread_de(lambda: self._hologram.mail_okundu_isaretle(eslesme))
        if not hedef:
            return f"'{eslesme}' ile eşleşen okunmamış mail bulamadım."
        return f"{len(hedef)} mail okundu olarak işaretlendi."

    def hepsini_okundu_isaretle(self) -> str:
        sayi = self._hologram.ana_thread_de(self._hologram.mail_hepsini_okundu)
        return f"{sayi} mail okundu olarak işaretlendi." if sayi else "Zaten okunmamış mailin yok."

    def gondericiyi_sustur(self, gonderen: str = "") -> str:
        s = self._hologram.ana_thread_de(lambda: self._hologram.mail_gondericiyi_sustur(gonderen))
        if s.get("ok"):
            return (f"Tamam, {s['adres']} adresinden gelen mailler için artık bildirim koymayacağım "
                    f"(listede yine görünürler, okunmamış sayılmazlar).")
        if s.get("adaylar"):
            return s["hata"] + " Hangisi? " + ", ".join(s["adaylar"])
        return s.get("hata", "Gönderici susturulamadı.")

    def susturmayi_kaldir(self, gonderen: str = "") -> str:
        s = self._hologram.ana_thread_de(lambda: self._hologram.mail_susturmayi_kaldir(gonderen))
        if s.get("ok"):
            return "Tamam, şu göndericilerden gelen mailler için bildirim tekrar açıldı: " + ", ".join(s["adresler"])
        return s.get("hata", "Susturma kaldırılamadı.")

    _RENK_ORNEKLERI = "kırmızı, turuncu, sarı, yeşil, turkuaz, mavi, mor, pembe, beyaz ya da #ff8800 gibi bir kod"

    def _mail_ozeti(self, mail: dict) -> str:
        return f"{_kisa_gonderen(mail.get('kimden', ''))}: {mail.get('konu') or '(konu yok)'}"

    def _secim_hatasi(self, s: dict) -> str:
        if s.get("hata") == "renk":
            return f"Rengi anlayamadım. Şunlardan birini söyle: {self._RENK_ORNEKLERI}."
        if s.get("adaylar"):
            return s["hata"] + " Eşleşenler:\n" + "\n".join(f"- {a}" for a in s["adaylar"])
        return s.get("hata", "İşlem yapılamadı.")

    def holograma_koy(self, eslesme: str = "", renk: str = "") -> str:
        s = self._hologram.ana_thread_de(lambda: self._hologram.mail_parcacik_koy(eslesme, renk))
        if not s.get("ok"):
            return self._secim_hatasi(s)
        ozet = self._mail_ozeti(s["mail"])
        if s["zaten"] and not renk:
            return f'"{ozet}" zaten hologramda duruyor.'
        return (f'Tamam, "{ozet}" hologramda küre etrafında dönen bir parçacık oldu '
                f'(okunmamışsa parlar, tıklayınca açılır).')

    def hologramdan_kaldir(self, eslesme: str = "") -> str:
        s = self._hologram.ana_thread_de(lambda: self._hologram.mail_parcacik_kaldir(eslesme))
        if not s.get("ok"):
            return self._secim_hatasi(s)
        if "mail" not in s:
            return f"Hologramdaki {s['sayi']} parçacığın hepsi kaldırıldı." if s["sayi"] else "Hologramda zaten parçacık yok."
        return f'"{self._mail_ozeti(s["mail"])}" hologramdan kaldırıldı.'

    def parcacik_rengi(self, eslesme: str = "", renk: str = "") -> str:
        s = self._hologram.ana_thread_de(lambda: self._hologram.mail_parcacik_renk(eslesme, renk))
        if not s.get("ok"):
            return self._secim_hatasi(s)
        return f'"{self._mail_ozeti(s["mail"])}" parçacığının rengi değişti.'

    def hologramdakileri_listele(self) -> str:
        liste = self._hologram.ana_thread_de(self._hologram.mail_parcaciklari_listele)
        if not liste:
            return "Hologramda seçtiğin bir parçacık yok."
        return f"Hologramda {len(liste)} parçacık dönüyor:\n" + "\n".join(f"- {x}" for x in liste)

    def susturulanlari_listele(self) -> str:
        liste = self._hologram.ana_thread_de(self._hologram.mail_susturulanlar)
        if not liste:
            return "Susturduğun gönderici yok."
        return "Bildirimini kapattığın göndericiler:\n" + "\n".join(f"- {a}" for a in liste)

    # ------------------------------------------------------------------
    # Önbellek (daha önce işlenen Message-ID'ler - sıralı)

    def _onbellegi_yukle(self) -> dict:
        try:
            with open(_ONBELLEK_YOLU, encoding="utf-8") as f:
                return dict.fromkeys(json.load(f))
        except Exception:
            return {}

    def _onbellegi_kaydet(self) -> None:
        try:
            liste = list(self._gorulenler)[-_ONBELLEK_LIMIT:]
            self._gorulenler = dict.fromkeys(liste)
            _ONBELLEK_YOLU.parent.mkdir(parents=True, exist_ok=True)
            gecici = _ONBELLEK_YOLU.with_suffix(".json.tmp")
            with open(gecici, "w", encoding="utf-8") as f:
                json.dump(liste, f, ensure_ascii=False)
            gecici.replace(_ONBELLEK_YOLU)
        except Exception as e:
            print(f"[mail] önbellek kaydedilemedi: {e}", file=sys.stderr)

    # ------------------------------------------------------------------
    # Tarama akışı

    def _zamanlayici_kontrolu(self) -> None:
        """Ana thread'de çağrılır; IMAP işi arka plan thread'ine gider."""
        if not self._aktif:
            return
        if not self._tarama_kilidi.acquire(blocking=False):
            return  # önceki tarama sürüyor
        threading.Thread(target=self._arka_planda_tara, daemon=True).start()

    def _arka_planda_tara(self) -> None:
        try:
            adaylar, hata = self._yeni_mailleri_getir()
        except Exception as e:
            adaylar, hata = [], f"beklenmeyen hata: {e}"
        self.tarama_bitti.emit({"adaylar": adaylar, "hata": hata})

    def _tarama_sonucunu_isle(self, sonuc: dict) -> None:
        """Ana thread'de çalışır (sinyal)."""
        try:
            self._sonucu_isle(sonuc["adaylar"], sonuc["hata"], hatirlat=True)
        except Exception as e:
            print(f"[mail] sonuç işlenemedi: {e}", file=sys.stderr)
        finally:
            self._tarama_kilidi.release()

    def _sonucu_isle(self, adaylar: list, hata, hatirlat: bool) -> dict:
        """MUTLAKA ana thread'de çağrılır (soket/liste oraya ait)."""
        if hata:
            print(f"[mail] {hata}", file=sys.stderr)
            return {"yeni": [], "hata": hata}

        ilk = self._ilk_aktarim
        yeniler = []
        for a in adaylar:
            if a["anahtar"] in self._gorulenler:
                continue
            self._gorulenler[a["anahtar"]] = None
            yeniler.append(a)

        eklenenler = []
        if yeniler:
            eklenenler = self._hologram.mailleri_ekle(yeniler, ilk_aktarim=ilk, hatirlat=hatirlat)
        if yeniler and self._not_kancasi is not None:
            try:
                self._not_kancasi.isle(yeniler, ilk_aktarim=ilk)
            except Exception as e:
                print(f"[mail] not çıkarma hatası: {e}", file=sys.stderr)
        if ilk:
            print(f"[mail] ilk içe aktarma: {len(eklenenler)} mail listeye alındı.", file=sys.stderr)
        self._ilk_aktarim = False
        self._onbellegi_kaydet()
        return {"yeni": eklenenler, "hata": None}

    # ------------------------------------------------------------------
    # IMAP (arka plan thread'inde çalışır - Qt nesnelerine DOKUNMAZ)

    def _imap_tarih(self, gun: int) -> str:
        """IMAP'ın beklediği 'DD-Mon-YYYY' biçimi - locale'den bağımsız."""
        aylar = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                 "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        tarih = datetime.now() - timedelta(days=gun)
        return f"{tarih.day:02d}-{aylar[tarih.month - 1]}-{tarih.year}"

    def _yeni_mailleri_getir(self):
        """Döner: (adaylar, hata_mesaji). Başarılıysa hata_mesaji None."""
        adres = os.environ.get("MAIL_ADRES", "").strip()
        sifre = os.environ.get("MAIL_UYGULAMA_SIFRESI", "").strip()
        if not adres or not sifre:
            return [], "MAIL_ADRES / MAIL_UYGULAMA_SIFRESI .env dosyasında eksik."

        sunucu = os.environ.get("MAIL_IMAP_SUNUCU", "imap.gmail.com").strip()
        port = int(os.environ.get("MAIL_IMAP_PORT", "993"))
        klasor = os.environ.get("MAIL_KLASOR", _VARSAYILAN_KLASOR).strip()
        gecmis_gun = int(os.environ.get("MAIL_GECMIS_GUN", "10"))

        adaylar = []
        try:
            with imaplib.IMAP4_SSL(sunucu, port, timeout=30) as M:
                M.login(adres, sifre)
                typ, _ = M.select(klasor, readonly=True)  # hiçbir bayrağı değiştirmez
                if typ != "OK":
                    return [], f"'{klasor}' klasörü açılamadı"

                tarih = self._imap_tarih(gecmis_gun)
                typ, veri = M.search(None, "SINCE", tarih)
                if typ != "OK":
                    return [], f"IMAP arama başarısız döndü ({typ})"
                idler = veri[0].split() if veri and veri[0] else []
                if not idler:
                    return [], None

                typ, uv = M.search(None, "SINCE", tarih, "UNSEEN")
                okunmamis = set(uv[0].split()) if typ == "OK" and uv and uv[0] else set()

                basliklar = self._basliklari_getir(M, idler)
                yeniler = []
                for seq in idler:
                    baslik = basliklar.get(seq)
                    if baslik is None:
                        continue
                    anahtar = self._anahtar(baslik)
                    if anahtar in self._gorulenler:
                        continue
                    yeniler.append((seq, anahtar, baslik))

                for seq, anahtar, baslik in yeniler:
                    govde = ""
                    try:
                        typ, d = M.fetch(seq, f"(BODY.PEEK[]<0.{_GOVDE_BAYT_SINIRI}>)")
                        if typ == "OK" and d and isinstance(d[0], tuple):
                            govde = self._govdeyi_al(email.message_from_bytes(d[0][1]))
                    except Exception:
                        govde = ""  # gövde alınamadıysa da mail listelensin
                    adaylar.append(self._aday_olustur(baslik, anahtar, govde, seq not in okunmamis))
        except imaplib.IMAP4.error as hata:
            print(f"[mail] IMAP girişi başarısız: {hata}", file=sys.stderr)
            return [], f"IMAP girişi reddedildi ({hata}) - adres/uygulama şifresi doğru mu?"
        except OSError as hata:
            print(f"[mail] IMAP bağlantı hatası: {hata}", file=sys.stderr)
            return [], f"sunucuya bağlanamadım ({hata}) - MAIL_IMAP_SUNUCU/PORT doğru mu, internet var mı?"
        except Exception as hata:
            print(f"[mail] beklenmeyen hata: {hata}", file=sys.stderr)
            return [], f"beklenmeyen hata: {hata}"

        return adaylar, None

    def _basliklari_getir(self, M, idler: list) -> dict:
        """{sıra_no(bytes): Message} - sadece başlıklar, 100'erli gruplar halinde."""
        sonuc = {}
        for i in range(0, len(idler), _BASLIK_PARCA):
            kume = b",".join(idler[i:i + _BASLIK_PARCA]).decode()
            typ, veri = M.fetch(kume, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM SUBJECT DATE)])")
            if typ != "OK" or not veri:
                continue
            for oge in veri:
                if not isinstance(oge, tuple):
                    continue
                eslesme = re.match(rb"\s*(\d+)\s", oge[0])
                if eslesme:
                    sonuc[eslesme.group(1)] = email.message_from_bytes(oge[1])
        return sonuc

    def _anahtar(self, baslik) -> str:
        message_id = str(baslik.get("Message-ID") or "").strip()
        return message_id or f"{baslik.get('From')}|{baslik.get('Subject')}|{baslik.get('Date')}"

    def _aday_olustur(self, baslik, anahtar: str, govde: str, okundu_imap: bool) -> dict:
        ham_gonderen = str(baslik.get("From", ""))
        konu = self._basligi_coz(str(baslik.get("Subject", ""))) or "(konu yok)"
        try:
            dt = parsedate_to_datetime(str(baslik.get("Date", "")))
            tarih = dt.astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
        except Exception:
            tarih = datetime.now().isoformat(timespec="seconds")
        return {
            "anahtar": anahtar,
            "kimden": self._basligi_coz(ham_gonderen),
            "adres": parseaddr(ham_gonderen)[1].lower(),
            "konu": konu,
            "ozet": self._ozet_cikar(govde) or konu,
            "govde": self._govde_temizle(govde),
            "tarih": tarih,
            "okundu_imap": okundu_imap,
        }

    def _govde_temizle(self, govde: str) -> str:
        """Tam metin (en fazla 20 bin karakter): satır sonları korunur, boş satırlar azaltılır."""
        satirlar = [s.rstrip() for s in (govde or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        metin = re.sub(r"\n{3,}", "\n\n", "\n".join(satirlar)).strip()
        return metin[:_GOVDE_KARAKTER_SINIRI]

    def _ozet_cikar(self, govde: str) -> str:
        temiz = re.sub(r"\s+", " ", govde or "").strip()
        if len(temiz) > _OZET_UZUNLUK:
            return temiz[:_OZET_UZUNLUK].rstrip() + "…"
        return temiz

    def _basligi_coz(self, deger: str) -> str:
        try:
            parcalar = decode_header(deger)
            return "".join(
                (p.decode(enc or "utf-8", errors="ignore") if isinstance(p, bytes) else p)
                for p, enc in parcalar
            ).strip()
        except Exception:
            return deger

    def _govdeyi_al(self, msg) -> str:
        if msg.is_multipart():
            for parca in msg.walk():
                if parca.get_content_type() == "text/plain":
                    try:
                        return parca.get_payload(decode=True).decode(
                            parca.get_content_charset() or "utf-8", errors="ignore")
                    except Exception:
                        continue
            for parca in msg.walk():
                if parca.get_content_type() == "text/html":
                    try:
                        html = parca.get_payload(decode=True).decode(
                            parca.get_content_charset() or "utf-8", errors="ignore")
                        return _html_den_metin(html)
                    except Exception:
                        continue
            return ""
        try:
            govde = msg.get_payload(decode=True).decode(
                msg.get_content_charset() or "utf-8", errors="ignore")
            if msg.get_content_type() == "text/html":
                return _html_den_metin(govde)
            return govde
        except Exception:
            return ""

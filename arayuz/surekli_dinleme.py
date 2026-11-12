"""
arayuz/surekli_dinleme.py

"Sürekli dinle" modu: mikrofon açık kalır ama HİÇBİR tanıma yapılmaz -
sadece çok ucuz bir ses-var/yok kontrolü (blok başına birkaç mikrosaniyelik
numpy işlemi) çalışır. Bir konuşma parçası bitince (kısa ve makul uzunluktaysa)
o parça, kullanıcının kaydettiği "Bubble" örnekleriyle ses_motoru.tani()
(MFCC + DTW) kullanılarak karşılaştırılır. Eşleşirse geri çağrı (uyandi_cb)
tetiklenir; asıl komutu dinleme/tanıma işini SesliKomut yapar (Ctrl+Space
akışının aynısı: bip -> komutu söyle -> tanı -> çalıştır).

Bu sınıf Qt'ye bağlı DEĞİL (test edilebilsin diye); geri çağrı kendi
thread'inden çağrılır, Qt tarafı bunu sinyalle ana thread'e taşır.

CPU/pil: konuşma yokken yapılan iş 50 ms'de bir ~800 örneğin enerjisini
hesaplamak. DTW sadece 0.2-2 sn'lik konuşma parçalarında çalışır. Arka
plan gürültüsü sürekli "konuşma" gibi görünürse 2 sn'yi aşan parçalar
tanımaya hiç gönderilmez (CPU boşa harcanmasın diye).

Ayarlar (.env, hepsi opsiyonel):
  SES_UYANDIRMA_SIKILIK  1'den küçük çarpan; tanıma mesafe sınırına uygulanır
             (varsayılan 0.85). Yanlışlıkla uyanıyorsa küçült (0.75),
             "Bubble" deyince uyanmıyorsa büyüt (1.0).
  SES_UYANDIRMA_SESSIZLIK  "Bubble" bittikten kaç sn sonra parça kapansın
             (varsayılan 0.35)
"""

import logging
import os
import threading
import time
from collections import deque

import numpy as np

from arayuz import ses_motoru as sm

logger = logging.getLogger("surekli_dinleme")

BLOK_SN = 0.05
MAKS_KELIME_SN = 2.0    # bundan uzun parça "Bubble" olamaz, tanımaya gönderme
MIN_KELIME_SN = 0.2     # tık/öksürük gibi çok kısa sesleri yok say
ONKAYIT_BLOK = 6        # konuşma başlamadan önceki 0.3 sn'yi de al (kelimenin başı kesilmesin)
TABAN_BLOK = 40         # gürültü tabanı için son 2 sn


class SurekliDinleyici:
    def __init__(self, uyandirma_depo, uyandi_cb):
        self._depo = uyandirma_depo
        self._cb = uyandi_cb
        self._aktif = False
        self._duraklat = False
        self._baslama = 0.0                 # bu ana kadar gelen sesi yok say
        self._nesil = 0                     # her baslat() yeni thread; eskiler kendiliğinden çıkar
        self._kapali = threading.Event()    # mikrofon akışı şu an KAPALI mı
        self._kapali.set()
        self._kilit = threading.Lock()

    # ------------------------------------------------------------------
    # Dışarıya açılan kontroller

    def aktif_mi(self) -> bool:
        return self._aktif

    def baslat(self) -> None:
        with self._kilit:
            self._aktif = True
            self._duraklat = False
            self._baslama = 0.0
            self._nesil += 1
            threading.Thread(target=self._dongu, args=(self._nesil,), daemon=True).start()

    def durdur(self) -> None:
        self._aktif = False

    def duraklat(self) -> None:
        """Mikrofonu bırak (başka biri kaydedecek). Ucuz ve tekrar çağrılabilir."""
        self._duraklat = True

    def devam(self, gecikme: float = 0.6) -> None:
        """Dinlemeye geri dön. gecikme: komutun kuyruk sesini/bip'i duymamak için."""
        self._baslama = time.monotonic() + gecikme
        self._duraklat = False

    def akis_kapali_bekle(self, zaman_asimi: float = 0.5) -> None:
        """duraklat()'tan sonra mikrofon gerçekten bırakılana kadar bekler."""
        self._kapali.wait(zaman_asimi)

    # ------------------------------------------------------------------

    def _calisiyor(self, nesil: int) -> bool:
        return self._aktif and self._nesil == nesil

    def _dongu(self, nesil: int) -> None:
        try:
            import sounddevice as sd
        except Exception as e:
            logger.error("sounddevice yüklenemedi, sürekli dinleme kapalı: %s", e)
            self._aktif = False
            return

        bekleme = 1.0
        blok = int(sm.ORNEK_HIZI * BLOK_SN)
        while self._calisiyor(nesil):
            if self._duraklat:
                self._kapali.set()
                time.sleep(0.1)
                continue
            uyandi = False
            try:
                self._kapali.clear()
                with sd.InputStream(samplerate=sm.ORNEK_HIZI, channels=1,
                                    dtype="float32", blocksize=blok) as akis:
                    uyandi = self._dinle(akis, nesil)
                bekleme = 1.0
            except Exception as e:
                logger.warning("mikrofon açılamadı (%s), %.0f sn sonra tekrar denenecek", e, bekleme)
                self._kapali.set()
                time.sleep(bekleme)
                bekleme = min(bekleme * 2, 10.0)
                continue
            self._kapali.set()
            if uyandi:
                self._duraklat = True   # komut kaydı mikrofonu alacak; devam()'ı o çağırır
                try:
                    self._cb()
                except Exception:
                    logger.exception("uyandırma geri çağrısı hata verdi")
                    self._duraklat = False
        self._kapali.set()

    def _dinle(self, akis, nesil: int) -> bool:
        """Akıştan okur; 'Bubble' duyulursa True döner (akış çağıran tarafta kapanır)."""
        blok = int(sm.ORNEK_HIZI * BLOK_SN)
        sessizlik = float(os.environ.get("SES_UYANDIRMA_SESSIZLIK", "0.35"))
        sikilik = float(os.environ.get("SES_UYANDIRMA_SIKILIK", "0.85"))
        sessiz_limit = max(1, int(round(sessizlik / BLOK_SN)))
        maks_blok = int(MAKS_KELIME_SN / BLOK_SN)

        taban = deque(maxlen=TABAN_BLOK)
        onkayit = deque(maxlen=ONKAYIT_BLOK)
        bloklar = []
        konusuyor = False
        ust_uste = sessiz = 0

        while self._calisiyor(nesil) and not self._duraklat:
            veri, _ = akis.read(blok)
            if time.monotonic() < self._baslama:
                continue
            x = veri[:, 0].copy()
            db = sm._blok_db(x)

            if len(taban) < 10 and not konusuyor:   # ilk 0.5 sn: sadece gürültü tabanını öğren
                taban.append(db)
                onkayit.append(x)
                continue

            esik = float(np.clip(np.median(taban) + 12.0, -50.0, -35.0))
            yuksek = db > esik

            if not konusuyor:
                taban.append(db)
                onkayit.append(x)
                ust_uste = ust_uste + 1 if yuksek else 0
                if ust_uste >= 2:           # üst üste 100 ms yüksek = konuşma başladı
                    konusuyor = True
                    bloklar = list(onkayit)
                    sessiz = 0
                continue

            bloklar.append(x)
            sessiz = 0 if yuksek else sessiz + 1

            if sessiz >= sessiz_limit:
                aday = np.concatenate(bloklar)
                bloklar, konusuyor, ust_uste = [], False, 0
                onkayit.clear()
                if self._degerlendir(aday, sikilik):
                    return True
            elif len(bloklar) >= maks_blok:
                # Çok uzun: konuşma/gürültü. Tanımaya gönderme; gürültü tabanını bununla güncelle.
                taban.extend(sm._blok_db(b) for b in bloklar[-20:])
                bloklar, konusuyor, ust_uste = [], False, 0
                onkayit.clear()
        return False

    def _degerlendir(self, aday: np.ndarray, sikilik: float) -> bool:
        ses = sm.sesi_kirp(aday)
        if ses is None or len(ses) < MIN_KELIME_SN * sm.ORNEK_HIZI:
            return False
        if sm.duragan_gurultu_mu(ses):
            logger.info("uyandırma: sabit gürültü (oynaklık %.1f dB), atlandı",
                        sm.ses_oynakligi(ses))
            return False
        t0 = time.perf_counter()
        komut, siralama = sm.tani(self._depo, ses, sikilik=sikilik)
        ms = (time.perf_counter() - t0) * 1000
        if siralama:
            logger.info("uyandırma: mesafe %.2f, %s (%.0f ms, ses %.2f sn, oynaklık %.1f dB)",
                        siralama[0][1], "EŞLEŞTİ" if komut else "eşleşmedi",
                        ms, len(ses) / sm.ORNEK_HIZI, sm.ses_oynakligi(ses))
        return komut is not None

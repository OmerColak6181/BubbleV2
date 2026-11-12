"""
arayuz/yazi_ses.py

Konuşmanı YAZIYA çevirip klavyeden yazılmış normal bir mesaj gibi çekirdeğe verir.
(Eski sesli_komut.py ses ÖRNEĞİ eşleştiriyordu; bu ise gerçekten anlıyor.)

Akış:
  Windows(Super)+Space (arayuz/kisayol.py -> yazi_tetiklendi)
    -> dinlemeyi_baslat(): bip + mikrofon kaydı (sessizlikte durur)
    -> faster-whisper (yerel, Türkçe) ile yazıya çevirme
    -> metin PaylasimliYurutucu'ya NORMAL MESAJ olarak gider
       (sohbetse sohbet, işse yetenek; sıra/onay mantığı aynen geçerli)
    -> cevap tepsi bildirimi olarak gösterilir

Model ilk kullanımda arka planda yüklenir (sen konuşurken), boşta kalınca
bellekten atılır. İlk çalıştırmada model internetten indirilir (small ~480 MB).

Ayarlar (~/.config/masaustu-pet.env, hepsi opsiyonel):
  WHISPER_MODEL     small (varsayılan) | base (hızlı/zayıf) | medium (yavaş/iyi)
  WHISPER_DIL       tr
  WHISPER_CIHAZ     cpu (varsayılan) | cuda
  WHISPER_HESAP     int8 (varsayılan, CPU için) | float16 (cuda için)
  WHISPER_THREADS   4  (CPU çekirdek sayısı sınırı)
  WHISPER_BEAM      1  (1 = en hızlı; 3-5 biraz daha doğru ama yavaş)
  WHISPER_BOSTA_DK  10 (bu kadar dk kullanılmazsa model bellekten atılır)
  YAZI_SESSIZLIK    1.0 (konuşma bitti saymak için sessizlik sn)
  YAZI_MAKS_SN      20  (en uzun kayıt)
"""

import gc
import logging
import os
import threading
import time

import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QSystemTrayIcon

from arayuz import ses_motoru as sm
from arayuz import tema as _tema

logger = logging.getLogger("yazi_ses")

# Whisper sessizlikte/gürültüde bazen uydurma "altyazı" cümleleri üretir.
_HAYALET = ("altyazı", "altyazi", "abone ol", "izlediğiniz için", "izlediginiz icin",
            "amara.org", "iyi seyirler")

# Whisper'a yardım: bu kelimeler sık geçecek, doğru yazsın.
_IPUCU = "Bubble, Firefox, YouTube, WhatsApp, Obsidian, Spotify, Gmail, Linux."


def _env(ad: str, varsayilan: str) -> str:
    return os.environ.get(ad, varsayilan).strip() or varsayilan


class YaziSes(QObject):
    _metin_hazir = pyqtSignal(str)      # kayıt thread'i -> ana thread
    _bildirim = pyqtSignal(str, int)    # her thread -> ana thread (tepsi mesajı)
    _bitti = pyqtSignal()
    # Sohbet penceresi bunları dinler (konuştukların ve cevap orada da görünsün)
    konusma_metni = pyqtSignal(str)
    cevap_metni = pyqtSignal(str)
    hata_metni = pyqtSignal(str)

    def __init__(self, paylasimli_yurutucu, kucuk_bubble=None, engel_var_mi=None,
                 kayit_oncesi=None, kayit_sonrasi=None):
        """
        engel_var_mi : () -> bool   True ise (örn. eski komut penceresi açık) tetik yok sayılır
        kayit_oncesi : ()           mikrofon başka yerde açıksa bırakması için (sürekli dinleme)
        kayit_sonrasi: ()           kayıt bitince çağrılır (mikrofon serbest)
        """
        super().__init__()
        self._paylasimli = paylasimli_yurutucu
        self._kucuk = kucuk_bubble
        self._engel_var_mi = engel_var_mi
        self._kayit_oncesi = kayit_oncesi
        self._kayit_sonrasi = kayit_sonrasi
        self._tepsi = None
        self._mesgul = False

        self._model = None
        self._model_kilit = threading.Lock()
        self._son_kullanim = time.monotonic()
        self._bekci_basladi = False

        self._metin_hazir.connect(self._gonder)
        self._bildirim.connect(self._bildirim_goster)
        self._bitti.connect(self._bitti_isle)

    def tepsi_baglan(self, tepsi: QSystemTrayIcon) -> None:
        self._tepsi = tepsi

    # ------------------------------------------------------------------
    # Tetik (ana thread)

    def dinlemeyi_baslat(self) -> None:
        if self._mesgul:
            return
        try:
            if self._engel_var_mi is not None and self._engel_var_mi():
                return
        except Exception:
            pass
        self._mesgul = True
        self._konusuyor(True)
        threading.Thread(target=self._is, daemon=True).start()

    # ------------------------------------------------------------------
    # Kayıt + yazıya çevirme (arka plan thread'i)

    def _is(self) -> None:
        mikrofon_serbest = False

        def serbest_birak():
            nonlocal mikrofon_serbest
            if not mikrofon_serbest:
                mikrofon_serbest = True
                if self._kayit_sonrasi is not None:
                    try:
                        self._kayit_sonrasi()
                    except Exception:
                        logger.exception("kayit_sonrasi hatası")

        try:
            if self._kayit_oncesi is not None:
                try:
                    self._kayit_oncesi()
                except Exception:
                    logger.exception("kayit_oncesi hatası")
            # Sen konuşurken model arka planda yüklensin (ilk seferde bekletmesin)
            threading.Thread(target=self._onyukle, daemon=True).start()

            ses = sm.ses_kaydet(
                maks_sn=float(_env("YAZI_MAKS_SN", "20")),
                sessizlik_sn=float(_env("YAZI_SESSIZLIK", "1.0")),
                bekleme_sn=4.0,
                bip_ile=True,
            )
            serbest_birak()

            if ses is None:
                self._bildirim.emit("Ses duyamadım.", 2500)
                return
            # "Kayıt bitti" işareti (alçak bip) + durum: artık seni dinlemiyor, anlamaya çalışıyor
            sm.bip(hz=520.0, sn=0.08, bekle=False)
            self._bildirim.emit("⏳ Anlıyorum…", 4000)
            t0 = time.perf_counter()
            self._modeli_al()
            t1 = time.perf_counter()
            metin = self._yaziya_cevir(ses)
            logger.info("yazıya çevirme: %.2f sn ses | model bekleme %.2f sn | çözme %.2f sn -> %r",
                        len(ses) / sm.ORNEK_HIZI, t1 - t0, time.perf_counter() - t1, metin)
            if not metin:
                self._bildirim.emit("Ne dediğini anlayamadım, tekrar söyler misin?", 3000)
                return
            self._metin_hazir.emit(metin)
        except Exception as e:
            logger.exception("yazıya çevirme hatası")
            self._bildirim.emit(f"Ses hatası: {e}", 5000)
        finally:
            serbest_birak()
            self._bitti.emit()

    def _onyukle(self) -> None:
        try:
            self._modeli_al()
        except Exception as e:
            logger.warning("model ön yüklemesi başarısız (asıl hata çeviri sırasında bildirilir): %s", e)

    def _modeli_al(self):
        with self._model_kilit:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError:
                    raise RuntimeError("faster-whisper kurulu değil (pip install faster-whisper).")
                boyut = _env("WHISPER_MODEL", "small")
                logger.info("Whisper modeli yükleniyor: %s", boyut)
                t0 = time.perf_counter()
                self._model = WhisperModel(
                    boyut,
                    device=_env("WHISPER_CIHAZ", "cpu"),
                    compute_type=_env("WHISPER_HESAP", "int8"),
                    cpu_threads=int(_env("WHISPER_THREADS", "4")),
                )
                logger.info("Whisper hazır (%.1f sn)", time.perf_counter() - t0)
                self._bekciyi_baslat()
            self._son_kullanim = time.monotonic()
            return self._model

    def _yaziya_cevir(self, ses: np.ndarray) -> str:
        model = self._modeli_al()
        segmentler, _ = model.transcribe(
            ses.astype(np.float32),
            language=_env("WHISPER_DIL", "tr"),
            beam_size=int(_env("WHISPER_BEAM", "1")),
            without_timestamps=True,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=_IPUCU,
        )
        metin = " ".join(s.text.strip() for s in segmentler).strip()
        self._son_kullanim = time.monotonic()
        dusuk = metin.lower()
        if len(metin) < 2 or any(h in dusuk for h in _HAYALET):
            return ""
        return metin

    # ------------------------------------------------------------------
    # Boşta kalınca modeli bellekten at (RAM)

    def _bekciyi_baslat(self) -> None:
        if self._bekci_basladi:
            return
        self._bekci_basladi = True

        def bekci():
            while True:
                time.sleep(30)
                limit = float(_env("WHISPER_BOSTA_DK", "10")) * 60
                if self._mesgul or self._model is None:
                    continue
                if time.monotonic() - self._son_kullanim > limit:
                    with self._model_kilit:
                        if not self._mesgul and self._model is not None:
                            self._model = None
                            gc.collect()
                            logger.info("Whisper boşta kaldı, bellekten atıldı.")

        threading.Thread(target=bekci, daemon=True).start()

    # ------------------------------------------------------------------
    # Ana thread: metni normal mesaj olarak çekirdeğe ver

    def _gonder(self, metin: str) -> None:
        self._bildir(f"🎙 {metin}", 2500)
        self.konusma_metni.emit(metin)

        def yanit(cevap):
            logger.info("cevap: %s", cevap)
            self.cevap_metni.emit(cevap)
            kisa = cevap if len(cevap) <= 400 else cevap[:400] + "… (devamı sohbet penceresinde)"
            self._bildirim.emit(kisa, 10000)

        def hata(h):
            self.hata_metni.emit(str(h))
            self._bildirim.emit(f"⚠ {h}", 6000)

        def bitti():
            self._konusuyor(not self._paylasimli.bos_mu())

        kabul = self._paylasimli.mesaj_baslat(
            metin, yanit, hata, bitti,
            sirada_cb=lambda n: self._bildirim.emit(f"⏳ Sıraya alındım ({n}.)", 2500),
        )
        if not kabul:
            self._bildir("Bubble çok yoğun, biraz sonra tekrar dene.", 4000)

    def _bitti_isle(self) -> None:
        self._mesgul = False
        self._konusuyor(not self._paylasimli.bos_mu())

    # ------------------------------------------------------------------

    def _konusuyor(self, deger: bool) -> None:
        if self._kucuk is not None:
            try:
                self._kucuk.set_konusuyor(deger)
            except Exception:
                pass

    def _bildir(self, metin: str, ms: int = 3000) -> None:
        self._bildirim.emit(metin, ms)

    def _bildirim_goster(self, metin: str, ms: int) -> None:
        logger.info(metin)
        if _tema.ayar_oku().get("sessiz"):   # "Sessize al": tepsi bildirimi çıkmaz
            return
        if self._tepsi is not None:
            self._tepsi.showMessage("Bubble", metin, QSystemTrayIcon.MessageIcon.Information, ms)

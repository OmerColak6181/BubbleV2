"""
arayuz/sesli_komut.py

Sesli komut sisteminin Qt tarafındaki yöneticisi. Akış:

  Ctrl+Space (arayuz/kisayol.py -> ses_tetiklendi)
    -> dinlemeyi_baslat(): küçük thread'de bip + mikrofon kaydı + tanıma
    -> _sonuc_islendi() (ana thread): eşleşen komut varsa çalıştır
       (riskli işaretliyse ÖNCE onay iste, değilse hiç sorma)

Riskli komut onayı: hologramdaki onay köprüsünü (OnayKoprusu) KULLANMIYOR,
çünkü o hologram penceresi açık olmadan hiç cevap alamaz ve ana thread'den
çağrılırsa program kilitlenir. Bunun yerine küçük bir Qt onay penceresi
(her zaman üstte) açılır - hologram kapalıyken de çalışır.

İki tetikleme yolu var:
  1) Ctrl+Space: mikrofon sadece o zaman birkaç saniye açılır.
  2) "Sürekli dinle" (tepsi menüsü, varsayılan KAPALI): mikrofon açık kalır,
     kullanıcının kaydettiği "Bubble" kelimesi duyulunca (bkz.
     arayuz/surekli_dinleme.py) Ctrl+Space ile AYNI akış başlar: bip ->
     komutu söyle -> tanı -> çalıştır. Bu mod açıkken diğer her şey
     (Ctrl+Space, pencereler, ses testi) sürekli dinleyiciyi duraklatır,
     mikrofon çakışmasın diye.
Tanıma LLM'e gitmez, tamamen yerelde.
"""

import json
import logging
import os
import shlex
import subprocess
import sys
import threading
import time

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QMessageBox, QSystemTrayIcon

from arayuz import ses_motoru as sm
from arayuz.komut_arayuzu import KomutDialogu, KomutYoneticisi, UyandirmaDialogu
from arayuz.surekli_dinleme import SurekliDinleyici

logger = logging.getLogger("sesli_komut")


class SesliKomut(QObject):
    _tanima_bitti = pyqtSignal(object, object, str, bool)  # (komut, siralama, hata, test_mi)
    test_sonuc = pyqtSignal(str)
    _uyandi_sinyal = pyqtSignal()   # sürekli dinleyici thread'inden ana thread'e

    def __init__(self, kucuk_bubble=None):
        super().__init__()
        self.depo = sm.KomutDeposu()
        self.uyandirma_depo = sm.KomutDeposu(kok=self.depo.kok / "uyandirma")
        self._kucuk = kucuk_bubble
        self._tepsi = None
        self._dinliyor = False
        self._dialog_acik = False
        self._tanima_bitti.connect(self._sonuc_islendi)
        self._surekli = SurekliDinleyici(self.uyandirma_depo, self._uyandi_sinyal.emit)
        self._uyandi_sinyal.connect(self._uyandi)
        self._onbellek_isit()
        # Son oturumda açıksa (ve "Bubble" kaydı varsa) kaldığı yerden devam et
        if self._ayar_oku("surekli_dinle", False) and self.uyandirma_depo.hepsi():
            self._surekli.baslat()

    def _onbellek_isit(self) -> None:
        """Ctrl+Space'e basınca beklememek için arka planda: sounddevice'ı
        import et, kayıtlı örneklerin özelliklerini ve referans mesafelerini
        önceden hesapla (ilk tanıma yoksa ~200 ms'den fazla sürebilir)."""
        def is_():
            try:
                import sounddevice  # noqa: F401
            except Exception:
                pass
            for depo in (self.depo, self.uyandirma_depo):
                for komut in depo.hepsi():
                    try:
                        depo.ornek_ozellikleri(komut)
                        depo.referans_mesafe(komut)
                    except Exception:
                        pass
        threading.Thread(target=is_, daemon=True).start()

    def tepsi_baglan(self, tepsi: QSystemTrayIcon) -> None:
        self._tepsi = tepsi
        if self._surekli.aktif_mi():
            self._bildir('Sürekli dinleme açık - "Bubble" de.')

    # ------------------------------------------------------------------
    # Küçük kalıcı ayarlar (komutlar/ayarlar.json)

    def _ayar_oku(self, anahtar: str, varsayilan):
        try:
            with open(self.depo.kok / "ayarlar.json", encoding="utf-8") as f:
                return json.load(f).get(anahtar, varsayilan)
        except Exception:
            return varsayilan

    def _ayar_yaz(self, anahtar: str, deger) -> None:
        yol = self.depo.kok / "ayarlar.json"
        try:
            try:
                with open(yol, encoding="utf-8") as f:
                    ayarlar = json.load(f)
            except Exception:
                ayarlar = {}
            ayarlar[anahtar] = deger
            self.depo.kok.mkdir(parents=True, exist_ok=True)
            with open(yol, "w", encoding="utf-8") as f:
                json.dump(ayarlar, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning("ayar yazılamadı: %s", e)

    # ------------------------------------------------------------------
    # Sürekli dinleme

    def surekli_aktif_mi(self) -> bool:
        return self._surekli.aktif_mi()

    def surekli_ayarla(self, acik: bool) -> bool:
        """Tepsi menüsündeki onay kutusu çağırır. Döner: gerçekten açık mı."""
        if acik:
            if not self.uyandirma_depo.hepsi():
                self._bildir('Önce "Bubble" kelimesini kaydet.')
                self.uyandirma_penceresi()
                if not self.uyandirma_depo.hepsi():
                    return False
            self._surekli.baslat()
            if self._dialog_acik or self._dinliyor:
                self._surekli.duraklat()
            self._ayar_yaz("surekli_dinle", True)
            self._bildir('Sürekli dinleme açık - "Bubble" de.')
            return True
        self._surekli.durdur()
        self._ayar_yaz("surekli_dinle", False)
        self._bildir("Sürekli dinleme kapatıldı.")
        return False

    def _uyandi(self) -> None:
        """Sürekli dinleyici 'Bubble' duydu (ana thread). Dinleyici kendini
        zaten duraklattı; burada ya komut kaydını başlatırız ya da devam ettiririz."""
        if self._dinliyor or self._dialog_acik:
            return  # o akış bitince devam() çağıracak
        if not self.depo.hepsi():
            self._bildir("Duydum ama kayıtlı komut yok (tepsi ikonu > Komut Ekle).")
            self._surekli.devam()
            return
        self._baslat(test_mi=False)

    # ------------------------------------------------------------------
    # Tray menüsünün çağırdığı pencereler

    def komut_ekle_penceresi(self) -> None:
        self._pencere_ac(lambda: KomutDialogu(self.depo))

    def yonetici_penceresi(self) -> None:
        self._pencere_ac(lambda: KomutYoneticisi(self))

    def uyandirma_penceresi(self) -> None:
        self._pencere_ac(lambda: UyandirmaDialogu(self.uyandirma_depo))

    def _pencere_ac(self, olustur) -> None:
        if self._dialog_acik:
            return
        self._dialog_acik = True  # pencere açıkken Ctrl+Space mikrofonu kapmasın
        self._surekli.duraklat()  # ...ve sürekli dinleyici de (kendi sesini kaydetmesin)
        try:
            olustur().exec()
        finally:
            self._dialog_acik = False
            self._onbellek_isit()  # komutlar değişmiş olabilir, yeniden ısıt
            if not self._dinliyor:
                self._surekli.devam()

    # ------------------------------------------------------------------
    # Dinleme

    def dinlemeyi_baslat(self) -> None:
        """Ctrl+Space."""
        if self._dinliyor or self._dialog_acik:
            return
        if not self.depo.hepsi():
            self._bildir("Henüz sesli komut eklenmemiş (tepsi ikonu > Komut Ekle).")
            return
        self._baslat(test_mi=False)

    def test_baslat(self) -> bool:
        if self._dinliyor:
            return False
        self._baslat(test_mi=True)
        return True

    def _baslat(self, test_mi: bool) -> None:
        self._dinliyor = True
        self._surekli.duraklat()
        self._dinliyor_goster(True)
        threading.Thread(target=self._dinle_is, args=(test_mi,), daemon=True).start()

    def _dinle_is(self, test_mi: bool) -> None:
        try:
            self._surekli.akis_kapali_bekle(0.5)  # mikrofon çakışması olmasın
            t0 = time.perf_counter()
            ses = sm.ses_kaydet(bip_ile=True)
            t1 = time.perf_counter()
            if ses is None:
                logger.info("süre: kayıt %.2f sn, ses duyulmadı", t1 - t0)
                self._tanima_bitti.emit(None, [], "Ses duyamadım.", test_mi)
                return
            komut, siralama = sm.tani(self.depo, ses)
            t2 = time.perf_counter()
            logger.info("süre: kayıt+bekleme %.2f sn (ses kendisi %.2f sn), tanıma %.0f ms",
                        t1 - t0, len(ses) / sm.ORNEK_HIZI, (t2 - t1) * 1000)
            self._tanima_bitti.emit(komut, siralama, "", test_mi)
        except Exception as e:
            self._tanima_bitti.emit(None, [], f"Mikrofon hatası: {e}", test_mi)

    def _dinliyor_goster(self, acik: bool) -> None:
        if self._kucuk is not None:
            try:
                self._kucuk.set_konusuyor(acik)  # maskot "canlanır" = dinliyorum
            except Exception:
                pass

    # ------------------------------------------------------------------

    @staticmethod
    def _siralama_metni(siralama) -> str:
        if not siralama:
            return "(karşılaştırılacak kayıt yok)"
        return "  |  ".join(
            f"{k['ad']}: {d:.2f}" if d != float("inf") else f"{k['ad']}: uzunluk uyumsuz"
            for k, d in siralama[:5])

    def _sonuc_islendi(self, komut, siralama, hata: str, test_mi: bool) -> None:
        try:
            self._sonuc_isle_ic(komut, siralama, hata, test_mi)
        finally:
            # Komut çalışıp (onay penceresi dahil) bitince sürekli dinlemeye dön
            if not self._dialog_acik:
                self._surekli.devam()

    def _sonuc_isle_ic(self, komut, siralama, hata: str, test_mi: bool) -> None:
        self._dinliyor = False
        self._dinliyor_goster(False)
        ozet = self._siralama_metni(siralama)
        logger.info("ses tanıma: %s", ozet)

        if test_mi:
            if hata:
                self.test_sonuc.emit(hata)
            elif komut is None:
                self.test_sonuc.emit(f"Eşleşme yok (reddedildi).  {ozet}")
            else:
                self.test_sonuc.emit(f"Eşleşti: '{komut['ad']}'  —  {ozet}")
            return

        if hata:
            if hata == "Ses duyamadım." and self._surekli.aktif_mi():
                hata = 'Ses duyamadım. Sadece "Bubble"ı dinliyorum.'
                logger.info("uyandırma sonrası konuşma yok: yanlış uyanma olabilir "
                            "(SES_UYANDIRMA_SIKILIK küçültmeyi dene)")
            self._bildir(hata)
        elif komut is None:
            en_yakin = f" (en yakın: {siralama[0][0]['ad']})" if siralama else ""
            self._bildir(f"Anlayamadım{en_yakin}.")
        else:
            self._calistir(komut)

    # ------------------------------------------------------------------
    # Çalıştırma

    def _onay_iste(self, komut: dict) -> bool:
        kutu = QMessageBox()
        kutu.setWindowTitle("Bubble — onay")
        kutu.setIcon(QMessageBox.Icon.Warning)
        kutu.setText(f"'{komut['ad']}' komutu çalıştırılsın mı?")
        kutu.setInformativeText(f"{sm.TURLER[komut['tur']]}: {komut['hedef']}")
        kutu.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        kutu.setDefaultButton(QMessageBox.StandardButton.No)
        kutu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        return kutu.exec() == QMessageBox.StandardButton.Yes

    def _calistir(self, komut: dict) -> None:
        if komut.get("riskli") and not self._onay_iste(komut):
            self._bildir(f"'{komut['ad']}' iptal edildi.")
            return

        tur, hedef = komut["tur"], os.path.expanduser(komut["hedef"])
        ortak = dict(start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if tur == "program":
                subprocess.Popen(shlex.split(hedef), **ortak)
            elif tur in ("dosya", "klasor"):
                if sys.platform.startswith("win"):
                    os.startfile(hedef)  # noqa
                else:
                    subprocess.Popen(["xdg-open", hedef], **ortak)
            elif tur == "komut":
                subprocess.Popen(komut["hedef"], shell=True, **ortak)
            else:
                self._bildir(f"Bilinmeyen komut türü: {tur}")
                return
        except Exception as e:
            self._bildir(f"'{komut['ad']}' çalıştırılamadı: {e}")
            return
        self._bildir(f"✓ {komut['ad']}")

    def _bildir(self, metin: str) -> None:
        logger.info(metin)
        if self._tepsi is not None:
            self._tepsi.showMessage("Bubble", metin,
                                    QSystemTrayIcon.MessageIcon.Information, 2500)

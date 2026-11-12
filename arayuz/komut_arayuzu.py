"""
arayuz/komut_arayuzu.py

Tray menüsünden açılan pencereler:
  KomutDialogu    - yeni komut ekle / var olanı düzenle (ad, tür, hedef,
                    "riskli" kutucuğu, birden fazla ses kaydı)
  KomutYoneticisi - kayıtlı komutların listesi (yeni/düzenle/sil) ve
                    "Ses testi" (dinler, komutu ÇALIŞTIRMADAN her komuta
                    olan mesafeyi gösterir - eşikleri ayarlamak için)

  UyandirmaDialogu - "Bubble" uyandırma kelimesinin ses örneklerini kaydeder
                    (KomutDialogu'nun sadece ses kaydı kısmı; sürekli dinleme için)

Mikrofon kaydı ayrı bir thread'de yapılır, pencere donmaz.
"""

import threading

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QVBoxLayout,
)

from arayuz import ses_motoru as sm

_YER_TUTUCU = {
    "program": "örn. firefox   (program adı ya da tam yol)",
    "dosya": "açılacak dosyanın yolu",
    "klasor": "açılacak klasörün yolu",
    "komut": "örn. notify-send merhaba",
}


class KomutDialogu(QDialog):
    _kayit_bitti = pyqtSignal(object, str)   # (ses | None, hata)
    _dosya_bitti = pyqtSignal(object, str)   # (parça listesi | None, hata)

    def __init__(self, depo, komut: dict = None, parent=None):
        super().__init__(parent)
        self._depo = depo
        self._komut = komut
        self._ornekler = depo.ornek_sesleri(komut) if komut else []
        self._kayitta = False

        self.setWindowTitle("Komutu Düzenle" if komut else "Komut Ekle")
        self.setMinimumWidth(460)
        self._kayit_bitti.connect(self._kayit_bitti_isle)
        self._dosya_bitti.connect(self._dosya_bitti_isle)

        self._ad = QLineEdit()
        self._ad.setPlaceholderText("örn. masaüstünü göster")
        self._tur = QComboBox()
        for anahtar, etiket in sm.TURLER.items():
            self._tur.addItem(etiket, anahtar)
        self._hedef = QLineEdit()
        self._gozat = QPushButton("Gözat…")
        self._riskli = QCheckBox("Riskli — çalıştırmadan önce onay iste")

        hedef_satir = QHBoxLayout()
        hedef_satir.addWidget(self._hedef, 1)
        hedef_satir.addWidget(self._gozat)
        self._hedef_satir = hedef_satir

        form = QFormLayout()
        self._form = form
        form.addRow("Komut adı:", self._ad)
        form.addRow("Ne yapsın:", self._tur)
        form.addRow("Hedef:", hedef_satir)
        form.addRow("", self._riskli)

        self._liste = QListWidget()
        self._liste.setMaximumHeight(110)
        self._kayit_ekle = QPushButton("● Ses kaydı ekle")
        self._dosya_ekle = QPushButton("📁 Ses dosyası ekle…")
        self._dinle = QPushButton("▶ Dinle")
        self._kaydi_sil = QPushButton("Sil")
        ses_butonlari = QHBoxLayout()
        for b in (self._kayit_ekle, self._dosya_ekle, self._dinle, self._kaydi_sil):
            ses_butonlari.addWidget(b)
        self._durum = QLabel("Komutu 3-5 kez söyleyip kaydet; farklı tonlarda/hızlarda olsun.")
        self._durum.setWordWrap(True)

        self._kaydet = QPushButton("Kaydet")
        self._iptal = QPushButton("İptal")
        alt = QHBoxLayout()
        alt.addStretch(1)
        alt.addWidget(self._iptal)
        alt.addWidget(self._kaydet)

        ana = QVBoxLayout(self)
        ana.addLayout(form)
        ana.addWidget(QLabel("Ses kayıtları:"))
        ana.addWidget(self._liste)
        ana.addLayout(ses_butonlari)
        ana.addWidget(self._durum)
        ana.addLayout(alt)

        self._tur.currentIndexChanged.connect(self._tur_degisti)
        self._gozat.clicked.connect(self._gozat_tikla)
        self._kayit_ekle.clicked.connect(self._kayit_baslat)
        self._dosya_ekle.clicked.connect(self._dosya_sec)
        self._dinle.clicked.connect(self._secili_dinle)
        self._kaydi_sil.clicked.connect(self._secili_sil)
        self._kaydet.clicked.connect(self._kaydet_tikla)
        self._iptal.clicked.connect(self.reject)

        if komut:
            self._ad.setText(komut["ad"])
            self._tur.setCurrentIndex(self._tur.findData(komut["tur"]))
            self._hedef.setText(komut["hedef"])
            self._riskli.setChecked(komut.get("riskli", False))
        self._tur_degisti()
        self._listeyi_yenile()

    # ------------------------------------------------------------------

    def _tur_degisti(self) -> None:
        tur = self._tur.currentData()
        self._hedef.setPlaceholderText(_YER_TUTUCU[tur])
        self._gozat.setVisible(tur != "komut")

    def _gozat_tikla(self) -> None:
        tur = self._tur.currentData()
        if tur == "klasor":
            yol = QFileDialog.getExistingDirectory(self, "Klasör seç")
        else:
            yol, _ = QFileDialog.getOpenFileName(self, "Dosya seç")
        if yol:
            self._hedef.setText(yol)

    def _listeyi_yenile(self) -> None:
        self._liste.clear()
        for i, ses in enumerate(self._ornekler, 1):
            self._liste.addItem(f"Kayıt {i}  ({len(ses) / sm.ORNEK_HIZI:.1f} sn)")

    def _butonlari_ayarla(self, acik: bool) -> None:
        for b in (self._kayit_ekle, self._dosya_ekle, self._dinle, self._kaydi_sil,
                  self._kaydet, self._iptal):
            b.setEnabled(acik)

    def _dosya_sec(self) -> None:
        if self._kayitta:
            return
        yollar, _ = QFileDialog.getOpenFileNames(
            self, "Ses dosyası seç", "",
            "Ses dosyaları (*.wav *.m4a *.mp3 *.ogg *.opus *.aac *.flac *.3gp *.amr *.webm "
            "*.mp4);;Tüm dosyalar (*)")
        if not yollar:
            return
        self._kayitta = True   # okunurken pencere kapanmasın / başka işlem başlamasın
        self._butonlari_ayarla(False)
        self._durum.setText("📁 Dosya okunuyor…")

        def is_():
            try:
                parcalar = []
                for yol in yollar:
                    parcalar += sm.sesi_parcala(sm.dosya_yukle(yol))
                self._dosya_bitti.emit(parcalar, "")
            except Exception as e:
                try:
                    self._dosya_bitti.emit(None, str(e))
                except RuntimeError:
                    pass

        threading.Thread(target=is_, daemon=True).start()

    def _dosya_bitti_isle(self, parcalar, hata: str) -> None:
        self._kayitta = False
        self._butonlari_ayarla(True)
        if hata:
            self._durum.setText(hata)
            return
        if not parcalar:
            self._durum.setText("Dosyada konuşma bulunamadı (çok sessiz ya da çok kısa).")
            return
        notlar = []
        bos = sm.DOSYA_MAKS_PARCA - len(self._ornekler)
        if len(parcalar) > max(bos, 0):
            parcalar = parcalar[:max(bos, 0)]
            notlar.append(f"En fazla {sm.DOSYA_MAKS_PARCA} kayıt tutuyorum, fazlası atıldı.")
        uzun = [p for p in parcalar if len(p) / sm.ORNEK_HIZI > sm.PARCA_MAKS_SN]
        if uzun:
            parcalar = [p for p in parcalar if p not in uzun]
            notlar.append(f"{len(uzun)} parça {sm.PARCA_MAKS_SN:.0f} sn'den uzun olduğu için "
                          "atıldı (komutlar arasında ~1 sn dur).")
        self._ornekler.extend(parcalar)
        self._listeyi_yenile()
        self._durum.setText(
            f"{len(parcalar)} kayıt eklendi (toplam {len(self._ornekler)}). "
            "▶ Dinle ile kontrol et, yanlış kesileni Sil. " + " ".join(notlar))

    def _kayit_baslat(self) -> None:
        if self._kayitta:
            return
        self._kayitta = True
        self._butonlari_ayarla(False)
        self._durum.setText("🎙 Bip sesinden sonra komutu söyle…")

        def is_():
            try:
                self._kayit_bitti.emit(sm.ses_kaydet(bip_ile=True), "")
            except Exception as e:
                try:
                    self._kayit_bitti.emit(None, str(e))
                except RuntimeError:
                    pass

        threading.Thread(target=is_, daemon=True).start()

    def _kayit_bitti_isle(self, ses, hata: str) -> None:
        self._kayitta = False
        self._butonlari_ayarla(True)
        if hata:
            self._durum.setText(f"Mikrofon hatası: {hata}")
        elif ses is None:
            self._durum.setText("Ses duyulmadı, tekrar dene.")
        else:
            self._ornekler.append(ses)
            self._listeyi_yenile()
            self._durum.setText(f"{len(self._ornekler)} kayıt var. "
                                "Tanınmazsa daha fazla ekleyebilirsin.")

    def _secili_dinle(self) -> None:
        satir = self._liste.currentRow()
        if 0 <= satir < len(self._ornekler):
            try:
                sm.sesi_cal(self._ornekler[satir])
            except Exception as e:
                self._durum.setText(f"Çalınamadı: {e}")

    def _secili_sil(self) -> None:
        satir = self._liste.currentRow()
        if 0 <= satir < len(self._ornekler):
            del self._ornekler[satir]
            self._listeyi_yenile()

    def _kaydet_tikla(self) -> None:
        ad = self._ad.text().strip()
        hedef = self._hedef.text().strip()
        if not ad or not hedef:
            self._durum.setText("Komut adı ve hedef boş olamaz.")
            return
        if not self._ornekler:
            self._durum.setText("En az bir ses kaydı lazım.")
            return
        komut = {
            "id": self._komut["id"] if self._komut else None,
            "ad": ad,
            "tur": self._tur.currentData(),
            "hedef": hedef,
            "riskli": self._riskli.isChecked(),
        }
        self._depo.ekle_veya_guncelle(komut, self._ornekler)
        self.accept()

    def reject(self) -> None:
        if self._kayitta:   # kayıt sürerken pencere kapanmasın
            return
        super().reject()


class UyandirmaDialogu(KomutDialogu):
    """Sürekli dinleme için "Bubble" kelimesinin örneklerini kaydeder.
    Komut adı/hedef alanları gizli; sadece ses kaydı listesi görünür.
    Depo, komutlarınkinden ayrıdır (komutlar/uyandirma/)."""

    def __init__(self, depo, parent=None):
        mevcut = depo.hepsi()[0] if depo.hepsi() else None
        super().__init__(depo, mevcut, parent)
        self.setWindowTitle("Uyandırma Kelimesi")
        self._ad.setText("bubble")
        self._tur.setCurrentIndex(self._tur.findData("komut"))
        self._hedef.setText("-")
        self._riskli.setChecked(False)
        try:  # Qt 6.4+: satırı etiketiyle birlikte gizle
            for oge in (self._ad, self._tur, self._hedef_satir, self._riskli):
                self._form.setRowVisible(oge, False)
        except (AttributeError, TypeError):
            pass  # eski sürümde alanlar görünür kalır, zararsız (hazır doldurulmuş)
        self._durum.setText('Sadece "Bubble" de ve kaydet. 5-6 kez, farklı ton/hızda '
                            '(sakin, hızlı, yüksek sesle) kaydet ki yanlış uyanma azalsın.')
        self.adjustSize()


class KomutYoneticisi(QDialog):
    def __init__(self, sesli, parent=None):
        super().__init__(parent)
        self._sesli = sesli
        self._depo = sesli.depo
        self.setWindowTitle("Sesli Komutlar")
        self.setMinimumSize(480, 380)

        self._liste = QListWidget()
        self._yeni = QPushButton("Yeni")
        self._duzenle = QPushButton("Düzenle")
        self._sil = QPushButton("Sil")
        self._test = QPushButton("🎙 Ses testi")
        self._kapat = QPushButton("Kapat")
        self._sonuc = QLabel("Ses testi: dinler ve komutu ÇALIŞTIRMADAN her komuta olan "
                             "mesafeyi gösterir (küçük = benzer).")
        self._sonuc.setWordWrap(True)

        butonlar = QHBoxLayout()
        for b in (self._yeni, self._duzenle, self._sil, self._test):
            butonlar.addWidget(b)
        butonlar.addStretch(1)
        butonlar.addWidget(self._kapat)

        ana = QVBoxLayout(self)
        ana.addWidget(self._liste, 1)
        ana.addLayout(butonlar)
        ana.addWidget(self._sonuc)

        self._yeni.clicked.connect(self._yeni_komut)
        self._duzenle.clicked.connect(self._komutu_duzenle)
        self._liste.itemDoubleClicked.connect(lambda _: self._komutu_duzenle())
        self._sil.clicked.connect(self._komutu_sil)
        self._test.clicked.connect(self._ses_testi)
        self._kapat.clicked.connect(self.accept)
        sesli.test_sonuc.connect(self._sonucu_goster)

        self._yenile()

    def done(self, kod: int) -> None:
        try:
            self._sesli.test_sonuc.disconnect(self._sonucu_goster)
        except TypeError:
            pass
        super().done(kod)

    def _yenile(self) -> None:
        self._liste.clear()
        for k in self._depo.hepsi():
            risk = "  ⚠ riskli" if k.get("riskli") else ""
            self._liste.addItem(
                f"{k['ad']}  —  {sm.TURLER[k['tur']]}: {k['hedef']}  "
                f"({len(k['ornekler'])} kayıt){risk}")

    def _secili(self):
        satir = self._liste.currentRow()
        komutlar = self._depo.hepsi()
        return komutlar[satir] if 0 <= satir < len(komutlar) else None

    def _yeni_komut(self) -> None:
        KomutDialogu(self._depo, parent=self).exec()
        self._yenile()

    def _komutu_duzenle(self) -> None:
        komut = self._secili()
        if komut:
            KomutDialogu(self._depo, komut, parent=self).exec()
            self._yenile()

    def _komutu_sil(self) -> None:
        komut = self._secili()
        if komut and QMessageBox.question(
                self, "Sil", f"'{komut['ad']}' komutu ve ses kayıtları silinsin mi?"
        ) == QMessageBox.StandardButton.Yes:
            self._depo.sil(komut["id"])
            self._yenile()

    def _ses_testi(self) -> None:
        if self._sesli.test_baslat():
            self._sonuc.setText("🎙 Bip sesinden sonra bir komut söyle…")
        else:
            self._sonuc.setText("Şu an zaten dinleniyor, biraz bekle.")

    def _sonucu_goster(self, metin: str) -> None:
        self._sonuc.setText(metin)

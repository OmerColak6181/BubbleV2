"""
arayuz/sosyal_onizleme.py

Paylaşım önizleme penceresi ("beraber yapma" modu). Sohbetten ayrı, sade Qt widget'ları (WebEngine yok: RAM'i yormaz).
Renkler arayuz/tema.py'den gelir (sohbet/pet ile aynı tema).

- Resme tıkla: yenile ya da kendi dosyanı seç -> ✓ Uygula
- Başlığa/maddelere tıkla: metni düzenle -> ✓
- Açıklamaya / etiketlere tıkla: düzenle -> ✓
- Alttaki ✓ Onayla: paylaşımı onaylayıp kuyruğa alır; Ana komutlar sohbetten verilir.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap, QGuiApplication
from PyQt6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from arayuz import tema as tema_modulu

RESIM_GEN = 360


class _Tiklanir(QLabel):
    tiklandi = pyqtSignal()

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.tiklandi.emit()
        super().mousePressEvent(e)


def _stil(t: dict) -> str:
    k = tema_modulu.karisim
    return (
        f"QWidget{{background:{t['bg']}; color:{t['yazi']}; font-size:13px;}}"
        f"QLabel#soluk{{color:{t['soluk']}; font-size:12px;}}"
        f"QLabel#kutu{{background:{t['yuzey']}; border:1px solid {t['cizgi']}; border-radius:10px; padding:8px;}}"
        f"QLabel#kutu:hover{{border-color:{t['vurgu']};}}"
        f"QLabel#resim{{background:{t['yuzey']}; border:1px solid {t['cizgi']}; border-radius:10px;}}"
        f"QLabel#resim:hover{{border-color:{t['vurgu']};}}"
        f"QPushButton{{background:{t['yuzey2']}; color:{t['yazi']}; border:1px solid {t['cizgi']}; border-radius:8px; padding:7px 14px;}}"
        f"QPushButton:hover{{background:{k(t['yuzey2'], t['vurgu'], 0.28)};}}"
        f"QPushButton:disabled{{color:{t['soluk']};}}"
        f"QPushButton#ana{{background:{t['vurgu']}; color:{t['vurgu_ustu']}; border:none; font-weight:bold;}}"
        f"QPushButton#ana:hover{{background:{t['parlak']};}}"
        f"QPlainTextEdit{{background:{t['yuzey']}; color:{t['yazi']}; border:1px solid {t['cizgi']}; border-radius:8px; padding:6px;}}"
    )


class _MetinDiyalogu(QDialog):
    def __init__(self, ust, baslik: str, ipucu: str, metin: str, tema: dict):
        super().__init__(ust)
        self.setWindowTitle(baslik)
        self.setStyleSheet(_stil(tema))
        self.setMinimumWidth(420)
        d = QVBoxLayout(self)
        ip = QLabel(ipucu)
        ip.setObjectName("soluk")
        ip.setWordWrap(True)
        d.addWidget(ip)
        self.kutu = QPlainTextEdit(metin)
        self.kutu.setMinimumHeight(170)
        d.addWidget(self.kutu)
        s = QHBoxLayout()
        s.addStretch(1)
        iptal = QPushButton("✕")
        tamam = QPushButton("✓ Uygula")
        tamam.setObjectName("ana")
        iptal.clicked.connect(self.reject)
        tamam.clicked.connect(self.accept)
        s.addWidget(iptal)
        s.addWidget(tamam)
        d.addLayout(s)

    @staticmethod
    def sor(ust, baslik, ipucu, metin, tema):
        dlg = _MetinDiyalogu(ust, baslik, ipucu, metin, tema)
        return dlg.kutu.toPlainText() if dlg.exec() == QDialog.DialogCode.Accepted else None


class _ResimDiyalogu(QDialog):
    """Sonuç: ('yenile', None) | ('yukle', yol) | None"""

    def __init__(self, ust, tema: dict, hazir_yol: str = ""):
        super().__init__(ust)
        self.setWindowTitle("Resim")
        self.setStyleSheet(_stil(tema))
        self.sonuc = None
        self._yol = hazir_yol
        d = QVBoxLayout(self)
        ip = QLabel("Resmi yenile (yeni telifsiz resim aranır) ya da kendi dosyanı seç.")
        ip.setObjectName("soluk")
        ip.setWordWrap(True)
        d.addWidget(ip)
        self.onizleme = QLabel("")
        self.onizleme.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.onizleme.setMinimumHeight(40)
        d.addWidget(self.onizleme)
        s = QHBoxLayout()
        yenile = QPushButton("↻ Yenile")
        sec = QPushButton("Dosya seç…")
        self.uygula = QPushButton("✓ Uygula")
        self.uygula.setObjectName("ana")
        self.uygula.setEnabled(False)
        iptal = QPushButton("✕")
        yenile.clicked.connect(self._yenile)
        sec.clicked.connect(self._sec)
        self.uygula.clicked.connect(self._uygula)
        iptal.clicked.connect(self.reject)
        for b in (yenile, sec, self.uygula, iptal):
            s.addWidget(b)
        d.addLayout(s)
        if hazir_yol:
            self._goster(hazir_yol)

    def _yenile(self):
        self.sonuc = ("yenile", None)
        self.accept()

    def _sec(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Resim seç", "", "Resimler (*.jpg *.jpeg *.png *.webp)")
        if yol:
            self._goster(yol)

    def _goster(self, yol: str):
        img = QImage(yol)
        if img.isNull():
            self.onizleme.setText("Bu dosya açılamadı.")
            return
        self._yol = yol
        self.onizleme.setPixmap(QPixmap.fromImage(img).scaled(260, 260, Qt.AspectRatioMode.KeepAspectRatio,
                                                              Qt.TransformationMode.SmoothTransformation))
        self.uygula.setEnabled(True)

    def _uygula(self):
        self.sonuc = ("yukle", self._yol)
        self.accept()

    @staticmethod
    def sor(ust, tema, hazir_yol: str = ""):
        dlg = _ResimDiyalogu(ust, tema, hazir_yol)
        dlg.exec()
        return dlg.sonuc


class OnizlemePenceresi(QWidget):
    def __init__(self, oturum):
        super().__init__(None, Qt.WindowType.Window)
        self.oturum = oturum
        self.tema = tema_modulu.tema_al()
        self.sayfa = 0
        self.setWindowTitle("Bubble — Paylaşım önizleme")
        self.setStyleSheet(_stil(self.tema))
        self.setFixedWidth(RESIM_GEN + 70)

        ana = QVBoxLayout(self)
        ana.setSpacing(8)
        self.durum = QLabel("")
        self.durum.setObjectName("soluk")
        self.durum.setWordWrap(True)
        ana.addWidget(self.durum)

        satir = QHBoxLayout()
        self.geri = QPushButton("◀")
        self.ileri = QPushButton("▶")
        for b in (self.geri, self.ileri):
            b.setFixedWidth(34)
        self.resim = _Tiklanir("")
        self.resim.setObjectName("resim")
        self.resim.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.resim.setFixedSize(RESIM_GEN, int(RESIM_GEN * 1350 / 1080))
        satir.addWidget(self.geri)
        satir.addWidget(self.resim)
        satir.addWidget(self.ileri)
        ana.addLayout(satir)
        self.sayac = QLabel("")
        self.sayac.setObjectName("soluk")
        self.sayac.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ana.addWidget(self.sayac)

        self.sayfa_yazi = _Tiklanir("")
        self.aciklama = _Tiklanir("")
        self.etiket = _Tiklanir("")
        for w in (self.sayfa_yazi, self.aciklama, self.etiket):
            w.setObjectName("kutu")
            w.setWordWrap(True)
            w.setTextFormat(Qt.TextFormat.PlainText)
            ana.addWidget(w)

        alt = QHBoxLayout()
        self.iptal = QPushButton("İptal")
        self.onay = QPushButton("✓ Onayla")
        self.onay.setObjectName("ana")
        alt.addWidget(self.iptal)
        alt.addStretch(1)
        alt.addWidget(self.onay)
        ana.addLayout(alt)
        ipucu = QLabel("Resme, başlığa ya da yazıya tıklayıp düzenle. Diğer komutları sohbetten ver.")
        ipucu.setObjectName("soluk")
        ipucu.setWordWrap(True)
        ana.addWidget(ipucu)

        self.geri.clicked.connect(lambda: self._git(-1))
        self.ileri.clicked.connect(lambda: self._git(1))
        self.resim.tiklandi.connect(self._resim_duzenle)
        self.sayfa_yazi.tiklandi.connect(self._sayfa_duzenle)
        self.aciklama.tiklandi.connect(self._aciklama_duzenle)
        self.etiket.tiklandi.connect(self._etiket_duzenle)
        self.onay.clicked.connect(oturum.onayla_pencere)
        self.iptal.clicked.connect(oturum.iptal_pencere)
        oturum.guncellendi.connect(self.yenile)
        oturum.durum_degisti.connect(self.durum.setText)
        oturum.dosya_iste.connect(self._dosya_iste)
        self.yenile()

    def goster(self) -> None:
        if not self.isVisible():
            ekran = QGuiApplication.primaryScreen().availableGeometry()
            self.adjustSize()
            self.move(ekran.right() - self.width() - 24, ekran.top() + 40)
        self.show()
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------------

    def _git(self, yon: int) -> None:
        n = len(self.oturum.kayit_kopyasi()["sayfalar"])
        if n:
            self.sayfa = (self.sayfa + yon) % n
            self.oturum.aktif_sayfa = self.sayfa
            self.yenile()

    def yenile(self) -> None:
        k = self.oturum.kayit_kopyasi()
        sayfalar = k["sayfalar"]
        self.sayfa = min(self.sayfa, max(len(sayfalar) - 1, 0))
        self.oturum.aktif_sayfa = self.sayfa
        hazir = k["asama"] == "duzenle" and not k["mesgul"]
        self.onay.setEnabled(hazir)
        self.durum.setText(k["durum"] or {"duzenle": "Hazır. Düzenleyebilirsin.", "alt_onay": "Alt başlıklar sohbette onay bekliyor.",
                                            "kaynak": "Sohbetten araştırma kararını bekliyorum.", "bilgi": "Sohbetten bilgiyi bekliyorum."}.get(k["asama"], ""))
        for b in (self.geri, self.ileri):
            b.setEnabled(len(sayfalar) > 1)
        if not sayfalar:
            self.resim.setPixmap(QPixmap())
            self.resim.setText("Hazırlanıyor…")
            self.sayac.setText("")
            self.sayfa_yazi.setText("")
            self.aciklama.setText("")
            self.etiket.setText("")
            return
        s = sayfalar[self.sayfa]
        img = QImage(s.get("dosya", "")) if s.get("dosya") else QImage()
        if img.isNull():
            self.resim.setPixmap(QPixmap())
            self.resim.setText("Resim çiziliyor…")
        else:
            self.resim.setPixmap(QPixmap.fromImage(img).scaled(self.resim.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                               Qt.TransformationMode.SmoothTransformation))
        self.sayac.setText(f"{self.sayfa + 1}/{len(sayfalar)}")
        self.sayfa_yazi.setText(s["baslik"] + "\n" + "\n".join("• " + m for m in s["maddeler"]))
        self.aciklama.setText(k["metin"] or "(açıklama yok)")
        self.etiket.setText(" ".join("#" + h for h in k["hashtagler"]) or "(etiket yok)")

    # ------------------------------------------------------------------ tıklamalar

    def _resim_duzenle(self) -> None:
        sonuc = _ResimDiyalogu.sor(self, self.tema)
        if not sonuc:
            return
        if sonuc[0] == "yenile":
            self.oturum.sayfa_resmi_yenile(self.sayfa)
        else:
            self.oturum.sayfa_resmi_yukle(self.sayfa, sonuc[1])

    def _dosya_iste(self, i: int) -> None:
        """Sohbetten 'N. resmi ben yükleyeceğim' denince."""
        self.goster()
        self.sayfa = i
        self.yenile()
        sonuc = _ResimDiyalogu.sor(self, self.tema)
        if sonuc and sonuc[0] == "yukle":
            self.oturum.sayfa_resmi_yukle(i, sonuc[1])
        elif sonuc and sonuc[0] == "yenile":
            self.oturum.sayfa_resmi_yenile(i)

    def _sayfa_duzenle(self) -> None:
        k = self.oturum.kayit_kopyasi()["sayfalar"]
        if not k:
            return
        s = k[self.sayfa]
        metin = _MetinDiyalogu.sor(self, "Sayfa metni", "İlk satır başlık, sonraki her satır bir madde.",
                                   s["baslik"] + "\n" + "\n".join(s["maddeler"]), self.tema)
        if metin is None:
            return
        satirlar = [x.strip().lstrip("•- ").strip() for x in metin.splitlines() if x.strip()]
        if satirlar:
            self.oturum.sayfa_metni_guncelle(self.sayfa, satirlar[0], satirlar[1:])

    def _aciklama_duzenle(self) -> None:
        metin = _MetinDiyalogu.sor(self, "Açıklama", "Instagram açıklaması (hashtag'ler ayrı).",
                                   self.oturum.kayit_kopyasi()["metin"], self.tema)
        if metin is not None:
            self.oturum.aciklama_guncelle(metin)

    def _etiket_duzenle(self) -> None:
        mevcut = " ".join("#" + h for h in self.oturum.kayit_kopyasi()["hashtagler"])
        metin = _MetinDiyalogu.sor(self, "Etiketler", "Boşlukla ayır, en fazla 8.", mevcut, self.tema)
        if metin is not None:
            self.oturum.etiket_guncelle(metin)

"""
arayuz/arka_plan.py

Tepsi menüsüne "Arka Plan (otomatik çalışanlar)" alt menüsü ekler: Bubble'ın kendiliğinden
çalışan parçalarını tek tek aç/kapa. Kapalı olan hiç başlamaz (RAM/CPU yemez); sen
sohbetten çağırınca yine çalışır. Ayarlar kalıcıdır (cekirdek/ayarlar_deposu.py).
Ayrıca "Mail notu: göndericileri seç…" penceresi burada.
"""

from PyQt6.QtCore import QObject, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout)

from cekirdek import ayarlar_deposu as ayar


class GondericiPenceresi(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Mail notu: göndericiler")
        self.setMinimumSize(440, 440)
        yer = QVBoxLayout(self)
        yer.addWidget(QLabel("İşaretli göndericilerden gelen maillerden NOT ÇIKARILIR.\n"
                             "İşareti kaldırdığından çıkarılmaz (mail listede yine görünür)."))
        self._liste = QListWidget()
        yer.addWidget(self._liste, 1)

        satir = QHBoxLayout()
        self._adres = QLineEdit()
        self._adres.setPlaceholderText("not çıkarılmayacak adres ekle")
        ekle = QPushButton("Ekle")
        ekle.clicked.connect(self._ekle)
        satir.addWidget(self._adres, 1)
        satir.addWidget(ekle)
        yer.addLayout(satir)

        kaydet = QPushButton("Kaydet")
        kaydet.clicked.connect(self._kaydet)
        yer.addWidget(kaydet)

        bilinen = dict(ayar.al("bilinen_gondericiler", {}))
        kapali = {str(a).lower() for a in ayar.al("mail_not_kapali", [])}
        for adres in sorted(set(bilinen) | kapali):
            self._satir_ekle(adres, bilinen.get(adres, ""), adres not in kapali)

    def _satir_ekle(self, adres: str, ad: str, isaretli: bool) -> None:
        oge = QListWidgetItem(f"{ad} <{adres}>" if ad and ad != adres else adres)
        oge.setData(Qt.ItemDataRole.UserRole, adres)
        oge.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        oge.setCheckState(Qt.CheckState.Checked if isaretli else Qt.CheckState.Unchecked)
        self._liste.addItem(oge)

    def _ekle(self) -> None:
        adres = self._adres.text().strip().lower()
        if "@" in adres:
            self._satir_ekle(adres, "", False)
            self._adres.clear()

    def _kaydet(self) -> None:
        kapali = []
        for i in range(self._liste.count()):
            oge = self._liste.item(i)
            if oge.checkState() != Qt.CheckState.Checked:
                kapali.append(oge.data(Qt.ItemDataRole.UserRole))
        ayar.ayarla("mail_not_kapali", kapali)
        self.accept()


class ArkaPlanYoneticisi(QObject):
    def __init__(self, yetenek_kayit=None, tepsi: QSystemTrayIcon = None):
        super().__init__()
        self._yk = yetenek_kayit
        self._tepsi = tepsi
        self._gorevler = []  # (ad, etiket, ac, kapat, varsayilan)

    def kaydet(self, ad: str, etiket: str, ac=None, kapat=None, varsayilan: bool = True) -> None:
        """ac/kapat: parametresiz çağrılır; False dönerse 'sonraki açılışta geçerli' denir."""
        self._gorevler.append((ad, etiket, ac, kapat, varsayilan))

    def _yetenek_gorevleri(self) -> list:
        if self._yk is None:
            return []
        yk = self._yk
        return [(f"yetenek:{isim}", f"{isim} (arka planda)",
                 (lambda i=isim: yk.baslat_yetenek(i)), (lambda i=isim: yk.durdur_yetenek(i)), True)
                for isim in yk.otomatik_olanlar()]

    def _degistir(self, ad, acik, ac, kapat) -> None:
        ayar.arka_plan_ayarla(ad, acik)
        fn = ac if acik else kapat
        sonuc = None
        if fn is not None:
            try:
                sonuc = fn()
            except Exception as e:
                print(f"[arka_plan] {ad}: {e}")
                sonuc = False
        if sonuc is False and self._tepsi is not None:
            self._tepsi.showMessage("Bubble", "Bu ayar bir sonraki açılışta geçerli olacak.",
                                    QSystemTrayIcon.MessageIcon.Information, 4000)

    def menuye_ekle(self, menu: QMenu) -> None:
        alt = QMenu("Arka Plan (otomatik çalışanlar)", menu)
        for ad, etiket, ac, kapat, varsayilan in self._gorevler + self._yetenek_gorevleri():
            eylem = QAction(etiket, alt)
            eylem.setCheckable(True)
            eylem.setChecked(ayar.arka_plan_acik_mi(ad, varsayilan))
            eylem.toggled.connect(lambda acik, a=ad, f1=ac, f2=kapat: self._degistir(a, acik, f1, f2))
            alt.addAction(eylem)
        alt.addSeparator()
        g = QAction("Mail notu: göndericileri seç…", alt)
        g.triggered.connect(lambda: GondericiPenceresi().exec())
        alt.addAction(g)
        once = next((e for e in menu.actions() if e.text() == "Yeniden Başlat"), None)
        if once is not None:
            menu.insertMenu(once, alt)
        else:
            menu.addMenu(alt)

"""
arayuz/worker.py

Kullanıcının panelden gönderdiği her mesaj için ayrı bir QThread.
Çekirdek zinciri (niyet_analiz -> yurutucu) burada çalışır; Qt ana
thread'i (arayüz, event loop) asla bloklanmaz. Riskli bir adımda
yurutucu "gui" yeteneğinin onay_sor'unu senkron çağırdığında, bu
thread threading.Event ile bekler (bkz. arayuz/panel.py:OnayKoprusu) -
o bekleme ana thread'i etkilemez, panel tepki vermeye devam eder.
"""

from PyQt6.QtCore import QThread, pyqtSignal


class CekirdekWorker(QThread):
    yanit_hazir = pyqtSignal(str)
    hata_olustu = pyqtSignal(str)
    plan_uretildi = pyqtSignal(list)

    def __init__(self, niyet_analizci, yurutucu, baglam, mesaj: str, parent=None):
        super().__init__(parent)
        self.niyet_analizci = niyet_analizci
        self.yurutucu = yurutucu
        self.baglam = baglam
        self.mesaj = mesaj

    def run(self) -> None:
        try:
            self.baglam.mesaj_ekle("kullanici", self.mesaj)
            plan = self.niyet_analizci.plan_olustur(self.mesaj, self.baglam.son_mesajlar())

            if not plan:
                self.hata_olustu.emit("Plan üretemedim - LLM hatası ya da geçersiz yanıt.")
                return

            self.plan_uretildi.emit(plan)

            sonuc = self.yurutucu.plani_calistir(plan)
            metin = self._sonucu_metne_cevir(sonuc)

            self.baglam.mesaj_ekle("asistan", metin)
            self.yanit_hazir.emit(metin)

        except Exception as hata:
            self.hata_olustu.emit(f"Beklenmedik hata: {hata}")

    def _sonucu_metne_cevir(self, sonuc: dict) -> str:
        parcalar = [str(cikti) for cikti in sonuc["tamamlanan_adimlar"].values()]

        if parcalar:
            return "\n\n".join(parcalar)

        if sonuc["atlanan_adimlar"]:
            ilk_sebep = next(iter(sonuc["atlanan_adimlar"].values()))
            return f"İşlem iptal edildi: {ilk_sebep}"

        if sonuc["basarisiz_adimlar"]:
            ilk_hata = next(iter(sonuc["basarisiz_adimlar"].values()))
            return f"Bir sorun oldu: {ilk_hata}"

        return "Plan çalıştı ama bir çıktı üretmedi."

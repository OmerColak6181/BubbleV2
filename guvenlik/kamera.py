"""
guvenlik/kamera.py

Webcam'den tek kare ya da (yüz kaydı için) birkaç kare yakalama.
Kamera her çağrıda açılıp kapatılıyor - sürekli açık tutmuyoruz,
kullanılmadığı zaman kamera ışığı yanmasın istiyoruz (gizlilik).

ISINMA KARELERİ: çoğu webcam açılır açılmaz otomatik pozlama/beyaz dengesi
henüz oturmadığı için karanlık/bozuk bir kare verir. Kamerayı açıp DİREKT
tek kare alırsak (eski davranış) bu bozuk kareyle çalışıp yüz hep
"bulunamadı" sonucu verebilir - muhtemelen "beni hiç tanımadı" sorununun
sebebi budur. Bu yüzden gerçek kareyi almadan önce birkaç kareyi atıp
kameranın "ısınmasını" bekliyoruz.
"""

import time

import cv2

_ISINMA_KARE = 5


def kare_yakala(cihaz_no: int = 0, isinma_kare: int = _ISINMA_KARE):
    kamera = cv2.VideoCapture(cihaz_no)
    if not kamera.isOpened():
        kamera.release()
        return None
    for _ in range(isinma_kare):
        kamera.read()
    basarili, kare = kamera.read()
    kamera.release()
    return kare if basarili else None


def kareler_yakala(adet: int, cihaz_no: int = 0, aralik_sn: float = 0.25,
                    isinma_kare: int = _ISINMA_KARE):
    kamera = cv2.VideoCapture(cihaz_no)
    if not kamera.isOpened():
        kamera.release()
        return []
    for _ in range(isinma_kare):
        kamera.read()
    kareler = []
    for _ in range(adet):
        basarili, kare = kamera.read()
        if basarili:
            kareler.append(kare)
        time.sleep(aralik_sn)
    kamera.release()
    return kareler


class KameraOturumu:
    """Kamerayı birkaç saniye AÇIK tutup tekrar tekrar kare okumak için
    (kilit ekranı taraması, 'kameraya bak' bekleme penceresi). Her karede
    kamerayı açıp kapatmaktan çok daha hafif. İş bitince kapat() şart."""

    def __init__(self, cihaz_no: int = 0, isinma_kare: int = _ISINMA_KARE):
        self._cihaz = cihaz_no
        self._isinma = isinma_kare
        self._kamera = None

    @property
    def acik(self) -> bool:
        return self._kamera is not None

    def ac(self) -> bool:
        kamera = cv2.VideoCapture(self._cihaz)
        if not kamera.isOpened():
            kamera.release()
            return False
        for _ in range(self._isinma):
            kamera.read()
        self._kamera = kamera
        return True

    def kare(self):
        if self._kamera is None:
            return None
        # Arada beklenen sürede biriken eski kareleri at, güncel kareyi al.
        for _ in range(2):
            self._kamera.grab()
        basarili, kare = self._kamera.read()
        return kare if basarili else None

    def kapat(self) -> None:
        if self._kamera is not None:
            self._kamera.release()
            self._kamera = None

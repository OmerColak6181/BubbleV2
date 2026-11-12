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

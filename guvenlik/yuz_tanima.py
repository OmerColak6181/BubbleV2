"""
guvenlik/yuz_tanima.py

Basit, hafif yüz tanıma: OpenCV'nin kendi Haar Cascade'i (yüz BULMA) +
LBPH - Local Binary Patterns Histograms (kimin yüzü olduğunu AYIRT
ETME). dlib/face_recognition kütüphanesi bilinçli olarak KULLANILMADI -
kurulumu (cmake/boost derlemesi) çoğu sistemde sorunlu oluyor;
opencv-contrib-python tek pip paketiyle geliyor, ekstra derleme
gerektirmiyor (bu ortamda test edildi, sorunsuz kuruldu).

BİLİNÇLİ GÜVENLİK KARARI: gerçek işletim sistemi şifresi burada
SORULMUYOR/DOĞRULANMIYOR - kendi uydurma bir diyalogda gerçek sistem
şifresini isteyip kendi kodumuzla karşılaştırmak güvensiz bir alışkanlık
(gerçek bir kimlik doğrulama katmanı - PAM vb. - olmadan şifreyi düz
metin karşılaştırması, ayrıca kullanıcıyı "her açılan kutuya şifreni
yaz" alışkanlığına alıştırır). Bunun yerine ayrı, sadece bu özellik
için bir PIN kullanılıyor (YUZ_KILIDI_PIN ortam değişkeni).
"""

import os
from pathlib import Path

import cv2
import numpy as np

MODEL_YOLU = Path(os.path.expanduser("~/.config/bubble/yuz_modeli.xml"))
# LBPH'de DÜŞÜK değer = daha iyi eşleşme (bir mesafe ölçüsü). 50 bilinçli
# olarak SIKI tutuldu: testte 80 eşiğiyle tamamen farklı bir kişi (güven
# skoru ~78) yanlışlıkla "eşleşme" sayıldı - bu bir güvenlik açığı olurdu.
# 50'de bu spesifik yanlış-kabul artık reddediliyor. Bedeli: gerçek sen de
# farklı ışık/açıda bazen "tanınmayan kişi" sayılıp PIN girmen gerekebilir
# - bu can sıkıcı ama güvenli tarafta bir hata; tersi (başkasını sen
# sanması) güvenlik açığı olurdu. Kendi ortamına göre ayarlamak istersen
# YUZ_ESIK_DEGERI ortam değişkeniyle değiştirebilirsin.
VARSAYILAN_ESIK = 50.0


class YuzTanima:
    def __init__(self):
        self._dedektor = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        self._tanyici = cv2.face.LBPHFaceRecognizer_create()
        self._egitildi = False
        self._esik = float(os.environ.get("YUZ_ESIK_DEGERI", VARSAYILAN_ESIK))
        self._yukle_varsa()

    def _yukle_varsa(self) -> None:
        if MODEL_YOLU.exists():
            try:
                self._tanyici.read(str(MODEL_YOLU))
                self._egitildi = True
            except Exception:
                self._egitildi = False

    def kayitli_mi(self) -> bool:
        return self._egitildi

    def _yuzleri_bul(self, gri_kare):
        return self._dedektor.detectMultiScale(
            gri_kare, scaleFactor=1.1, minNeighbors=5, minSize=(80, 80)
        )

    def kaydet(self, kareler: list, ekle: bool = False) -> dict:
        """
        Birkaç kare (BGR, örn. 15-20 tane) alıp yüzü kırpıp eğitir.
        ekle=False (varsayılan): eski model silinir, sıfırdan eğitilir.
        ekle=True: mevcut modelin ÜSTÜNE yeni örnekler eklenir (farklı
        ışık/açı biriktirmek için). Model yoksa normal kayıt yapılır.
        """
        yuz_ornekleri = []
        for kare in kareler:
            gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
            yuzler = self._yuzleri_bul(gri)
            if len(yuzler) == 0:
                continue
            x, y, w, h = max(yuzler, key=lambda r: r[2] * r[3])
            yuz_ornekleri.append(cv2.resize(gri[y:y + h, x:x + w], (200, 200)))

        if len(yuz_ornekleri) < 5:
            return {
                "basarili": False,
                "hata": f"yeterli yüz görüntüsü yakalanamadı ({len(yuz_ornekleri)}/5+, "
                        f"ışığa/kameraya bak ve tekrar dene).",
            }

        etiketler = np.zeros(len(yuz_ornekleri), dtype=np.int32)
        if ekle and self._egitildi:
            self._tanyici.update(yuz_ornekleri, etiketler)
        else:
            self._tanyici = cv2.face.LBPHFaceRecognizer_create()
            self._tanyici.train(yuz_ornekleri, etiketler)
        MODEL_YOLU.parent.mkdir(parents=True, exist_ok=True)
        self._tanyici.save(str(MODEL_YOLU))
        self._egitildi = True
        return {"basarili": True, "kayit_sayisi": len(yuz_ornekleri), "eklendi": bool(ekle)}

    def dogrula(self, kare) -> dict:
        """
        Döner: {"yuz_bulundu": bool, "eslesme": bool|None, "guven": float|None}
        eslesme sadece yuz_bulundu True VE model eğitilmişse anlamlı.
        """
        if not self._egitildi:
            return {"yuz_bulundu": False, "eslesme": None, "guven": None}

        gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
        yuzler = self._yuzleri_bul(gri)
        if len(yuzler) == 0:
            return {"yuz_bulundu": False, "eslesme": None, "guven": None}

        x, y, w, h = max(yuzler, key=lambda r: r[2] * r[3])
        kirpilmis = cv2.resize(gri[y:y + h, x:x + w], (200, 200))
        _etiket, guven = self._tanyici.predict(kirpilmis)
        return {"yuz_bulundu": True, "eslesme": guven <= self._esik, "guven": float(guven)}

    def yuzleri_coz(self, kare) -> list:
        """Karedeki TÜM yüzleri döner (dogrula() sadece en büyüğüne bakar).
        Her eleman: {"kirpik": 200x200 gri, "alan": int, "sahip": bool, "guven": float|None}
        'sahip' = sahibin kayıtlı yüzüyle eşleşti mi."""
        gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
        sonuc = []
        for (x, y, w, h) in self._yuzleri_bul(gri):
            kirpik = cv2.resize(gri[y:y + h, x:x + w], (200, 200))
            sahip, guven = False, None
            if self._egitildi:
                _etiket, guven = self._tanyici.predict(kirpik)
                sahip = guven <= self._esik
            sonuc.append({"kirpik": kirpik, "alan": int(w * h), "sahip": bool(sahip),
                          "guven": None if guven is None else float(guven)})
        return sonuc

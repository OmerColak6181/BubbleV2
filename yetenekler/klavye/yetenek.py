"""
yetenekler/klavye/yetenek.py

On Parmak Arenası'nı (Q/F klavye düzeni için 10 parmak yazma alıştırma
uygulaması: çöp adam dövüşü, bisiklet yarışı, klavye öğretimi) Bubble
içinden kendi (native) PyQt6 penceresinde açan yetenek.

BİLİNÇLİ TASARIM KARARI: Asıl iş mantığı (yerel node server.js'i
başlatma/durdurma, QWebEngineView penceresi açma, pencere zaten açıksa
öne getirme) tamamen bubble/klavye_penceresi.py içinde yaşıyor - bu
dosya sadece o mantığı Bubble'ın TemelYetenek sözleşmesine
(manifest/calistir/aktif_mi) saran ince bir katman. Diğer yeteneklerle
(sohbet, dosya) aynı kalıp: parametresiz, tek aksiyonlu, riskli değil.

Kurulum notu: bu dosyanın kardeşi olarak bubble/klavye_penceresi.py'nin
de aynı klasörde (yetenekler/klavye/bubble/klavye_penceresi.py) durması
gerekiyor - bkz. BUBBLE-KURULUM.md.
"""

from yetenekler.temel_yetenek import TemelYetenek

try:
    from yetenekler.klavye.bubble.klavye_penceresi import klavye_penceresini_ac
    HAS_KLAVYE_PENCERESI = True
    _IMPORT_HATASI = ""
except ImportError as e:
    HAS_KLAVYE_PENCERESI = False
    _IMPORT_HATASI = str(e)


class KlavyeYetenegi(TemelYetenek):

    def manifest(self) -> dict:
        return {
            "isim": "klavye",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "ac",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                # Parametresiz, net komutlar - LLM planlayıcıya hiç gitmeden çalışır.
                {"kalip": ["klavye", "on parmak", "on parmak arenası",
                           "on parmak arenasi", "yazı seti", "yazi seti",
                           "daktilo", "yazma alıştırması", "yazma alistirmasi",
                           "yazma pratiği", "yazma pratigi"],
                 "aksiyon": "ac", "param": {}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon != "ac":
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

        if not HAS_KLAVYE_PENCERESI:
            return self.basarisiz_sonuc(
                "On Parmak Arenası penceresi açılamıyor - PyQt6 ve "
                "PyQt6-WebEngine kurulu mu, dosya doğru yerde mi kontrol et. "
                f"İçe aktarma hatası: {_IMPORT_HATASI}"
            )

        try:
            klavye_penceresini_ac()
        except Exception as hata:
            return self.basarisiz_sonuc(f"pencere açılamadı: {hata}")

        return self.basarili_sonuc("On Parmak Arenası açıldı ⌨️")

    def aktif_mi(self) -> bool:
        return HAS_KLAVYE_PENCERESI

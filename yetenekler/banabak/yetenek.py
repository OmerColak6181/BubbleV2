"""
yetenekler/banabak/yetenek.py

"Bana bak" / "kameradan bak" gibi cümlelerle Bubble'ı kameraya baktırır: kamera kısa
süre açılır, el sallarsan Bubble sevinir ve klonlardan oluşan bir el sana el sallar
(bkz. arayuz/el_sallama.py). "el salla" der demez de eli gösterir (kamera olmadan).
Klasör adında alt çizgi yok - klavyede yazması kolay olsun diye.
"""

from yetenekler.temel_yetenek import TemelYetenek

_BAK = [
    "bana bak", "bana baksana", "bana bi bak", "bana bir bak", "bana bakar mısın",
    "bana bakar misin", "bana bak bakalım", "bana bak bi", "bana bi baksana",
    "kameradan bak", "kameradan baksana", "kameraya bak", "kameraya baksana",
    "bana kameradan bak", "bana kameradan baksana", "kameradan bana bak",
    "kameradan bana baksana", "kameraya bana bak", "kameraya bana baksana",
    "bubble bana bak", "bubble bana baksana", "bubble kameradan bak",
    "bubble kameradan baksana", "bubble kameraya bak", "bubble kameraya baksana",
]
_EL = ["el salla", "el sallasana", "bana el salla", "bana el sallasana",
       "bubble el salla", "bubble bana el salla"]


class BanaBakYetenegi(TemelYetenek):

    def manifest(self) -> dict:
        return {
            "isim": "banabak",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {   # kullanıcı "bana bak / bana baksana / kameradan bak" derse: Bubble kameraya bakar
                    "ad": "bak",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {   # kullanıcı "el salla" derse: klonlardan oluşan el ekranda el sallar (kamera yok)
                    "ad": "elgoster",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                {"kalip": _BAK, "aksiyon": "bak", "param": {}},
                {"kalip": _EL, "aksiyon": "elgoster", "param": {}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        try:
            from arayuz import el_sallama
        except Exception as hata:
            return self.basarisiz_sonuc(f"el sallama modülü yüklenemedi: {hata}")
        if aksiyon == "bak":
            if not el_sallama.bana_bak_iste():
                return self.basarisiz_sonuc("el sallama henüz kurulmadı (bubble_baslat.py'ye eklenmemiş).")
            return self.basarili_sonuc("Bakıyorum 👀")
        if aksiyon == "elgoster":
            if not el_sallama.el_goster_iste(""):
                return self.basarisiz_sonuc("el sallama henüz kurulmadı (bubble_baslat.py'ye eklenmemiş).")
            return self.basarili_sonuc("👋")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

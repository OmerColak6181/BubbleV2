"""
yetenekler/gozlem/yetenek.py

Arka planda periyodik ekran görüntüsü alıp kendiliğinden yorum yapan
bekçiyi (arayuz/ekran_gozlemci.py) sohbetten açıp kapatmak için.
guvenlik yeteneğindeki izleyici_baglan() deseniyle aynı mantık -
bubble_baslat.py, gozlemciyi kurduktan sonra gozlemci_baglan() ile
burayı bağlar.
"""

from yetenekler.temel_yetenek import TemelYetenek


class GozlemYetenegi(TemelYetenek):

    def __init__(self):
        self.gozlemci = None

    def gozlemci_baglan(self, gozlemci) -> None:
        self.gozlemci = gozlemci

    def manifest(self) -> dict:
        return {
            "isim": "gozlem",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "gozlemi_ac",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "gozlemi_kapat",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                {"kalip": ["ekranımı izlemeyi kapat", "gözlemi kapat"],
                 "aksiyon": "gozlemi_kapat", "param": {}},
                {"kalip": ["ekranımı izlemeyi aç", "gözlemi aç"],
                 "aksiyon": "gozlemi_ac", "param": {}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if self.gozlemci is None:
            return self.basarisiz_sonuc("ekran gözlemcisi henüz başlatılmadı.")

        if aksiyon == "gozlemi_ac":
            self.gozlemci.gozlemi_ac()
            return self.basarili_sonuc("Tamam, ekranına ara sıra göz atarım.")

        if aksiyon == "gozlemi_kapat":
            self.gozlemci.gozlemi_kapat()
            return self.basarili_sonuc("Tamam, ekranına bakmayı kesiyorum.")

        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        return True

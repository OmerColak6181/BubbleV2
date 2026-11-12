"""
yetenekler/guvenlik/yetenek.py

Arka planda sürekli çalışan yüz kilidi bekçisini (guvenlik/izleyici.py)
sohbetten kontrol etmek için: yüz kaydı yapma ve izlemeyi geçici olarak
erteleme ("1 saat bakma" gibi). gui yeteneğindeki koprusu_baglan()
deseniyle aynı mantık - bubble_baslat.py, izleyiciyi kurduktan sonra
izleyici_baglan() ile burayı bağlar.
"""

from yetenekler.temel_yetenek import TemelYetenek


class GuvenlikYetenegi(TemelYetenek):

    def __init__(self):
        self.izleyici = None

    def izleyici_baglan(self, izleyici) -> None:
        self.izleyici = izleyici

    def manifest(self) -> dict:
        return {
            "isim": "guvenlik",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "yuz_kaydet",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "yuz_ekle",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "izlemeyi_ertele",
                    "parametreler": {"dakika": "int"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                {"kalip": ["yüzümü kaydet", "yuzumu kaydet"], "aksiyon": "yuz_kaydet", "param": {}},
                {"kalip": ["yüzümü ekle", "yuzumu ekle", "yüzüme örnek ekle", "yüzümü güçlendir"],
                 "aksiyon": "yuz_ekle", "param": {}},
                {"kalip": ["1 saat bakma", "bir saat bakma", "1 saat izleme yapma"],
                 "aksiyon": "izlemeyi_ertele", "param": {"dakika": 60}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if self.izleyici is None:
            return self.basarisiz_sonuc("yüz izleyici henüz başlatılmadı.")

        if aksiyon == "yuz_kaydet":
            sonuc = self.izleyici.yuzumu_kaydet()
            if not sonuc.get("basarili"):
                return self.basarisiz_sonuc(sonuc.get("hata", "kayıt başarısız."))
            return self.basarili_sonuc(
                f"Yüzün kaydedildi ({sonuc['kayit_sayisi']} örnekle). "
                f"Artık periyodik olarak kontrol edeceğim."
            )

        if aksiyon == "yuz_ekle":
            sonuc = self.izleyici.yuzumu_kaydet(ekle=True)
            if not sonuc.get("basarili"):
                return self.basarisiz_sonuc(sonuc.get("hata", "ekleme başarısız."))
            return self.basarili_sonuc(
                f"Yüzüne {sonuc['kayit_sayisi']} yeni örnek eklendi, eskiler korundu."
            )

        if aksiyon == "izlemeyi_ertele":
            try:
                dakika = float(params.get("dakika", 60))
            except (TypeError, ValueError):
                dakika = 60
            self.izleyici.ertele(dakika)
            return self.basarili_sonuc(f"{int(dakika)} dakika boyunca yüz kontrolü yapmayacağım.")

        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        return True

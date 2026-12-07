"""
yetenekler/guvenlik/yetenek.py

Yüz kilidi bekçisini (guvenlik/izleyici.py) sohbetten kontrol eder:
yüz kaydı, izlemeyi erteleme ve MİSAFİR yönetimi.

Misafir komutları doğal cümleyle verilir (aksiyon adı yazmak gerekmez), örn.:
  "Ali'yi misafir olarak ekle"      -> yüzünü kaydeder (izin vermez)
  "Ali'ye 2 gün izin aç"            -> 1-7 gün tarama izni
  "Ali'nin iznini kapat"
  "misafirleri göster"
Misafir komutlarının hepsi sadece SAHİBİN yüzü doğrulanırsa çalışır.
"""

from yetenekler.temel_yetenek import TemelYetenek

_SAHIP_RED = ("Yüzünü doğrulayamadım. Bu komutu sadece sen verebilirsin; "
              "kameraya bakıp tekrar söyle.")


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
                {"ad": "yuz_kaydet", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "yuz_ekle", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "izlemeyi_ertele", "parametreler": {"dakika": "int"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "misafir_ekle", "parametreler": {"isim": "str"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "misafir_izin_ac", "parametreler": {"isim": "str", "gun": "int"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "misafir_izin_kapat", "parametreler": {"isim": "str"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "misafir_sil", "parametreler": {"isim": "str"},
                 "cikti_tipi": "metin", "riskli": True},
                {"ad": "misafir_listele", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "davetsizleri_sifirla", "parametreler": {},
                 "cikti_tipi": "metin", "riskli": True},
            ],
            "hizli_kaliplar": [
                {"kalip": ["yüzümü kaydet", "yuzumu kaydet"], "aksiyon": "yuz_kaydet", "param": {}},
                {"kalip": ["yüzümü ekle", "yuzumu ekle", "yüzüme örnek ekle", "yüzümü güçlendir"],
                 "aksiyon": "yuz_ekle", "param": {}},
                {"kalip": ["1 saat bakma", "bir saat bakma", "1 saat izleme yapma"],
                 "aksiyon": "izlemeyi_ertele", "param": {"dakika": 60}},
                {"kalip": ["misafirleri göster", "misafirleri listele", "misafir listesi",
                           "misafirleri goster", "misafir listesini göster"],
                 "aksiyon": "misafir_listele", "param": {}},
                {"kalip": ["davetsizleri sıfırla", "davetsiz listesini sıfırla"],
                 "aksiyon": "davetsizleri_sifirla", "param": {}},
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

        if aksiyon == "misafir_listele":
            satirlar = self.izleyici.misafirler.listele()
            if not satirlar:
                return self.basarili_sonuc("Kayıtlı misafir yok.")
            return self.basarili_sonuc("Misafirler:\n" + "\n".join(satirlar))

        if aksiyon in ("misafir_ekle", "misafir_izin_ac", "misafir_izin_kapat",
                       "misafir_sil", "davetsizleri_sifirla"):
            if not self.izleyici.sahip_dogrula():
                return self.basarisiz_sonuc(_SAHIP_RED)
            m = self.izleyici.misafirler

            if aksiyon == "davetsizleri_sifirla":
                m.davetsiz_sifirla()
                return self.basarili_sonuc("Davetsiz listesi sıfırlandı (fotoğraflar klasörde duruyor).")

            isim = str(params.get("isim", "")).strip()
            if not isim:
                return self.basarisiz_sonuc("Hangi misafiri kastettiğini anlayamadım.")

            if aksiyon == "misafir_ekle":
                sonuc = self.izleyici.misafir_ekle(isim)
                if not sonuc.get("basarili"):
                    return self.basarisiz_sonuc(sonuc.get("hata", "misafir eklenemedi."))
                return self.basarili_sonuc(
                    f"{isim} kaydedildi ({sonuc['kayit_sayisi']} örnek). Şimdilik izni yok; "
                    f"geldiği gün \"{isim}'e 1 gün izin aç\" de."
                )
            if aksiyon == "misafir_izin_ac":
                sonuc = m.izin_ac(isim, params.get("gun", 1))
                if not sonuc.get("basarili"):
                    return self.basarisiz_sonuc(sonuc.get("hata", "izin açılamadı."))
                return self.basarili_sonuc(f"{sonuc['isim']} için {sonuc['gun']} gün tarama izni açıldı.")
            if aksiyon == "misafir_izin_kapat":
                sonuc = m.izin_kapat(isim)
                if not sonuc.get("basarili"):
                    return self.basarisiz_sonuc(sonuc.get("hata", "izin kapatılamadı."))
                return self.basarili_sonuc(f"{sonuc['isim']} için izin kapatıldı.")
            sonuc = m.sil(isim)
            if not sonuc.get("basarili"):
                return self.basarisiz_sonuc(sonuc.get("hata", "silinemedi."))
            return self.basarili_sonuc(f"{sonuc['isim']} misafir listesinden silindi.")

        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        return True

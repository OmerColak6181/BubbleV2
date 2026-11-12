"""
yetenekler/mail/yetenek.py

arayuz/mail_izleyici.py'deki periyodik IMAP denetleyicisini sohbetten yönetmek:
elle kontrol, okunmamışları listeleme, okundu işaretleme, bir göndericiden gelen
mailler için bildirimi kapatma/açma. guvenlik/gozlem yeteneklerindeki
izleyici_baglan() deseniyle AYNI mantık - bubble_baslat.py izleyiciyi kurduktan sonra
izleyici_baglan() ile burayı bağlar.

Gerçek IMAP işi ve mail durumu burada YOK - izleyicide / hologram_sunucu.py'de.
"Okundu" sadece Bubble'ın kendi kaydıdır, posta kutusuna dokunulmaz.
"""

from yetenekler.temel_yetenek import TemelYetenek


class MailYetenegi(TemelYetenek):

    def __init__(self):
        self.izleyici = None

    def izleyici_baglan(self, izleyici) -> None:
        self.izleyici = izleyici

    def manifest(self) -> dict:
        return {
            "isim": "mail",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {"ad": "simdi_kontrol_et", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "okunmamislari_listele", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {
                    "ad": "okundu_isaretle",
                    "parametreler": {"eslesme": "str (göndericinin adı/adresi ya da konudan bir parça)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "hepsini_okundu_isaretle", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {
                    "ad": "gondericiyi_sustur",
                    "parametreler": {"gonderen": "str (opsiyonel: ad ya da adres; boşsa en son hatırlatılan mailin göndericisi)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "susturmayi_kaldir",
                    "parametreler": {"gonderen": "str (ad/adres parçası ya da 'hepsi')"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "susturulanlari_listele", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {
                    "ad": "holograma_koy",
                    "parametreler": {
                        "eslesme": "str (opsiyonel: göndericinin adı ya da konudan bir parça; boşsa 'şu mail' = en son açılan)",
                        "renk": "str (opsiyonel: kırmızı, mavi, yeşil, sarı, turuncu, pembe, mor, beyaz, turkuaz ya da #rrggbb; varsayılan kırmızı)",
                    },
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "hologramdan_kaldir",
                    "parametreler": {"eslesme": "str (ad/konu parçası ya da 'hepsi')"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "parcacik_rengi",
                    "parametreler": {"eslesme": "str (hologramdaki mailin ad/konu parçası)", "renk": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "hologramdakileri_listele", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "izlemeyi_ac", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "izlemeyi_kapat", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
            ],
            "hizli_kaliplar": [
                {"kalip": ["maillerime bak", "mail kontrol et", "mailime bak",
                           "yeni mail var mı", "önemli mail var mı"],
                 "aksiyon": "simdi_kontrol_et", "param": {}},
                {"kalip": ["okunmamış maillerim", "okunmamış mailler", "okunmamış mail var mı"],
                 "aksiyon": "okunmamislari_listele", "param": {}},
                {"kalip": ["mail izlemeyi kapat", "mailleri izleme",
                           "mail kontrolünü kapat"],
                 "aksiyon": "izlemeyi_kapat", "param": {}},
                {"kalip": ["mail izlemeyi aç", "mailleri izle",
                           "mail kontrolünü aç"],
                 "aksiyon": "izlemeyi_ac", "param": {}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if self.izleyici is None:
            return self.basarisiz_sonuc("mail izleyicisi henüz başlatılmadı.")
        try:
            if aksiyon == "simdi_kontrol_et":
                return self.basarili_sonuc(self.izleyici.simdi_kontrol_et())
            if aksiyon == "okunmamislari_listele":
                return self.basarili_sonuc(self.izleyici.okunmamislari_listele())
            if aksiyon == "okundu_isaretle":
                return self.basarili_sonuc(self.izleyici.okundu_isaretle(params.get("eslesme", "")))
            if aksiyon == "hepsini_okundu_isaretle":
                return self.basarili_sonuc(self.izleyici.hepsini_okundu_isaretle())
            if aksiyon == "gondericiyi_sustur":
                return self.basarili_sonuc(self.izleyici.gondericiyi_sustur(params.get("gonderen", "")))
            if aksiyon == "susturmayi_kaldir":
                return self.basarili_sonuc(self.izleyici.susturmayi_kaldir(params.get("gonderen", "")))
            if aksiyon == "susturulanlari_listele":
                return self.basarili_sonuc(self.izleyici.susturulanlari_listele())
            if aksiyon == "holograma_koy":
                return self.basarili_sonuc(self.izleyici.holograma_koy(params.get("eslesme", ""), params.get("renk", "")))
            if aksiyon == "hologramdan_kaldir":
                return self.basarili_sonuc(self.izleyici.hologramdan_kaldir(params.get("eslesme", "")))
            if aksiyon == "parcacik_rengi":
                return self.basarili_sonuc(self.izleyici.parcacik_rengi(params.get("eslesme", ""), params.get("renk", "")))
            if aksiyon == "hologramdakileri_listele":
                return self.basarili_sonuc(self.izleyici.hologramdakileri_listele())
            if aksiyon == "izlemeyi_ac":
                self.izleyici.izlemeyi_ac()
                return self.basarili_sonuc("Tamam, maillerine göz kulak oluyorum.")
            if aksiyon == "izlemeyi_kapat":
                self.izleyici.izlemeyi_kapat()
                return self.basarili_sonuc("Tamam, mail kontrolünü durdurdum.")
        except Exception as hata:
            return self.basarisiz_sonuc(f"mail işlemi başarısız: {hata}")

        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        return True

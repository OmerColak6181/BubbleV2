"""
yetenekler/notlar/yetenek.py

Not alma ve hatırlatıcılar. Gerçek iş (Obsidian dosyaları, zamanlayıcı, bildirim)
arayuz/not_yoneticisi.py'de - bubble_baslat.py yöneticiyi kurduktan sonra
yonetici_baglan() ile burayı bağlar (mail/guvenlik yetenekleriyle aynı desen).
Her not Obsidian vault'unda <vault>/Bubble/ altında AYRI bir .md dosyasıdır.
"""

from yetenekler.temel_yetenek import TemelYetenek

_ZAMAN = ("str (opsiyonel; kullanıcının söylediği zaman ifadesi AYNEN, örn. 'yarın 18:00', "
          "'2 saat sonra', 'pazartesi 09.00', '10 ekim 14:00')")


class NotlarYetenegi(TemelYetenek):

    def __init__(self):
        self.yonetici = None

    def yonetici_baglan(self, yonetici) -> None:
        self.yonetici = yonetici

    def manifest(self) -> dict:
        return {
            "isim": "notlar",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "not_ekle",
                    "parametreler": {"metin": "str (notun içeriği)", "zaman": _ZAMAN,
                                     "baslik": "str (opsiyonel; boşsa içerikten üretilir)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "hatirlatici_ekle",
                    "parametreler": {"metin": "str (ne hatırlatılacak)", "zaman": _ZAMAN},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "notlari_listele",
                    "parametreler": {"filtre": "str (opsiyonel: boş = açık notlar, 'hatırlatıcılar', 'bugün', 'tamamlanan' ya da aranacak kelime)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "not_ara", "parametreler": {"kelime": "str"}, "cikti_tipi": "metin", "riskli": False},
                {
                    "ad": "not_oku",
                    "parametreler": {"eslesme": "str (başlıktan/içerikten bir parça; boş = son not)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "not_tamamla",
                    "parametreler": {"eslesme": "str (başlıktan/içerikten bir parça; boş = son hatırlatılan)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "hatirlatmayi_ertele",
                    "parametreler": {"eslesme": "str (opsiyonel; boş = son hatırlatılan)",
                                     "zaman": "str (opsiyonel; boşsa 10 dakika; örn. '30 dakika sonra', 'yarın 09:00')"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "not_sil",
                    "parametreler": {"eslesme": "str (başlıktan/içerikten bir parça)"},
                    "cikti_tipi": "metin",
                    "riskli": True,
                },
            ],
            "hizli_kaliplar": [
                {"kalip": ["notlarım", "notlarımı göster", "notlarımı listele"],
                 "aksiyon": "notlari_listele", "param": {}},
                {"kalip": ["hatırlatıcılarım", "hatırlatıcıları göster", "hatırlatmalarım"],
                 "aksiyon": "notlari_listele", "param": {"filtre": "hatırlatıcılar"}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if self.yonetici is None:
            return self.basarisiz_sonuc("not yöneticisi henüz başlatılmadı.")
        p = {k: (v if v is not None else "") for k, v in (params or {}).items()}
        try:
            if aksiyon == "not_ekle":
                return self.basarili_sonuc(self.yonetici.ekle(p.get("metin", ""), p.get("zaman", ""), p.get("baslik", "")))
            if aksiyon == "hatirlatici_ekle":
                return self.basarili_sonuc(self.yonetici.ekle(p.get("metin", ""), p.get("zaman", ""), "", hatirlatici=True))
            if aksiyon == "notlari_listele":
                return self.basarili_sonuc(self.yonetici.listele(p.get("filtre", "")))
            if aksiyon == "not_ara":
                return self.basarili_sonuc(self.yonetici.ara(p.get("kelime", "")))
            if aksiyon == "not_oku":
                return self.basarili_sonuc(self.yonetici.oku(p.get("eslesme", "")))
            if aksiyon == "not_tamamla":
                return self.basarili_sonuc(self.yonetici.tamamla(p.get("eslesme", "")))
            if aksiyon == "hatirlatmayi_ertele":
                return self.basarili_sonuc(self.yonetici.ertele(p.get("eslesme", ""), p.get("zaman", "")))
            if aksiyon == "not_sil":
                return self.basarili_sonuc(self.yonetici.sil(p.get("eslesme", "")))
        except Exception as hata:
            return self.basarisiz_sonuc(f"not işlemi başarısız: {hata}")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        return True

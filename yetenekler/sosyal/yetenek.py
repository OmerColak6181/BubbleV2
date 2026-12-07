"""
yetenekler/sosyal/yetenek.py

Bubble'ın Instagram hesabı: içerik üretimi, taslak, onay kuyruğu, kurallar.
Sadece sahibe açık: ortam değişkeni BUBBLE_SOSYAL=1 yoksa yetenek pasif kalır.
Gerçek iş arayuz/sosyal_yonetici.py'de - bubble_baslat.py yonetici_baglan() ile bağlar.
"""

import os

from yetenekler.temel_yetenek import TemelYetenek

_TUR = "str (resim oylaması | güncel olay | güncelleme | yetenek | tarih | diğer)"
_ESLESME = "str (opsiyonel; #kod ya da konudan bir parça; boş = son taslak)"


class SosyalYetenek(TemelYetenek):

    def __init__(self):
        self.yonetici = None

    def yonetici_baglan(self, yonetici) -> None:
        self.yonetici = yonetici

    def aktif_mi(self) -> bool:
        return os.environ.get("BUBBLE_SOSYAL") == "1" and self.yonetici is not None

    def manifest(self) -> dict:
        return {
            "isim": "sosyal",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "taslak_hazirla",
                    "parametreler": {"tur": _TUR, "konu": "str",
                                     "guncelleme": "bool (opsiyonel; önceki paylaşımın güncellemesiyse true)",
                                     "sayfa": "int (opsiyonel; kullanıcı 'N sayfalık' dediyse N)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "bekleyenleri_goster", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "taslagi_oku", "parametreler": {"eslesme": _ESLESME}, "cikti_tipi": "metin", "riskli": False},
                {
                    "ad": "taslagi_yeniden_yaz",
                    "parametreler": {"eslesme": _ESLESME, "istek": "str (örn. 'daha kısa yap', 'daha esprili olsun')"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {"ad": "resmi_ac", "parametreler": {"eslesme": _ESLESME}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "resmi_yenile", "parametreler": {"eslesme": _ESLESME}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "paylasimi_onayla", "parametreler": {"eslesme": _ESLESME}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "paylasimi_reddet", "parametreler": {"eslesme": _ESLESME}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "paylasim_durumu", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {
                    "ad": "onay_modunu_ayarla",
                    "parametreler": {"mod": "str (onaysız | zorunlu)"},
                    "cikti_tipi": "metin",
                    "riskli": False,   # onaysız'a geçiş riskli_mi_dinamik ile onay ister
                },
            ],
            "hizli_kaliplar": [
                {"kalip": ["paylaşım kuyruğu", "bekleyen paylaşımlar", "paylaşımları göster", "sırayı göster", "paylaşım sırası"],
                 "aksiyon": "bekleyenleri_goster", "param": {}},
                {"kalip": ["paylaşım durumu", "bu hafta kaç paylaşım"],
                 "aksiyon": "paylasim_durumu", "param": {}},
                {"kalip": ["resmi aç", "resmi göster", "paylaşım resmini aç"],
                 "aksiyon": "resmi_ac", "param": {}},
                {"kalip": ["taslağı oku", "son taslağı oku", "taslağı göster", "taslak oku", "taslagi oku", "taslak göster", "son taslak"],
                 "aksiyon": "taslagi_oku", "param": {}},
            ],
        }

    def riskli_mi_dinamik(self, aksiyon: str, params: dict):
        if aksiyon == "onay_modunu_ayarla":
            mod = str((params or {}).get("mod", "")).lower()
            return "onaysız" in mod or "onaysiz" in mod or "otomatik" in mod
        return None

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if self.yonetici is None:
            return self.basarisiz_sonuc("sosyal yönetici henüz başlatılmadı.")
        p = {k: (v if v is not None else "") for k, v in (params or {}).items()}
        y = self.yonetici
        try:
            if aksiyon == "taslak_hazirla":
                return self.basarili_sonuc(y.hazirla(p.get("tur", ""), p.get("konu", ""), p.get("kullanici_metni", ""),
                                                      p.get("resim", ""), bool(p.get("guncelleme", False)),
                                                      p.get("bilgi", ""), p.get("sayfa", 0)))
            if aksiyon == "bekleyenleri_goster":
                return self.basarili_sonuc(y.bekleyenler())
            if aksiyon == "taslagi_oku":
                return self.basarili_sonuc(y.oku(p.get("eslesme", "")))
            if aksiyon == "taslagi_yeniden_yaz":
                return self.basarili_sonuc(y.yeniden_yaz(p.get("eslesme", ""), p.get("istek", "")))
            if aksiyon == "resmi_ac":
                return self.basarili_sonuc(y.resmi_ac(p.get("eslesme", "")))
            if aksiyon == "resmi_yenile":
                return self.basarili_sonuc(y.resmi_yenile(p.get("eslesme", "")))
            if aksiyon == "paylasimi_onayla":
                return self.basarili_sonuc(y.onayla(p.get("eslesme", "")))
            if aksiyon == "paylasimi_reddet":
                return self.basarili_sonuc(y.reddet(p.get("eslesme", "")))
            if aksiyon == "paylasim_durumu":
                return self.basarili_sonuc(y.durum())
            if aksiyon == "onay_modunu_ayarla":
                return self.basarili_sonuc(y.onay_modu_ayarla(p.get("mod", "")))
        except Exception as hata:
            return self.basarisiz_sonuc(f"sosyal işlem başarısız: {hata}")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

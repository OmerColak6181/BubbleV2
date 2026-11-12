"""
yetenekler/hafiza/yetenek.py

Kullanıcının "bunu hatırla / unut / ne hatırlıyorsun" komutları. Gerçek iş
cekirdek/hafiza.py'de; bubble_baslat.py hafıza nesnesini hafiza_baglan() ile bağlar
(notlar/mail yetenekleriyle aynı desen).

Sohbetin kendisini hatırlamak (ne dedin, yani?) bu yeteneğin işi DEĞİL: onu sohbet
yeteneği, PaylasimliYurutucu'nun tuttuğu konuşma günlüğüyle yapar.
"""

import time

from yetenekler.temel_yetenek import TemelYetenek


class HafizaYetenegi(TemelYetenek):

    def __init__(self):
        self.hafiza = None

    def hafiza_baglan(self, hafiza) -> None:
        self.hafiza = hafiza

    def manifest(self) -> dict:
        return {
            "isim": "hafiza",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "hatirla",
                    "parametreler": {"metin": "str (hatırlanacak bilgi, kullanıcının söylediği gibi; "
                                              "örn. 'Ahmet benim kuzenim', 'sabah 8'de kalkarım'). "
                                              "'bunu hatırla', 'aklında tut', 'unutma' denince kullan."},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "unut",
                    "parametreler": {"eslesme": "str (unutulacak anıdan bir parça)",
                                     "hepsi": "str (opsiyonel; 'evet' = eşleşen hepsini sil)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "hatirlananlari_listele",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "konusmada_ara",
                    "parametreler": {"kelime": "str (eski konuşmalarda geçen konu/kelime; "
                                               "örn. 'dün X hakkında ne konuşmuştuk')"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                {"kalip": ["ne hatırlıyorsun", "neler hatırlıyorsun", "hafızanı göster",
                           "hafızanda ne var", "beni ne kadar tanıyorsun"],
                 "aksiyon": "hatirlananlari_listele", "param": {}},
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if self.hafiza is None:
            return self.basarisiz_sonuc("hafıza henüz başlatılmadı.")
        p = {k: (v if v is not None else "") for k, v in (params or {}).items()}
        try:
            if aksiyon == "hatirla":
                ok, mesaj = self.hafiza.hatirla(p.get("metin", ""))
                return self.basarili_sonuc(mesaj) if ok else self.basarisiz_sonuc(mesaj)
            if aksiyon == "unut":
                hepsi = str(p.get("hepsi", "")).strip().lower() in ("evet", "true", "hepsi", "1")
                _, mesaj = self.hafiza.unut(p.get("eslesme", ""), hepsi=hepsi)
                return self.basarili_sonuc(mesaj)
            if aksiyon == "hatirlananlari_listele":
                anilar = self.hafiza.listele()
                if not anilar:
                    return self.basarili_sonuc("Henüz özel olarak hatırlamamı istediğin bir şey yok. "
                                               "'Bunu hatırla: ...' diyebilirsin.")
                return self.basarili_sonuc("Hatırladıklarım:\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(anilar, 1)))
            if aksiyon == "konusmada_ara":
                bulunan = self.hafiza.konusmada_ara(p.get("kelime", ""), adet=6)
                if not bulunan:
                    return self.basarili_sonuc("Bu konuda eski konuşmalarımızda bir şey bulamadım.")
                satirlar = [f"[{time.strftime('%d.%m %H:%M', time.localtime(z))}] "
                            f"{'Sen' if r == 'kullanici' else 'Ben'}: {m[:200]}"
                            for z, r, m in sorted(bulunan)]
                return self.basarili_sonuc("\n".join(satirlar))
        except Exception as hata:
            return self.basarisiz_sonuc(f"hafıza işlemi başarısız: {hata}")
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        return True

"""
temel_yetenek.py

Her yetenek (skill) bu sınıftan miras alır. Çekirdek, bir yeteneği bu
sözleşme üzerinden çağırır ve yeteneğin içinde ne olduğunu bilmez.

Zorunlu metodlar : manifest(), calistir()
Opsiyonel metodlar: aktif_mi(), baslat()
"""

from abc import ABC, abstractmethod
from typing import Any


class TemelYetenek(ABC):
    """Tüm yeteneklerin uyacağı ortak arayüz."""

    # ------------------------------------------------------------------
    # ZORUNLU METODLAR
    # ------------------------------------------------------------------

    @abstractmethod
    def manifest(self) -> dict:
        """
        Yeteneğin kimlik kartını döner. Skill Registry açılışta bunu
        okur, Planlayıcı (LLM) bunu prompt içine koyar.

        Beklenen format:
        {
            "isim": "arastirma",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "ara",
                    "parametreler": {"sorgu": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                ...
            ],
            "hizli_kaliplar": [
                # fast-path: LLM'e hiç gitmeden direkt eşleşen komutlar
                {"kalip": ["sunucuyu başlat"], "aksiyon": "baslat", "param": {}},
            ],
        }
        """
        raise NotImplementedError

    @abstractmethod
    def calistir(self, aksiyon: str, params: dict) -> dict:
        """
        Tek giriş noktası. Yürütücü (Executor) bir plan adımını
        çalıştırmak istediğinde bunu çağırır.

        Dönüş formatı HER ZAMAN şu şekilde olmalı:
        {
            "basarili": bool,
            "cikti": Any,          # basarisizsa None olabilir
            "hata": str | None,    # basariliysa None
        }

        NOT: Bu metod içinde beklenmedik bir istisna fırlatılırsa
        Executor onu yakalayıp aynı formata çevirir - ama yetenek
        kendi hatalarını burada yakalayıp anlamlı bir "hata" mesajı
        dönmesi tercih edilir.
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # OPSİYONEL METODLAR (varsayılan davranış burada tanımlı)
    # ------------------------------------------------------------------

    def aktif_mi(self) -> bool:
        """
        Bu yetenek şu an kullanılabilir mi? (örn. internet var mı)
        Varsayılan: her zaman aktif. Gerekirse override edilir.
        """
        return True

    def baslat(self) -> None:
        """
        Sadece manifest()'te otomatik_baslat=True olan yetenekler için
        anlamlıdır. Registry, tarama bittikten sonra bunu çağırır.
        Varsayılan: hiçbir şey yapmaz.

        Burada hata fırlatılırsa Registry bunu yakalar, yeteneği
        "pasif" işaretler, çekirdek açılışını ENGELLEMEZ.
        """
        pass

    def riskli_mi_dinamik(self, aksiyon: str, params: dict) -> bool | None:
        """
        Bazı aksiyonların riskli olup olmadığı SABİT değildir, parametreye
        göre değişir (örn. "kabuk_komutu" aksiyonunda "ls" risksiz ama
        "rm -rf" riskli). Manifestteki statik riskli:true/false bunu
        ifade edemez.

        Bu metod override edilirse:
          - True dönerse  -> Yürütücü onay ister (manifest ne derse desin)
          - False dönerse -> bu çağrı için ekstra risk YOK demektir
          - None dönerse  -> "fikrim yok", Yürütücü manifest/plan değerine bakar

        Varsayılan: None (yani her yetenek dinamik değerlendirme yapmak
        zorunda değil, çoğu aksiyon için manifestteki statik değer yeterli).
        """
        return None

    # ------------------------------------------------------------------
    # YARDIMCI (miras alan sınıfların çağırabileceği ortak fonksiyon)
    # ------------------------------------------------------------------

    def basarili_sonuc(self, cikti: Any) -> dict:
        return {"basarili": True, "cikti": cikti, "hata": None}

    def basarisiz_sonuc(self, hata_mesaji: str) -> dict:
        return {"basarili": False, "cikti": None, "hata": hata_mesaji}

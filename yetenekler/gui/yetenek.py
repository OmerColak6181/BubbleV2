"""
yetenekler/gui/yetenek.py

Yürütücü, riskli bir adımda "gui" yeteneğine standart calistir() çağrısıyla
onay sorar (bkz. cekirdek/yurutucu.py:_onay_iste). Bu yetenek o çağrıyı
gerçek arayüze (arayuz/panel.py:GenisletilmisPanel) bir "köprü" üzerinden
iletir - çekirdek PyQt6'yı hiç bilmez, sadece bu sözleşmeyi bilir.

Köprü akışı:
  1. bubble_baslat.py, Qt panel'i kurar (panel.onay_koprusu, OnayKoprusuArayuzu'nü
     uygular - bkz. arayuz/panel.py:OnayKoprusu).
  2. bubble_baslat.py, gui_yetenegi.koprusu_baglan(panel.onay_koprusu) çağırır.
  3. Yürütücü riskli bir adımda gui.calistir("onay_sor", {...}) çağırınca,
     bu sınıf koprusu.sor(mesaj) çağırır - bu senkron bir çağrıdır ve worker
     thread'i kullanıcı cevaplayana kadar bekletir (bkz. arayuz/panel.py).

Köprü henüz bağlanmadıysa (örn. konsol/test modu, gui çalışmıyor):
  Onay isteği GÜVENLİK GEREĞİ otomatik reddedilir - onaysız hiçbir riskli
  işlem asla geçmez. Bu, test_cekirdek.py'de gördüğümüz davranışın aynısı.
"""

from yetenekler.temel_yetenek import TemelYetenek


class OnayKoprusuArayuzu:
    """
    Panel tarafındaki köprünün uyması gereken sözleşme. Bilinçli olarak
    abc.ABC KULLANILMIYOR - PyQt6'nın QObject'i ile çoklu miras alan
    sınıflarda (bkz. arayuz/panel.py:OnayKoprusu) ABCMeta ile QObject'in
    metaclass'ı çakışabiliyor. Basit bir duck-typing sözleşmesi yeterli.
    """

    def sor(self, mesaj: str) -> bool:
        raise NotImplementedError


class GuiYetenegi(TemelYetenek):

    def __init__(self):
        self._koprusu: OnayKoprusuArayuzu | None = None

    def manifest(self) -> dict:
        return {
            "isim": "gui",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "onay_sor",
                    "parametreler": {"mesaj": "str"},
                    "cikti_tipi": "onay(bool)",
                    "riskli": False,  # onay SORMANIN kendisi riskli değil
                },
            ],
            "hizli_kaliplar": [],
        }

    def koprusu_baglan(self, koprusu: OnayKoprusuArayuzu) -> None:
        """bubble_baslat.py, Qt panel'i kurduktan SONRA bunu çağırır."""
        self._koprusu = koprusu

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon != "onay_sor":
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

        if self._koprusu is None:
            return self.basarisiz_sonuc(
                "gui köprüsü henüz bağlı değil (konsol/test modu) - "
                "güvenlik gereği onay otomatik reddedildi."
            )

        mesaj = params.get("mesaj") or "Bu adımı çalıştırmamı onaylıyor musun?"
        onay = self._koprusu.sor(mesaj)
        return self.basarili_sonuc({"onay": bool(onay)})

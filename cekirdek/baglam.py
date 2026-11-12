"""
baglam.py

Kısa vadeli durumu tutar. Yetenekler buna DOĞRUDAN erişmez - sadece
çekirdek (Executor/Planlayıcı) üzerinden, ihtiyaç duydukları kadarını alır.
Bu izolasyon, yeteneklerin birbirinden habersiz kalmasını sağlar.
"""

from collections import deque
from datetime import datetime


class BaglamYoneticisi:
    def __init__(self, gecmis_limiti: int = 20):
        self.sohbet_gecmisi: deque = deque(maxlen=gecmis_limiti)
        self.aktif_plan: list[dict] | None = None
        self.onay_bekleyen_adim: dict | None = None
        self.degisken_tablosu: dict = {}

    # ------------------------------------------------------------------
    # Sohbet geçmişi

    def mesaj_ekle(self, rol: str, icerik: str) -> None:
        """rol: 'kullanici' veya 'asistan'"""
        self.sohbet_gecmisi.append({
            "rol": rol,
            "icerik": icerik,
            "zaman": datetime.now().isoformat(timespec="seconds"),
        })

    def son_mesajlar(self, adet: int = 5) -> list[dict]:
        return list(self.sohbet_gecmisi)[-adet:]

    # ------------------------------------------------------------------
    # Aktif plan / yürütme durumu

    def plan_baslat(self, plan: list[dict]) -> None:
        self.aktif_plan = plan
        self.degisken_tablosu = {}

    def plan_bitir(self) -> None:
        self.aktif_plan = None
        self.degisken_tablosu = {}
        self.onay_bekleyen_adim = None

    def adim_sonucu_kaydet(self, adim_id: int, sonuc) -> None:
        self.degisken_tablosu[f"adim_{adim_id}.cikti"] = sonuc

    # ------------------------------------------------------------------
    # Riskli adım onayı

    def onay_iste(self, adim: dict) -> None:
        self.onay_bekleyen_adim = adim

    def onay_temizle(self) -> None:
        self.onay_bekleyen_adim = None

    def onay_bekliyor_mu(self) -> bool:
        return self.onay_bekleyen_adim is not None

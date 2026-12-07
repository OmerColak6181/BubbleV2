"""
cekirdek/sorun_is.py

Sorun çözücünün "iş dosyası". Her sorun ~/bubble/sorunlar/<id>.json olarak saklanır; her adımdan sonra
diske yazılır, böylece limit beklemesi/çökme/yeniden başlatma sonrası kaldığı yerden devam edilir.
"Ne yaptım, neredeyim, ne yapmalıyım" bilgisini yapay zekâ değil bu dosya tutar.

Alanlar:
  id, olusturma, durum   : calisiyor | limit_bekliyor | ek_bilgi_bekliyor | bitti | iptal | hata | yarim
  asama                  : şu anki aşama adı
  girdi                  : {metin, resimler[], ek_bilgi[]}
  adimlar                : aşama içi tamamlanan adımların çıktıları (yeniden yapılmaz)
  asama_gecmisi          : biten aşamalar
  sonuc_metni            : kullanıcıya gösterilecek son özet
  bekleme                : {sebep, bitis}  (limit beklerken)
  kayit                  : zaman damgalı olay günlüğü (neyin denendiği/işe yaramadığı burada kalır, silme kullanıcıya ait)
"""

import json
import os
import threading
import time
import uuid
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
DIZIN = KOK / "sorunlar"


class IsDeposu:
    def __init__(self, dizin: Path = DIZIN):
        self.dizin = dizin
        self.dizin.mkdir(parents=True, exist_ok=True)
        self._kilit = threading.RLock()

    def yeni(self, metin: str, resimler: list, ilk_asama: str) -> dict:
        is_ = {"id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4],
               "olusturma": time.strftime("%Y-%m-%d %H:%M:%S"),
               "durum": "calisiyor", "asama": ilk_asama,
               "girdi": {"metin": metin, "resimler": list(resimler), "ek_bilgi": []},
               "adimlar": {}, "asama_gecmisi": [], "sonuc_metni": "", "bekleme": None, "kayit": []}
        self.olay(is_, "İş açıldı")
        return is_

    def kaydet(self, is_: dict) -> None:
        with self._kilit:
            yol = self.dizin / f"{is_['id']}.json"
            gecici = yol.with_suffix(".tmp")
            gecici.write_text(json.dumps(is_, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(gecici, yol)

    def olay(self, is_: dict, metin: str) -> None:
        is_["kayit"].append({"zaman": time.strftime("%H:%M:%S"), "olay": metin[:300]})
        self.kaydet(is_)

    def yukle(self, is_id: str):
        try:
            return json.loads((self.dizin / f"{is_id}.json").read_text(encoding="utf-8"))
        except Exception:
            return None

    def listele(self) -> list:
        sonuc = []
        for yol in sorted(self.dizin.glob("*.json")):
            try:
                sonuc.append(json.loads(yol.read_text(encoding="utf-8")))
            except Exception:
                continue
        return sonuc

    def sonuncu(self):
        liste = self.listele()
        return liste[-1] if liste else None

    def bitenleri_sil(self) -> int:
        n = 0
        with self._kilit:
            for is_ in self.listele():
                if is_.get("durum") in ("bitti", "iptal", "hata"):
                    try:
                        (self.dizin / f"{is_['id']}.json").unlink()
                        n += 1
                    except OSError:
                        pass
        return n

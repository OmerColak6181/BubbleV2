"""
yetenek_kayit.py

Açılışta yetenekler/ klasörünü tek seferde tarar:
  1. Her alt klasördeki yetenek.py'yi dinamik olarak yükler.
  2. TemelYetenek'ten miras alan sınıfı bulup örnekler, manifest()'ini okur.
  3. Bir yetenek bozuksa (import hatası, eksik metod) diğerlerini etkilemeden atlar.
  4. Tüm yetenekler kaydedildikten SONRA, otomatik_baslat=True olanların
     baslat() metodunu çağırır.
  5. Tüm manifestlerdeki hizli_kaliplar'ı tek bir lookup tablosunda birleştirir;
     çakışma varsa ilk kaydedileni tutar, ikincisini fast-path'ten çıkarır.
"""

import importlib.util
import inspect
import logging
from pathlib import Path

from cekirdek import ayarlar_deposu
from yetenekler.temel_yetenek import TemelYetenek

logger = logging.getLogger("cekirdek.yetenek_kayit")


class YetenekKayit:
    def __init__(self, yetenekler_klasoru: str = "yetenekler"):
        self.yetenekler_klasoru = Path(yetenekler_klasoru)
        self.kayitli: dict[str, dict] = {}   # isim -> {"ornek":..., "manifest":..., "durum": "aktif"/"pasif"}
        self.hizli_tablo: dict[str, dict] = {}  # kalip_metni -> {"yetenek":..., "aksiyon":..., "param":...}

    # ------------------------------------------------------------------

    def tara_ve_yukle(self) -> None:
        """Klasörü tek seferde tarar, geçerli yetenekleri kaydeder."""
        if not self.yetenekler_klasoru.exists():
            logger.error("Yetenekler klasörü bulunamadı: %s", self.yetenekler_klasoru)
            return

        for alt_klasor in sorted(self.yetenekler_klasoru.iterdir()):
            if not alt_klasor.is_dir():
                continue

            yetenek_dosyasi = alt_klasor / "yetenek.py"
            if not yetenek_dosyasi.exists():
                continue  # bu klasörde yetenek.py yok, atla

            try:
                sinif = self._modulden_sinif_bul(yetenek_dosyasi, alt_klasor.name)
                if sinif is None:
                    logger.warning("%s içinde TemelYetenek alt sınıfı bulunamadı, atlanıyor", alt_klasor.name)
                    continue

                ornek = sinif()
                manifest = ornek.manifest()
                isim = manifest["isim"]

                self.kayitli[isim] = {
                    "ornek": ornek,
                    "manifest": manifest,
                    "durum": "aktif",
                }
                logger.info("Yetenek yüklendi: %s", isim)

                self._hizli_kaliplari_ekle(isim, manifest)

            except Exception as hata:
                logger.error("%s yüklenirken hata: %s", alt_klasor.name, hata)
                continue  # diğer yetenekler etkilenmesin

    def _modulden_sinif_bul(self, dosya_yolu: Path, modul_adi: str):
        spec = importlib.util.spec_from_file_location(f"yetenekler.{modul_adi}.yetenek", dosya_yolu)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)

        for _, uye in inspect.getmembers(modul, inspect.isclass):
            if issubclass(uye, TemelYetenek) and uye is not TemelYetenek:
                return uye
        return None

    def _hizli_kaliplari_ekle(self, isim: str, manifest: dict) -> None:
        for kalip_tanimi in manifest.get("hizli_kaliplar", []):
            for kalip_metni in kalip_tanimi["kalip"]:
                anahtar = kalip_metni.strip().lower()
                if anahtar in self.hizli_tablo:
                    logger.warning(
                        "Fast-path çakışması: '%s' zaten %s tarafından kullanılıyor, "
                        "%s için bu kalıp devre dışı bırakıldı (LLM planlayıcıya düşecek)",
                        anahtar, self.hizli_tablo[anahtar]["yetenek"], isim,
                    )
                    continue
                self.hizli_tablo[anahtar] = {
                    "yetenek": isim,
                    "aksiyon": kalip_tanimi["aksiyon"],
                    "param": kalip_tanimi.get("param", {}),
                }

    # ------------------------------------------------------------------

    def otomatik_baslatlari_calistir(self) -> None:
        """tara_ve_yukle() bittikten SONRA çağrılmalı."""
        for isim, kayit in self.kayitli.items():
            if not kayit["manifest"].get("otomatik_baslat", False):
                continue
            if not ayarlar_deposu.arka_plan_acik_mi(f"yetenek:{isim}", True):
                logger.info("%s otomatik başlatma kapalı (ayarlardan), atlandı", isim)
                continue
            try:
                kayit["ornek"].baslat()
                logger.info("%s otomatik başlatıldı", isim)
            except Exception as hata:
                logger.error("%s başlatılamadı: %s", isim, hata)
                kayit["durum"] = "pasif"

    def otomatik_olanlar(self) -> list[str]:
        """Açılışta kendiliğinden başlayan yeteneklerin isimleri (tepsi menüsü için)."""
        return [i for i, k in self.kayitli.items() if k["manifest"].get("otomatik_baslat", False)]

    def baslat_yetenek(self, isim: str) -> bool:
        kayit = self.kayitli.get(isim)
        if not kayit:
            return False
        try:
            kayit["ornek"].baslat()
            kayit["durum"] = "aktif"
            return True
        except Exception as hata:
            logger.error("%s başlatılamadı: %s", isim, hata)
            return False

    def durdur_yetenek(self, isim: str) -> bool:
        """Yetenekte durdur() varsa çağırır; yoksa False (ayar sonraki açılışta geçerli olur)."""
        kayit = self.kayitli.get(isim)
        durdur = getattr(kayit["ornek"], "durdur", None) if kayit else None
        if not callable(durdur):
            return False
        try:
            durdur()
            return True
        except Exception as hata:
            logger.error("%s durdurulamadı: %s", isim, hata)
            return False

    # ------------------------------------------------------------------
    # Executor ve Planlayıcı'nın kullanacağı sorgu metodları

    def aktif_yetenekler(self) -> dict[str, dict]:
        """aktif_mi() True dönen ve durumu 'aktif' olan yetenekleri döner."""
        return {
            isim: kayit for isim, kayit in self.kayitli.items()
            if kayit["durum"] == "aktif" and kayit["ornek"].aktif_mi()
        }

    def manifest_katalogu(self) -> list[dict]:
        """LLM planlayıcıya sistem promptunda verilecek manifest listesi."""
        return [kayit["manifest"] for kayit in self.aktif_yetenekler().values()]

    def fast_path_kontrol(self, mesaj: str) -> dict | None:
        """Mesaj, tanımlı bir hızlı kalıba tam eşleşiyor mu?"""
        anahtar = mesaj.strip().lower()
        return self.hizli_tablo.get(anahtar)

    def yetenegi_getir(self, isim: str):
        kayit = self.kayitli.get(isim)
        return kayit["ornek"] if kayit else None

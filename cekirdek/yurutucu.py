"""
yurutucu.py

Planlayıcı'nın ürettiği planı adım adım çalıştırır.

Temel prensip: bir adımın hatası TÜM zinciri durdurmaz, sadece ona
bağımlı olan (çıktısını {{adim_N.cikti}} ile kullanan) sonraki adımları
durdurur. Bağımsız adımlar çalışmaya devam eder.

Riskli adımlar (manifest'te riskli:true) çalıştırılmadan önce gui
yeteneğine "onay_sor" çağrısı yapılır - bu bile normal bir calistir()
çağrısıdır, çekirdek için özel bir "GUI'ye direkt sor" mekanizması yoktur.
"""

import logging
import re

from cekirdek import hata_log

logger = logging.getLogger("cekirdek.yurutucu")

PLACEHOLDER_DESENI = re.compile(r"\{\{(adim_\d+)\.cikti\}\}")
_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                       "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})


class Yurutucu:
    def __init__(self, yetenek_kayit, baglam):
        self.yetenek_kayit = yetenek_kayit
        self.baglam = baglam

    def plani_calistir(self, plan: list[dict]) -> dict:
        """
        Planı çalıştırır, özet sonucu döner:
        {
            "tamamlanan_adimlar": {adim_id: sonuc, ...},
            "basarisiz_adimlar": {adim_id: hata_mesaji, ...},
            "atlanan_adimlar": {adim_id: sebep, ...},
        }
        """
        self.baglam.plan_baslat(plan)

        basarisiz_adim_idler: set[int] = set()
        atlanan_adimlar: dict[int, str] = {}
        basarisiz_adimlar: dict[int, str] = {}
        tamamlanan_adimlar: dict[int, object] = {}

        for adim in plan:
            adim_id = adim["adim_id"]
            # Planlayıcı bazen "sosyal.taslak_hazirla" gibi birleşik yazar: yetenek ve aksiyona ayır
            yad = adim.get("yetenek")
            if isinstance(yad, str) and "." in yad and yad not in self.yetenek_kayit.kayitli:
                on, _, arka = yad.partition(".")
                if on in self.yetenek_kayit.kayitli:
                    adim["yetenek"] = on
                    ak = str(adim.get("aksiyon") or "")
                    if not ak or ak == yad:
                        adim["aksiyon"] = arka
                    elif ak.startswith(on + "."):
                        adim["aksiyon"] = ak[len(on) + 1:]
            # "not-sil", "Not Sil", "gecmisi cek" gibi yazımları manifestteki gerçek aksiyon adına çevir.
            # Risk kontrolünden ÖNCE yapılır: yoksa tireli yazım riskli aksiyonun onayını atlatabilirdi.
            adim["aksiyon"] = self._aksiyon_coz(adim.get("yetenek"), adim.get("aksiyon"))

            bagimliliklar = self._bagimliliklari_bul(adim.get("param", {}))
            kirik_bagimlilik = next((b for b in bagimliliklar if b in basarisiz_adim_idler), None)
            if kirik_bagimlilik is not None:
                sebep = f"bağımlı olduğu adım {kirik_bagimlilik} başarısız oldu"
                atlanan_adimlar[adim_id] = sebep
                basarisiz_adim_idler.add(adim_id)  # zinciri aşağı taşı
                logger.info("Adım %s atlandı: %s", adim_id, sebep)
                continue

            if self._riskli_mi(adim):
                onaylandi = self._onay_iste(adim)
                if not onaylandi:
                    sebep = "kullanıcı onaylamadı"
                    atlanan_adimlar[adim_id] = sebep
                    basarisiz_adim_idler.add(adim_id)
                    continue

            params = self._placeholderlari_coz(adim.get("param", {}))

            sonuc = self._adimi_calistir(adim["yetenek"], adim["aksiyon"], params)

            if sonuc["basarili"]:
                tamamlanan_adimlar[adim_id] = sonuc["cikti"]
                self.baglam.adim_sonucu_kaydet(adim_id, sonuc["cikti"])
                logger.info("Adım %s tamamlandı (%s.%s)", adim_id, adim["yetenek"], adim["aksiyon"])
            else:
                basarisiz_adimlar[adim_id] = sonuc["hata"]
                basarisiz_adim_idler.add(adim_id)
                logger.warning("Adım %s başarısız: %s", adim_id, sonuc["hata"])
                hata_log.kaydet("yurutucu", f"{adim['yetenek']}.{adim['aksiyon']} başarısız: {sonuc['hata']}")

        self.baglam.plan_bitir()

        return {
            "tamamlanan_adimlar": tamamlanan_adimlar,
            "basarisiz_adimlar": basarisiz_adimlar,
            "atlanan_adimlar": atlanan_adimlar,
        }

    # ------------------------------------------------------------------

    @staticmethod
    def _aksiyon_anahtari(ad) -> str:
        return re.sub(r"[\s\-.]+", "_", str(ad or "").translate(_FOLD).lower().strip())

    def _aksiyon_coz(self, yetenek_adi, aksiyon):
        """Aksiyon adı manifestte birebir yoksa, tire/boşluk/büyük harf/Türkçe karakter farkını
        yok sayarak TEK bir eşleşme varsa onu döner; yoksa adı olduğu gibi bırakır."""
        kayit = self.yetenek_kayit.kayitli.get(yetenek_adi)
        if not kayit or not aksiyon:
            return aksiyon
        adlar = [a.get("ad") for a in kayit["manifest"].get("aksiyonlar", [])]
        if aksiyon in adlar:
            return aksiyon
        anahtar = self._aksiyon_anahtari(aksiyon)
        eslesenler = [a for a in adlar if self._aksiyon_anahtari(a) == anahtar]
        return eslesenler[0] if len(eslesenler) == 1 else aksiyon

    def _riskli_mi(self, adim: dict) -> bool:
        """
        Bir adımın onay gerektirip gerektirmediğine üç kaynaktan bakılır,
        HERHANGİ BİRİ 'true' derse onay istenir (en güvenli/en katı olan kazanır):
          1. Plan adımının kendi "riskli" alanı (LLM ne yazdıysa)
          2. Yeteneğin manifestindeki statik riskli değeri (kaynak-doğrusu)
          3. Yeteneğin riskli_mi_dinamik() ile parametreye bakarak verdiği karar
             (örn. "rm -rf" riskli ama "ls" değil - manifest bunu bilemez)
        """
        if adim.get("riskli", False):
            return True

        kayit = self.yetenek_kayit.kayitli.get(adim.get("yetenek"))
        if not kayit:
            return False

        for aksiyon_tanimi in kayit["manifest"].get("aksiyonlar", []):
            if aksiyon_tanimi.get("ad") == adim.get("aksiyon"):
                if aksiyon_tanimi.get("riskli", False):
                    return True
                break

        dinamik_sonuc = kayit["ornek"].riskli_mi_dinamik(adim.get("aksiyon"), adim.get("param", {}))
        if dinamik_sonuc is True:
            return True

        return False

    def _adimi_calistir(self, yetenek_adi: str, aksiyon: str, params: dict) -> dict:
        yetenek = self.yetenek_kayit.yetenegi_getir(yetenek_adi)

        if yetenek is None:
            return {"basarili": False, "cikti": None, "hata": f"yetenek bulunamadı: {yetenek_adi}"}

        if not yetenek.aktif_mi():
            return {"basarili": False, "cikti": None, "hata": f"yetenek şu an pasif: {yetenek_adi}"}

        try:
            return yetenek.calistir(aksiyon, params)
        except Exception as hata:
            # yetenek kendi hatasını yakalamamış olabilir - burada çekirdek çökmesin
            hata_log.istisna(f"yurutucu:{yetenek_adi}.{aksiyon}", hata)
            return {"basarili": False, "cikti": None, "hata": f"beklenmedik hata: {hata}"}

    def _onay_iste(self, adim: dict) -> bool:
        """gui yeteneğine standart calistir() çağrısıyla onay sorar."""
        self.baglam.onay_iste(adim)

        mesaj = f"{adim['yetenek']}.{adim['aksiyon']} çalıştırılacak, onaylıyor musun?"
        sonuc = self._adimi_calistir("gui", "onay_sor", {"mesaj": mesaj})

        self.baglam.onay_temizle()

        if not sonuc["basarili"]:
            return False
        return bool(sonuc["cikti"].get("onay", False))

    # ------------------------------------------------------------------
    # Placeholder çözümleme ({{adim_N.cikti}} -> gerçek değer)

    def _bagimliliklari_bul(self, params: dict) -> set[int]:
        bulunanlar = set()
        for deger in params.values():
            if isinstance(deger, str):
                for eslesme in PLACEHOLDER_DESENI.finditer(deger):
                    adim_no = int(eslesme.group(1).split("_")[1])
                    bulunanlar.add(adim_no)
        return bulunanlar

    def _placeholderlari_coz(self, params: dict) -> dict:
        cozulmus = {}
        for anahtar, deger in params.items():
            if isinstance(deger, str) and PLACEHOLDER_DESENI.search(deger):
                def degistir(eslesme):
                    referans = f"{eslesme.group(1)}.cikti"
                    return str(self.baglam.degisken_tablosu.get(referans, ""))
                cozulmus[anahtar] = PLACEHOLDER_DESENI.sub(degistir, deger)
            else:
                cozulmus[anahtar] = deger
        return cozulmus

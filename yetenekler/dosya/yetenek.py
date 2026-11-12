"""
yetenekler/dosya/yetenek.py (dosya yeteneği - GERÇEK sürüm)

masaustu_pet.py monolitindeki workspace fonksiyonları (_ensure_workspace,
_safe_path, list_workspace, read_workspace_file, write_workspace_file,
append_note, delete_workspace_file) + vault_qa.py'nin RAG arama özelliği
buraya birleşik olarak taşındı.

Davranış birebir korunuyor, sadece TemelYetenek sözleşmesine uyacak
şekilde calistir(aksiyon, params) -> {"basarili", "cikti", "hata"} formatına
sarıldı. GUI/AI akışına özel hiçbir şey yok - bu yetenek tamamen bağımsız
çalışır, test edilebilir.
"""

import os
import re
import sys
from datetime import datetime
from pathlib import Path

from yetenekler.temel_yetenek import TemelYetenek

# vault_qa.py, proje kökünde duruyor (yetenekler/dosya/yetenek.py'den
# iki üst klasör). Dinamik yüklemede sys.path'e otomatik girmediği için
# elle ekliyoruz - orijinal masaustu_pet.py'deki HAS_VAULT_QA guard'ının
# aynısı burada da geçerli: vault_qa yoksa yetenek çökmez, sadece
# vault_ara/vault_yenile aksiyonları "hata" döner.
_PROJE_KOKU = Path(__file__).resolve().parents[2]
if str(_PROJE_KOKU) not in sys.path:
    sys.path.insert(0, str(_PROJE_KOKU))

try:
    from vault_qa import get_context_for_query, build_index
    HAS_VAULT_QA = True
except ImportError:
    HAS_VAULT_QA = False


class DosyaYetenegi(TemelYetenek):

    # Bubble sadece bu klasörün İÇİNDE dosya okuyabilir/yazabilir/silebilir.
    BUBBLE_DIR = os.path.expanduser("~/bubble-klasoru")

    OBSIDIAN_VAULT_PATH = (
        os.environ.get("OBSIDIAN_VAULT_PATH", "").strip()
        or os.path.join(BUBBLE_DIR, "Obsidian Notlarım")
    )
    OBSIDIAN_NOTES_FILE = os.path.join(OBSIDIAN_VAULT_PATH, "Bubble Notlarım.md")

    # ------------------------------------------------------------------
    # TemelYetenek sözleşmesi

    def manifest(self) -> dict:
        return {
            "isim": "dosya",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "listele",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "oku",
                    "parametreler": {"dosya": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "yaz",
                    "parametreler": {"dosya": "str", "icerik": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "ekle",
                    "parametreler": {"dosya": "str", "icerik": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "not_ekle",
                    "parametreler": {"icerik": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "sil",
                    "parametreler": {"dosya": "str"},
                    "cikti_tipi": "metin",
                    "riskli": True,  # kalıcı silme - yürütücü onay soracak
                },
                {
                    "ad": "vault_ara",
                    "parametreler": {"sorgu": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
                {
                    "ad": "vault_yenile",
                    "parametreler": {},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                # Parametresiz, net komutlar - LLM'e hiç gitmeden çalışır.
                {"kalip": ["listele", "dosyalar", "klasör", "klasor", "klasördekiler"],
                 "aksiyon": "listele", "param": {}},
                {"kalip": ["vault yenile", "vault indeksle"],
                 "aksiyon": "vault_yenile", "param": {}},
                # "oku <dosya>", "yaz <dosya>: <içerik>", "not <metin>",
                # "sil kalıcı <dosya>" gibi parametreli komutlar bilinçli
                # olarak burada YOK - serbest metin parametrelerini regex'le
                # güvenilir ayıklamak kırılgan, LLM planlayıcı bunu zaten
                # doğal şekilde çözüyor (bkz. önceki tartışma).
            ],
        }

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon == "listele":
            return self.basarili_sonuc(self._list_workspace())

        if aksiyon == "oku":
            return self._oku(params.get("dosya", ""))

        if aksiyon == "yaz":
            return self._yaz(params.get("dosya", ""), params.get("icerik", ""), append=False)

        if aksiyon == "ekle":
            return self._yaz(params.get("dosya", ""), params.get("icerik", ""), append=True)

        if aksiyon == "not_ekle":
            return self._not_ekle(params.get("icerik", ""))

        if aksiyon == "sil":
            return self._sil(params.get("dosya", ""))

        if aksiyon == "vault_ara":
            return self._vault_ara(params.get("sorgu", ""))

        if aksiyon == "vault_yenile":
            return self._vault_yenile()

        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    def aktif_mi(self) -> bool:
        # Temel dosya işlemleri (listele/oku/yaz/sil) vault_qa olmadan da
        # çalışır, o yüzden yetenek her zaman aktif kalır - sadece
        # vault_ara/vault_yenile içeride ayrıca kontrol eder.
        return True

    # ------------------------------------------------------------------
    # workspace fonksiyonları (masaustu_pet.py'den birebir taşındı)

    def _ensure_workspace(self) -> None:
        os.makedirs(self.BUBBLE_DIR, exist_ok=True)

    def _safe_path(self, filename: str):
        """Klasör dışına çıkışı (../.. gibi) engeller. Güvenli değilse None döner."""
        filename = filename.strip().strip('"').strip("'")
        if not filename:
            return None
        base = os.path.normpath(self.BUBBLE_DIR)
        target = os.path.normpath(os.path.join(base, filename))
        if target != base and not target.startswith(base + os.sep):
            return None
        return target

    def _list_workspace(self) -> str:
        self._ensure_workspace()
        entries = sorted(os.listdir(self.BUBBLE_DIR))
        if not entries:
            return "bubble-klasoru şu an boş."
        lines = []
        for name in entries:
            full = os.path.join(self.BUBBLE_DIR, name)
            if os.path.isdir(full):
                lines.append(f"📁 {name}")
            else:
                size = os.path.getsize(full)
                lines.append(f"📄 {name} ({size} B)")
        return "\n".join(lines)

    def _oku(self, filename: str) -> dict:
        path = self._safe_path(filename)
        if not path or not os.path.isfile(path):
            return self.basarisiz_sonuc(f"'{filename}' bulunamadı.")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except Exception as hata:
            return self.basarisiz_sonuc(f"okunamadı: {hata}")
        if len(content) > 500:
            content = content[:500] + "\n... (devamı var, dosya uzun)"
        return self.basarili_sonuc(content if content.strip() else "(dosya boş)")

    def _yaz(self, filename: str, content: str, append: bool) -> dict:
        path = self._safe_path(filename)
        if not path:
            return self.basarisiz_sonuc(f"geçersiz dosya adı: {filename}")
        self._ensure_workspace()
        try:
            dosya_var_ve_dolu = append and os.path.exists(path) and os.path.getsize(path) > 0
            mode = "a" if append else "w"
            with open(path, mode, encoding="utf-8") as f:
                f.write(("\n" + content) if dosya_var_ve_dolu else content)
            return self.basarili_sonuc(f"'{filename}' {'güncellendi' if append else 'kaydedildi'} ✅")
        except Exception as hata:
            return self.basarisiz_sonuc(f"yazılamadı: {hata}")

    def _not_ekle(self, text: str) -> dict:
        self._ensure_workspace()
        timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
        line = f"[{timestamp}] {text}\n"

        # eski dosya (yedek/geri uyumluluk için, vault_qa hâlâ tarıyor)
        try:
            path = os.path.join(self.BUBBLE_DIR, "notlar.txt")
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

        # asıl hedef: Obsidian vault'u -> Obsidian'dan da görünür/düzenlenebilir
        try:
            os.makedirs(os.path.dirname(self.OBSIDIAN_NOTES_FILE), exist_ok=True)
            with open(self.OBSIDIAN_NOTES_FILE, "a", encoding="utf-8") as f:
                f.write(line)
            return self.basarili_sonuc("Not Obsidian'a kaydedildi 📝")
        except Exception as hata:
            return self.basarisiz_sonuc(f"not kaydedilemedi: {hata}")

    def _sil(self, filename: str) -> dict:
        path = self._safe_path(filename)
        if not path or not os.path.isfile(path):
            return self.basarisiz_sonuc(f"'{filename}' bulunamadı.")
        try:
            os.remove(path)
            return self.basarili_sonuc(f"'{filename}' silindi 🗑️")
        except Exception as hata:
            return self.basarisiz_sonuc(f"silinemedi: {hata}")

    # ------------------------------------------------------------------
    # vault_qa.py entegrasyonu (RAG arama)

    def _vault_ara(self, sorgu: str) -> dict:
        if not HAS_VAULT_QA:
            return self.basarisiz_sonuc("vault_qa modülü bulunamadı (import edilemedi)")
        if not sorgu.strip():
            return self.basarisiz_sonuc("sorgu boş olamaz")
        try:
            sonuc = get_context_for_query(sorgu)
        except Exception as hata:
            return self.basarisiz_sonuc(f"vault araması başarısız: {hata}")
        return self.basarili_sonuc(sonuc or "İlgili not bulamadım.")

    def _vault_yenile(self) -> dict:
        if not HAS_VAULT_QA:
            return self.basarisiz_sonuc("vault_qa modülü bulunamadı (import edilemedi)")
        try:
            build_index(verbose=False)
        except Exception as hata:
            return self.basarisiz_sonuc(f"vault indekslenemedi: {hata}")
        return self.basarili_sonuc("Vault yeniden indekslendi ✅")

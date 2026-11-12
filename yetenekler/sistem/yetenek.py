"""
yetenekler/sistem/yetenek.py

masaustu_pet.py monolitindeki _run_shell_command, _is_destructive,
_get_known_folder_path, list_known_folder fonksiyonlarının BİREBİR
taşınmış hali - mantık değiştirilmedi, sadece TemelYetenek sözleşmesine
oturtuldu.

ÖNEMLİ: "kabuk_komutu" aksiyonu manifestte riskli:false (çoğu komut
zararsız - "ls", "pwd" vb. için her seferinde onay istemek can sıkıcı
olurdu), ama riskli_mi_dinamik() ile DESTRUCTIVE_PATTERNS'e uyan
komutlarda (rm, dd, mkfs, poweroff/shutdown/reboot vb.) dinamik olarak
riskli=True'ya çevriliyor.

EKLENEN HIZLI KALIPLAR (ekran kilitleme/bilgisayarı kapatma):
LLM planlayıcıya bırakıldığında iki sorun çıktı - (1) aynı istek bazen
sohbet.cevap_ver'e (Bubble "sen yap" diyor, kendisi yapmıyor) bazen
sistem.kabuk_komutu'na yönleniyor, tutarsız; (2) LLM'e hangi işletim
sisteminde olduğu hiç söylenmediği için Windows komutu (rundll32.exe)
üretip Linux'ta çalıştırmaya çalışıyordu. Bu yüzden bu ikisi artık
LLM'e hiç gitmeden, sabit ve doğru Linux komutuyla hızlı-yoldan
çalışıyor - garantili.

poweroff/shutdown/reboot komutları artık DESTRUCTIVE_PATTERNS'e de
eklendi - geri alınamaz olduğu için (LLM ne üretirse üretsin, ya da
hızlı kalıptan gelsin) onay sorulmadan çalışmaması için.
"""

import os
import platform
import re
import subprocess

from yetenekler.temel_yetenek import TemelYetenek

DESTRUCTIVE_PATTERNS = [
    r"\brm\b", r"\brmdir\b", r"\bunlink\b", r"\bshred\b", r"\bmkfs\b",
    r"\bdd\s+if=", r"\btruncate\b", r":\(\)\{.*:\|:&.*\};:",
    # güç durumu komutları - geri alınamaz, kazara/yanlış tetiklenmesin
    r"\bpoweroff\b", r"\bshutdown\b", r"\breboot\b", r"\bhalt\b",
    r"\binit\s+[06]\b", r"\bsystemctl\s+(poweroff|reboot|halt)\b",
]

_IS_WINDOWS = platform.system() == "Windows"

_KNOWN_FOLDERS = ["desktop", "downloads", "documents", "pictures", "music", "videos"]


class SistemYetenegi(TemelYetenek):

    def manifest(self) -> dict:
        return {
            "isim": "sistem",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "kabuk_komutu",
                    "parametreler": {"komut": "str"},
                    "cikti_tipi": "metin",
                    "riskli": False,  # dinamik olarak riskli_mi_dinamik() ile yükseltilir
                },
                {
                    "ad": "klasor_listele",
                    "parametreler": {"klasor": "str (desktop/downloads/documents/pictures/music/videos)"},
                    "cikti_tipi": "metin",
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [
                {
                    "kalip": ["ekranı kilitle", "ekrani kilitle", "bilgisayarı kilitle",
                              "bilgisayari kilitle", "kilitle"],
                    "aksiyon": "kabuk_komutu",
                    "param": {"komut": "loginctl lock-session"},
                },
                {
                    "kalip": ["bilgisayarı kapat", "bilgisayari kapat", "pc'yi kapat",
                              "kapat", "bilgisayarı kapatır mısın"],
                    "aksiyon": "kabuk_komutu",
                    "param": {"komut": "systemctl poweroff"},
                },
            ],
        }

    def riskli_mi_dinamik(self, aksiyon: str, params: dict) -> bool | None:
        if aksiyon == "kabuk_komutu":
            return self._is_destructive(params.get("komut", ""))
        return None

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon == "kabuk_komutu":
            return self._kabuk_komutu(params.get("komut", ""))
        if aksiyon == "klasor_listele":
            return self._klasor_listele(params.get("klasor", ""))
        return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

    # ------------------------------------------------------------------
    # Orijinal mantık - birebir taşındı

    def _is_destructive(self, cmd: str) -> bool:
        return any(re.search(p, cmd, re.IGNORECASE) for p in DESTRUCTIVE_PATTERNS)

    def _kabuk_komutu(self, cmd: str, timeout: int = 20) -> dict:
        try:
            if _IS_WINDOWS:
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                    capture_output=True, text=True, timeout=timeout,
                )
            else:
                is_background = cmd.rstrip().endswith("&")
                result = subprocess.run(
                    cmd, shell=True, capture_output=True, text=True,
                    timeout=5 if is_background else timeout,
                )
            output = (result.stdout or "") + (result.stderr or "")
            metin = output.strip()[:2000] or "(çıktı yok, komut muhtemelen başarıyla başlatıldı)"
            return self.basarili_sonuc(metin)
        except subprocess.TimeoutExpired:
            if not _IS_WINDOWS and cmd.rstrip().endswith("&"):
                return self.basarili_sonuc("(çıktı yok, komut arka planda başlatıldı)")
            return self.basarisiz_sonuc("Komut zaman aşımına uğradı (20sn).")
        except Exception as e:
            return self.basarisiz_sonuc(f"Komut çalıştırılamadı: {e}")

    def _get_known_folder_path(self, name: str) -> str:
        name = name.lower().strip()
        if _IS_WINDOWS:
            win_names = {
                "desktop": "Desktop", "downloads": "Downloads", "documents": "Documents",
                "pictures": "Pictures", "music": "Music", "videos": "Videos",
            }
            base = os.environ.get("USERPROFILE", os.path.expanduser("~"))
            return os.path.join(base, win_names.get(name, name.capitalize()))
        else:
            xdg_keys = {
                "desktop": "DESKTOP", "downloads": "DOWNLOAD", "documents": "DOCUMENTS",
                "pictures": "PICTURES", "music": "MUSIC", "videos": "VIDEOS",
            }
            try:
                result = subprocess.run(
                    ["xdg-user-dir", xdg_keys.get(name, name.upper())],
                    capture_output=True, text=True, timeout=5,
                )
                path = result.stdout.strip()
                if path:
                    return path
            except Exception:
                pass
            fallback = {
                "desktop": "Desktop", "downloads": "Downloads", "documents": "Documents",
                "pictures": "Pictures", "music": "Music", "videos": "Videos",
            }
            return os.path.join(os.path.expanduser("~"), fallback.get(name, name.capitalize()))

    def _klasor_listele(self, folder: str) -> dict:
        path = self._get_known_folder_path(folder)
        if not os.path.isdir(path):
            return self.basarisiz_sonuc(f"'{path}' klasörü bulunamadı.")
        try:
            entries = os.listdir(path)
        except Exception as e:
            return self.basarisiz_sonuc(f"Klasör okunamadı: {e}")
        files = [e for e in entries if os.path.isfile(os.path.join(path, e))]
        dirs = [e for e in entries if os.path.isdir(os.path.join(path, e))]
        preview = ", ".join(files[:20]) + (" ..." if len(files) > 20 else "")
        metin = (
            f"Yol: {path}\nKlasör sayısı: {len(dirs)}\nDosya sayısı: {len(files)}\n"
            f"Dosyalar: {preview or '(yok)'}"
        )
        return self.basarili_sonuc(metin)

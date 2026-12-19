"""yetenekler/windows_terminal/yetenek.py

Windows için KISITLI PowerShell + dosya yönetimi yeteneği. Varsayılan KAPALI.

Katmanlar:
  1) Kapalı gelir; "powershell yetkisini aç" denince açılır.
  2) Komut önce kara listeden geçer (silme, kayıt defteri, ağ/indirme, süreç/servis,
     kabuk iç içe açma, gizleme...). Mutlak yollar sadece Masaüstü/Belgeler/İndirilenler/
     Resimler/Müzik/Videolar içinde olabilir; ".." ve $env:, ~ yasak.
  3) PowerShell ConstrainedLanguage modunda çalışır (Add-Type, .NET çağrıları vb. kapalı).
  4) Çalışma klasörü Masaüstü; $Desktop $Documents $Downloads $Pictures $Music $Videos hazır.
  5) Taşıma/yeniden adlandırma/yazma içeren komutlar riskli sayılır (onay istenir).
  6) Silme yok; "cop kutusuna at" eylemi Geri Dönüşüm Kutusu'na gönderir.
  7) Her komut/hata Belgeler/Bubble/loglar/hata.log dosyasına yazılır.
"""
import codecs
import ctypes
import json
import os
import re
import shutil
import subprocess
import time
from ctypes import wintypes as wt
from pathlib import Path

from cekirdek import hata_log
from yetenekler.temel_yetenek import TemelYetenek

_WIN = os.name == "nt"
KAYNAK = "windows_terminal"
KLASORLER = ["desktop", "documents", "downloads", "pictures", "music", "videos"]
TR_ADLAR = {"masaüstü": "desktop", "masaustu": "desktop", "belgeler": "documents",
            "indirilenler": "downloads", "resimler": "pictures", "müzik": "music",
            "muzik": "music", "videolar": "videos"}

# ---------------------------------------------------------------- güvenlik süzgeci
YASAK = [
    (r"\bremove-\w+|\b(rm|ri|del|erase|rd|rmdir)\b", "silme (Geri Dönüşüm için 'cop kutusuna at' var)"),
    (r"\bformat-volume\b|(?<![-\w])format(\.com)?\s+[a-z]:|\b(clear-disk|initialize-disk|diskpart|cipher|vssadmin|bcdedit|wmic)\b", "disk/sistem komutu"),
    (r"\breg(\.exe)?\b|\b(hklm|hkcu|hkcr|hku|hkey_\w+)\s*:|\b(new|set)-itemproperty\b", "kayıt defteri/özellik değişikliği"),
    (r"\bnet(\.exe)?\s+(user|localgroup|use|share|stop|start)\b|\b(new|set|add)-local(user|group\w*)\b|\badd-localgroupmember\b", "kullanıcı/hesap değişikliği"),
    (r"\b(set-executionpolicy|invoke-expression|iex|invoke-command|icm|enter-pssession|new-pssession|add-type)\b", "kod çalıştırma/yürütme politikası"),
    (r"\b(invoke-webrequest|iwr|invoke-restmethod|irm|curl|wget|start-bitstransfer|bitsadmin|certutil|downloadstring|downloadfile|webclient|test-netconnection|ssh|scp|ftp|telnet)\b", "ağ/indirme"),
    (r"-encodedcommand|-enc\s|-ec\s|frombase64string|\[char\]|\[reflection", "gizlenmiş komut"),
    (r"\b(stop-process|kill|taskkill|stop-service|restart-service|set-service|sc(\.exe)?|schtasks|register-scheduledtask|unregister-scheduledtask|shutdown|restart-computer|stop-computer|logoff|rundll32|regsvr32|mshta|wscript|cscript|msiexec|runas)\b", "süreç/servis/güç komutu"),
    (r"\b(cmd(\.exe)?|powershell(\.exe)?|pwsh(\.exe)?|bash|wsl)\b", "iç içe kabuk"),
    (r"\b(set|add)-mppreference\b|\bnetsh\b|-netfirewall|\bnew-netfirewallrule\b|\bdisable-\w+|\bset-netipaddress\b", "güvenlik/ağ ayarı"),
    (r"\b(icacls|takeown|attrib|set-acl)\b", "izin değişikliği"),
    (r"`|&\s*[\$\(\"']", "gizleme/dinamik çağrı"),
    (r"\.(bat|cmd|ps1|vbs|vbe|wsf|scr|msi|dll|jar)\b", "betik/kurulum dosyası"),
    (r"\$env:|\$home\b|(^|[\s\"'=(,])~", "ortam/ev dizini (hazır değişkenleri kullan: $Desktop, $Documents...)"),
    (r"\.\.[\\/]|[\\/]\.\.", "üst klasöre çıkma (..)"),
    (r"(^|[\s\"'=(,])\\\\[\w.?$]|(^|[\s\"'=(,])[\\/][\w.]", "ağ yolu/kök yol"),
]
YASAK = [(re.compile(p, re.IGNORECASE), s) for p, s in YASAK]
FORCE_RISK = re.compile(
    r"\b(move-item|move|mv|copy-item|cp|copy|rename-item|ren|new-item|set-content|out-file)\b", re.I)
RISKLI = re.compile(
    r"\b(move-item|move|mv|mi|rename-item|ren|rni|set-content|out-file|add-content|clear-content|"
    r"expand-archive|compress-archive|copy-item|cp|copy)\b|-force", re.I)


def izinli_kokler() -> list:
    return [os.path.normpath(hata_log.bilinen_klasor(k)).lower() for k in KLASORLER]


def yol_izinli_mi(yol: str) -> bool:
    p = os.path.normpath(os.path.abspath(yol)).lower()
    return any(p == k or p.startswith(k + os.sep) for k in izinli_kokler())


def denetle(cmd: str):
    """None = temiz, aksi halde engel sebebi."""
    if not cmd or not cmd.strip():
        return "boş komut"
    for rx, sebep in YASAK:
        if rx.search(cmd):
            return sebep
    if re.search(r"-force\b", cmd, re.I) and FORCE_RISK.search(cmd):
        return "üzerine yazma riski (-Force)"
    kokler = izinli_kokler()
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Za-z]):([\\/])?", cmd):
        if not m.group(2):
            return "sürücü kökü yasak"
        kalan = cmd[m.start():].replace("/", "\\").lower()
        tamam = False
        for k in kokler:
            if kalan.startswith(k) and (len(kalan) == len(k) or kalan[len(k)] in "\\ \"';|),"):
                tamam = True
                break
        if not tamam:
            return "izinli klasörlerin (Masaüstü/Belgeler/İndirilenler/Resimler/Müzik/Videolar) dışında yol"
    return None


def _onek() -> str:
    adlar = {"Desktop": "desktop", "Documents": "documents", "Downloads": "downloads",
             "Pictures": "pictures", "Music": "music", "Videos": "videos"}
    atama = ";".join("$%s='%s'" % (k, hata_log.bilinen_klasor(v).replace("'", "''"))
                     for k, v in adlar.items())
    return ("$ExecutionContext.SessionState.LanguageMode='ConstrainedLanguage';"
            "$ErrorActionPreference='Stop';" + atama + ";")


def _kodlama() -> str:
    try:
        codecs.lookup("oem")
        return "oem"
    except LookupError:
        return "utf-8"


def guvenli_calistir(cmd: str, y, timeout: int = 30) -> dict:
    """y: sonuç yardımcılarına sahip yetenek (basarili_sonuc / basarisiz_sonuc)."""
    if not _WIN:
        return y.basarisiz_sonuc("Bu yetenek sadece Windows'ta çalışır.")
    if not hata_log.ayar_oku().get("powershell_acik"):
        return y.basarisiz_sonuc("PowerShell yetkisi kapalı. 'powershell yetkisini aç' demen yeterli.")
    sebep = denetle(cmd)
    if sebep:
        hata_log.kaydet(KAYNAK, f"ENGELLENDI ({sebep}): {cmd}", "UYARI")
        return y.basarisiz_sonuc(f"Güvenlik nedeniyle engellendi: {sebep}.")
    hata_log.kaydet(KAYNAK, f"CALISTIR: {cmd}", "BILGI")
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _onek() + cmd],
            capture_output=True, text=True, encoding=_kodlama(), errors="replace",
            timeout=timeout, cwd=hata_log.bilinen_klasor("desktop"),
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
    except subprocess.TimeoutExpired:
        hata_log.kaydet(KAYNAK, f"ZAMAN ASIMI ({timeout}sn): {cmd}")
        return y.basarisiz_sonuc(f"Komut {timeout} sn içinde bitmedi.")
    except Exception as h:
        hata_log.istisna(KAYNAK, h)
        return y.basarisiz_sonuc(f"Komut çalıştırılamadı: {h}")
    cikti = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0:
        hata_log.kaydet(KAYNAK, f"HATA kod={r.returncode} komut={cmd} cikti={cikti[:800]}")
        return y.basarisiz_sonuc((cikti[:1500] or f"komut hata verdi (kod {r.returncode})")
                                 + "\n(Ayrıntı: Belgeler/Bubble/loglar/hata.log)")
    return y.basarili_sonuc(cikti[:2500] or "(çıktı yok, komut tamamlandı)")


# ---------------------------------------------------------------- masaüstü düzenleme
UZANTI = {}
for _k, _l in {
    "Resimler": "jpg jpeg png gif webp bmp svg heic",
    "Belgeler": "pdf doc docx xls xlsx ppt pptx txt odt csv md rtf",
    "Videolar": "mp4 mkv avi mov wmv webm",
    "Müzikler": "mp3 wav flac m4a ogg",
    "Arşivler": "zip rar 7z tar gz",
    "Kurulumlar": "exe msi",
}.items():
    for _u in _l.split():
        UZANTI["." + _u] = _k


def _benzersiz(p: Path) -> Path:
    if not p.exists():
        return p
    n = 2
    while True:
        a = p.with_name(f"{p.stem} ({n}){p.suffix}")
        if not a.exists():
            return a
        n += 1


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8
    _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort), ("abort", ctypes.c_int),
                ("map", ctypes.c_void_p), ("baslik", ctypes.c_wchar_p)]


class WindowsTerminalYetenegi(TemelYetenek):

    def __init__(self):
        self._koprusu = None

    def koprusu_baglan(self, koprusu) -> None:
        """Onay köprüsü (yorumlayıcıdakiyle aynı): toplu işlerde önizleme + onay için."""
        self._koprusu = koprusu

    def aktif_mi(self) -> bool:
        return _WIN

    def manifest(self) -> dict:
        return {
            "isim": "windows_terminal",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {"ad": "komut_calistir",
                 "parametreler": {"komut": "str (PowerShell; çalışma klasörü Masaüstü; hazır değişkenler "
                                           "$Desktop $Documents $Downloads $Pictures $Music $Videos; "
                                           "silme/sistem/ağ komutları yasak)"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "masaustunu_duzenle",
                 "parametreler": {"klasor": "str (desktop/downloads/documents/pictures/music/videos, varsayılan desktop)"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "geri_al_tasima", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "klasor_olustur",
                 "parametreler": {"ad": "str (klasör adı, iç içe 'A/B' olabilir)",
                                  "konum": "str (desktop/documents/downloads/pictures/music/videos)"},
                 "cikti_tipi": "metin", "riskli": False},
                {"ad": "cop_kutusuna_at", "parametreler": {"yol": "str"},
                 "cikti_tipi": "metin", "riskli": True},
                {"ad": "yetkiyi_ayarla", "parametreler": {"ac": "bool"}, "cikti_tipi": "metin", "riskli": False},
                {"ad": "log_ac", "parametreler": {}, "cikti_tipi": "metin", "riskli": False},
            ],
            "hizli_kaliplar": [
                {"kalip": ["masaüstünü düzenle", "masaüstümü düzenle", "masaustunu duzenle",
                           "masaüstünü düzenler misin", "masaüstünü klasörlere ayır"],
                 "aksiyon": "masaustunu_duzenle", "param": {"klasor": "desktop"}},
                {"kalip": ["taşımayı geri al", "tasimayi geri al", "düzenlemeyi geri al"],
                 "aksiyon": "geri_al_tasima", "param": {}},
                {"kalip": ["powershell yetkisini aç", "powershell yetkisini ac"],
                 "aksiyon": "yetkiyi_ayarla", "param": {"ac": True}},
                {"kalip": ["powershell yetkisini kapat"],
                 "aksiyon": "yetkiyi_ayarla", "param": {"ac": False}},
                {"kalip": ["hata logunu aç", "hata logunu ac", "logu aç", "logu ac", "hata kaydını aç"],
                 "aksiyon": "log_ac", "param": {}},
            ],
        }

    def riskli_mi_dinamik(self, aksiyon: str, params: dict):
        if aksiyon == "komut_calistir":
            return bool(RISKLI.search(params.get("komut", "")))
        return None

    # ------------------------------------------------------------------
    def calistir(self, aksiyon: str, params: dict) -> dict:
        try:
            if not _WIN:
                return self.basarisiz_sonuc("Bu yetenek sadece Windows'ta çalışır.")
            if aksiyon == "yetkiyi_ayarla":
                ac = bool(params.get("ac"))
                hata_log.ayar_yaz("powershell_acik", ac)
                hata_log.kaydet(KAYNAK, f"yetki {'AÇILDI' if ac else 'KAPATILDI'}", "BILGI")
                return self.basarili_sonuc("PowerShell yetkisi açık (kısıtlı)." if ac else "PowerShell yetkisi kapalı.")
            if aksiyon == "log_ac":
                return self.basarili_sonuc("Log açıldı.") if hata_log.ac() else self.basarisiz_sonuc("Log açılamadı.")
            if not hata_log.ayar_oku().get("powershell_acik"):
                return self.basarisiz_sonuc("PowerShell yetkisi kapalı. 'powershell yetkisini aç' demen yeterli.")
            if aksiyon == "komut_calistir":
                return guvenli_calistir(params.get("komut", ""), self)
            if aksiyon == "masaustunu_duzenle":
                return self._duzenle(params.get("klasor") or "desktop")
            if aksiyon == "geri_al_tasima":
                return self._geri_al()
            if aksiyon == "klasor_olustur":
                return self._klasor_olustur(params.get("ad", ""), params.get("konum") or "desktop")
            if aksiyon == "cop_kutusuna_at":
                return self._cop(params.get("yol", ""))
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")
        except Exception as h:
            hata_log.istisna(KAYNAK, h)
            return self.basarisiz_sonuc(f"Hata: {h} (Belgeler/Bubble/loglar/hata.log)")

    def _onay(self, soru: str) -> bool:
        if self._koprusu is None:
            return False
        try:
            return bool(self._koprusu.sor(soru))
        except Exception:
            return False

    @staticmethod
    def _kok(ad: str) -> Path:
        ad = (ad or "desktop").lower().strip()
        return Path(hata_log.bilinen_klasor(TR_ADLAR.get(ad, ad)))

    def _duzenle(self, klasor: str) -> dict:
        kok = self._kok(klasor)
        if not kok.is_dir() or not yol_izinli_mi(str(kok)):
            return self.basarisiz_sonuc("Bu klasörü düzenleyemem.")
        plan = []
        for f in sorted(kok.iterdir()):
            try:
                if not f.is_file() or f.name.startswith("."):
                    continue
                if f.name.lower() == "desktop.ini" or f.suffix.lower() in (".lnk", ".url"):
                    continue
                if os.stat(f).st_file_attributes & 2:  # gizli
                    continue
            except Exception:
                continue
            hedef = UZANTI.get(f.suffix.lower())
            if hedef:
                plan.append((f, kok / hedef))
        if not plan:
            return self.basarili_sonuc("Düzenlenecek dosya yok.")
        sayim = {}
        for f, h in plan:
            sayim.setdefault(h.name, []).append(f.name)
        ozet = "\n".join(f"• {k}: {len(v)} dosya (örn. {', '.join(v[:3])})" for k, v in sayim.items())
        if not self._onay(f"{kok.name} klasöründe {len(plan)} dosya klasörlere taşınacak:\n{ozet}\n\n"
                          "Kısayollar ve tanınmayan dosyalar yerinde kalır, hiçbir şey silinmez. Onaylıyor musun?"):
            return self.basarisiz_sonuc("Onay verilmedi (ya da onay köprüsü bağlı değil), hiçbir şey taşınmadı.")
        gunluk, hatalar = [], 0
        for f, hk in plan:
            try:
                hk.mkdir(exist_ok=True)
                h = _benzersiz(hk / f.name)
                shutil.move(str(f), str(h))
                gunluk.append({"kaynak": str(f), "hedef": str(h)})
            except Exception as e:
                hatalar += 1
                hata_log.kaydet(KAYNAK, f"taşıma hatası {f}: {e}")
        yol = hata_log.log_yolu().parent / time.strftime("tasima-%Y%m%d-%H%M%S.json")
        try:
            yol.parent.mkdir(parents=True, exist_ok=True)
            yol.write_text(json.dumps(gunluk, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            hata_log.kaydet(KAYNAK, f"günlük yazılamadı: {e}")
        hata_log.kaydet(KAYNAK, f"{len(gunluk)} dosya taşındı ({kok}), hata={hatalar}", "BILGI")
        return self.basarili_sonuc(f"{len(gunluk)} dosya taşındı" + (f", {hatalar} hata (log'a bak)" if hatalar else "")
                                   + ". Geri almak için 'taşımayı geri al' de.")

    def _geri_al(self) -> dict:
        klasor = hata_log.log_yolu().parent
        gunlukler = sorted(klasor.glob("tasima-*.json"))
        if not gunlukler:
            return self.basarisiz_sonuc("Geri alınacak taşıma yok.")
        son = gunlukler[-1]
        kayitlar = json.loads(son.read_text(encoding="utf-8"))
        geri = 0
        for k in reversed(kayitlar):
            try:
                h, s = Path(k["hedef"]), Path(k["kaynak"])
                if h.exists() and not s.exists():
                    shutil.move(str(h), str(s))
                    geri += 1
                    try:
                        h.parent.rmdir()  # sadece boşsa silinir
                    except OSError:
                        pass
            except Exception as e:
                hata_log.kaydet(KAYNAK, f"geri alma hatası {k}: {e}")
        son.rename(son.with_suffix(".geri-alindi"))
        hata_log.kaydet(KAYNAK, f"{geri} dosya geri alındı", "BILGI")
        return self.basarili_sonuc(f"{geri} dosya eski yerine döndü.")

    def _klasor_olustur(self, ad: str, konum: str) -> dict:
        ad = (ad or "").strip().strip("\\/")
        if not ad or re.search(r"\.\.|[:*?\"<>|]", ad):
            return self.basarisiz_sonuc("Geçersiz klasör adı.")
        yol = self._kok(konum) / ad.replace("/", os.sep)
        if not yol_izinli_mi(str(yol)):
            return self.basarisiz_sonuc("Bu konuma klasör oluşturamam.")
        yol.mkdir(parents=True, exist_ok=True)
        hata_log.kaydet(KAYNAK, f"klasör oluşturuldu: {yol}", "BILGI")
        return self.basarili_sonuc(f"Klasör hazır: {yol}")

    def _cop(self, yol: str) -> dict:
        p = Path(yol)
        if not p.is_absolute():
            p = self._kok("desktop") / yol
        if not p.exists():
            return self.basarisiz_sonuc("Dosya/klasör bulunamadı.")
        if not yol_izinli_mi(str(p)) or os.path.normpath(str(p)).lower() in izinli_kokler():
            return self.basarisiz_sonuc("Bunu çöp kutusuna atamam.")
        op = _SHFILEOPSTRUCTW()
        op.wFunc = 3                      # FO_DELETE
        op.pFrom = str(p) + "\0"
        op.fFlags = 0x40 | 0x10 | 0x04 | 0x400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if r != 0 or op.abort:
            hata_log.kaydet(KAYNAK, f"çöp kutusu hatası kod={r}: {p}")
            return self.basarisiz_sonuc(f"Çöp kutusuna atılamadı (kod {r}).")
        hata_log.kaydet(KAYNAK, f"çöp kutusuna atıldı: {p}", "BILGI")
        return self.basarili_sonuc(f"Geri Dönüşüm Kutusu'na gönderildi: {p.name}")

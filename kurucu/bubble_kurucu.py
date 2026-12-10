"""Bubble kurucu/başlatıcı (Windows). Bir kez exe yapılır, bir daha değişmez.
Yaptığı: ilerleme penceresi gösterir -> ilk açılışta sorar -> Evet derse Bubble'a özel Python kurar ->
Bubble'ı GitHub'dan indirir -> sanal ortam + paketler -> kısayol -> Bubble'ı başlatır.
Her açılışta GitHub'da yeni sürüm varsa önce günceller.
Her şey %LOCALAPPDATA%\\Bubble\\kurucu.log'a yazılır; hata olunca masaüstüne Bubble-hata.txt çıkar.
Kişisel veriler repoda değil, ~/.config altında: güncelleme onlara dokunmaz."""
import ctypes
import hashlib
import json
import os
import platform
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

DEPO = "OmerColak6181/BubbleV2"
DAL = "windows"
KOK = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Bubble"
UYG = KOK / "app"
VENV = KOK / "venv"
VPY = VENV / "Scripts" / "python.exe"
OWN = KOK / "python"
OWN_PY = OWN / "python.exe"
SHA_DOSYASI = KOK / "surum.txt"
REQ_DOSYASI = KOK / "req.txt"
TERCIH = KOK / "tercih.txt"
LOG = KOK / "kurucu.log"
BLOG = KOK / "bubble.log"
PYLOG = KOK / "python-kurulum.log"
GIZLI = 0x08000000
PY_SURUM = "3.12.8"
PY_URL = f"https://www.python.org/ftp/python/{PY_SURUM}/python-{PY_SURUM}-amd64.exe"
Q = queue.Queue()


# ---------- kayıt / mesaj ----------
def _log(m):
    try:
        KOK.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%H:%M:%S} {m}\n")
    except Exception:
        pass
    try:
        print(f"[Bubble] {m}", flush=True)
    except Exception:
        pass


def yaz(m):
    _log(m)
    Q.put(("satir", m))


def adim(m):
    _log(">> " + m)
    Q.put(("adim", m))


def oku(p, n=12):
    try:
        b = Path(p).read_bytes()
        if b"\x00" in b:
            b = b[-6000:] if len(b) % 2 == 0 else b[-5999:]
            t = b.decode("utf-16", "replace")
        else:
            t = b[-6000:].decode("utf-8", "replace")
        return "\n".join(t.strip().splitlines()[-n:])
    except Exception:
        return ""


def kutu(metin, stil=0x40):
    try:
        return ctypes.windll.user32.MessageBoxW(0, metin, "Bubble", stil | 0x40000)
    except Exception:
        return 0


def sor(metin):
    return kutu(metin, 0x24) == 6  # Evet/Hayır, Evet=6


def rapor(metin):
    """Hatayı kaydeder, kaydı masaüstüne kopyalayıp açar, pencerede gösterir."""
    _log("HATA: " + metin)
    hedef = LOG
    try:
        masa = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
        if not masa.exists():
            masa = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "OneDrive" / "Desktop"
        h = masa / "Bubble-hata.txt"
        shutil.copyfile(LOG, h)
        hedef = h
    except Exception:
        pass
    try:
        os.startfile(str(hedef))
    except Exception:
        pass
    kutu(f"{metin}\n\nTam kayıt: {hedef}", 0x10)


def bitir(metin):
    rapor(metin)
    sys.exit(1)


# ---------- komutlar ----------
def calistir(argv, **kw):
    return subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          creationflags=GIZLI, **kw)


def calisiyor(py):
    try:
        return calistir([str(py), "-c", "pass"]).returncode == 0
    except Exception:
        return False


def akit(argv):
    """Komutu çalıştırır, çıktıyı pencereye ve loga akıtır, dönüş kodunu verir."""
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", creationflags=GIZLI)
    for s in p.stdout:
        yaz(s.rstrip())
    return p.wait()


def python_bul():
    adaylar = [["py", "-3"], ["python"]]
    adaylar += [[str(p)] for p in sorted((Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python").glob("Python3*/python.exe"), reverse=True)]
    for a in adaylar:
        try:
            r = calistir(a + ["-c", "import sys;print(sys.version_info[:2]>=(3,10) and sys.maxsize>2**32)"])
            yaz(f"Python adayı {a}: kod={r.returncode} çıktı={r.stdout.strip()[:40]}")
            if r.returncode == 0 and r.stdout.strip() == "True":
                return a
        except Exception as e:
            yaz(f"Python adayı {a}: yok ({e.__class__.__name__})")
    return None


def url_al(url):
    istek = urllib.request.Request(url, headers={"User-Agent": "bubble-kurucu"})
    return urllib.request.urlopen(istek, timeout=60)


# ---------- adımlar ----------
def kendi_python_kur():
    if OWN_PY.exists() and calisiyor(OWN_PY):
        yaz("Bubble'a özel Python zaten kurulu.")
        return
    adim(f"Python {PY_SURUM} indiriliyor...")
    inst = Path(tempfile.gettempdir()) / f"bubble-python-{PY_SURUM}.exe"
    with url_al(PY_URL) as r, open(inst, "wb") as f:
        shutil.copyfileobj(r, f)
    yaz(f"İndirildi: {inst.stat().st_size} bayt")
    adim("Python kuruluyor (1-2 dakika sürebilir)...")
    komut = (f'"{inst}" /quiet /log "{PYLOG}" InstallAllUsers=0 PrependPath=0 Include_launcher=0 '
             f'Include_test=0 Include_doc=0 Shortcuts=0 AssociateFiles=0 TargetDir="{OWN}"')
    r = subprocess.run(komut, stdin=subprocess.DEVNULL, creationflags=GIZLI)
    yaz(f"Python kurucu dönüş kodu: {r.returncode}")
    try:
        inst.unlink()
    except Exception:
        pass
    if not (OWN_PY.exists() and calisiyor(OWN_PY)):
        yaz("Python kurulum kaydının sonu:\n" + oku(PYLOG, 20))
        bitir("Python kurulamadı. İnternet bağlantını kontrol edip Bubble'ı tekrar aç.")


def son_surum():
    try:
        with url_al(f"https://api.github.com/repos/{DEPO}/commits/{DAL}") as r:
            return json.load(r)["sha"]
    except Exception as e:
        yaz(f"GitHub sürüm sorgusu hata: {e!r}")
        return None


def indir_ve_ac(sha):
    adim("Bubble indiriliyor...")
    gecici = Path(tempfile.mkdtemp(prefix="bubble-"))
    zip_yolu = gecici / "b.zip"
    with url_al(f"https://codeload.github.com/{DEPO}/zip/refs/heads/{DAL}") as r, open(zip_yolu, "wb") as f:
        shutil.copyfileobj(r, f)
    yaz(f"İndirildi: {zip_yolu.stat().st_size} bayt")
    with zipfile.ZipFile(zip_yolu) as z:
        z.extractall(gecici / "x")
    kaynak = next((gecici / "x").iterdir())
    if UYG.exists():
        shutil.rmtree(UYG, ignore_errors=True)
    KOK.mkdir(parents=True, exist_ok=True)
    shutil.move(str(kaynak), str(UYG))
    shutil.rmtree(gecici, ignore_errors=True)
    SHA_DOSYASI.write_text(sha, encoding="utf-8")
    yaz(f"Bubble sürümü: {sha[:8]}")


def venv_ve_paketler(py):
    if VPY.exists() and not calisiyor(VPY):
        yaz("Bozuk sanal ortam siliniyor...")
        shutil.rmtree(VENV, ignore_errors=True)
        try:
            REQ_DOSYASI.unlink()
        except Exception:
            pass
    if not VPY.exists():
        adim("Sanal ortam kuruluyor...")
        r = calistir(py + ["-m", "venv", str(VENV)])
        yaz(f"venv dönüş kodu {r.returncode} {r.stdout[-200:]} {r.stderr[-300:]}")
        if r.returncode != 0 or not VPY.exists():
            bitir("Sanal ortam kurulamadı: " + (r.stderr or "")[-300:])
    req = UYG / "requirements.txt"
    ozet = hashlib.sha256(req.read_bytes()).hexdigest() if req.exists() else ""
    eski = REQ_DOSYASI.read_text(encoding="utf-8") if REQ_DOSYASI.exists() else ""
    if req.exists() and ozet != eski:
        adim("Paketler kuruluyor (ilk seferde birkaç dakika sürebilir)...")
        akit([str(VPY), "-m", "pip", "install", "--upgrade", "pip"])
        if akit([str(VPY), "-m", "pip", "install", "-r", str(req)]) != 0:
            bitir("Paket kurulumu hata verdi (ayrıntı kayıtta).")
        REQ_DOSYASI.write_text(ozet, encoding="utf-8")


def kisayol_yap():
    isaret = KOK / "kisayol.ok"
    if isaret.exists():
        return
    pyw = VENV / "Scripts" / "pythonw.exe"
    betik = ("$s=New-Object -ComObject WScript.Shell;"
             "foreach($y in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){"
             "$k=$s.CreateShortcut((Join-Path $y 'Bubble.lnk'));$k.TargetPath=$env:B_PYW;"
             "$k.Arguments='\"'+$env:B_BETIK+'\"';$k.WorkingDirectory=$env:B_UYG;$k.Save()}")
    env = dict(os.environ, B_PYW=str(pyw), B_BETIK=str(UYG / "bubble_baslat.py"), B_UYG=str(UYG))
    subprocess.run(["powershell", "-NoProfile", "-Command", betik], env=env,
                   stdin=subprocess.DEVNULL, creationflags=GIZLI)
    isaret.write_text("ok", encoding="utf-8")


def bubble_baslat():
    adim("Bubble başlatılıyor...")
    bl = open(BLOG, "a", encoding="utf-8")
    bl.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} ===\n")
    bl.flush()
    p = subprocess.Popen([str(VENV / "Scripts" / "pythonw.exe"), str(UYG / "bubble_baslat.py")], cwd=str(UYG),
                         stdin=subprocess.DEVNULL, stdout=bl, stderr=bl, creationflags=0x00000008 | 0x00000200)
    for _ in range(16):
        time.sleep(0.5)
        if p.poll() is not None:
            break
    kod = p.poll()
    if kod not in (None, 0):
        yaz("Bubble kaydının sonu:\n" + oku(BLOG, 25))
        bitir(f"Bubble açılırken kapandı (kod {kod}). Ayrıntı kayıtta.")
    adim("Bubble açıldı.")


def main():
    try:
        if LOG.exists() and LOG.stat().st_size > 300000:
            LOG.unlink()
    except Exception:
        pass
    _log("=" * 50)
    yaz(f"Bubble kurucu {datetime.now():%Y-%m-%d %H:%M:%S}")
    yaz(f"Windows: {platform.platform()} | kurucu Python: {sys.version.split()[0]} | exe: {sys.executable}")
    yaz(f"Klasör: {KOK}")
    KOK.mkdir(parents=True, exist_ok=True)

    adim("GitHub sürümü kontrol ediliyor...")
    sha = son_surum()
    eski = SHA_DOSYASI.read_text(encoding="utf-8") if SHA_DOSYASI.exists() else ""
    if not UYG.exists() or (sha and sha != eski):
        if sha is None:
            bitir("GitHub'a ulaşılamadı. İnternete bağlanıp tekrar dene.")
        indir_ve_ac(sha)

    tercih = TERCIH.read_text(encoding="utf-8").strip() if TERCIH.exists() else ""
    if tercih not in ("evet", "hayir"):
        if VPY.exists() and calisiyor(VPY):
            tercih = "hayir"  # eski kurulum zaten çalışıyor, sorma
        elif sor("Bubble'ın çalışması için gerekli Python ve paketler kurulsun mu?\n\n"
                 "Evet: Bubble'a özel Python kurulur (bilgisayarda Python olsa da; ona dokunmaz).\n"
                 "Hayır: bilgisayardaki Python kullanılır."):
            tercih = "evet"
        else:
            tercih = "hayir"
    yaz(f"Seçim: {tercih}")

    if tercih == "evet":
        kendi_python_kur()
        py = [str(OWN_PY)]
    else:
        py = python_bul()
        if py is None and not (VPY.exists() and calisiyor(VPY)):
            try:
                TERCIH.unlink()
            except Exception:
                pass
            bitir("Bilgisayarda uygun Python (3.10+, 64 bit) yok. Bubble'ı tekrar aç ve Evet de.")
    TERCIH.write_text(tercih, encoding="utf-8")

    venv_ve_paketler(py)
    kisayol_yap()
    bubble_baslat()


def calis():
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        _log(traceback.format_exc())
        rapor(f"Beklenmeyen hata: {e}")


def arayuz():
    try:
        import tkinter as tk
        from tkinter import ttk
        kok = tk.Tk()
    except Exception:
        calis()
        return
    kok.title("Bubble kurulum")
    kok.geometry("580x330")
    etiket = tk.Label(kok, text="Hazırlanıyor...", font=("Segoe UI", 11, "bold"), anchor="w")
    etiket.pack(fill="x", padx=12, pady=(12, 4))
    bar = ttk.Progressbar(kok, mode="indeterminate")
    bar.pack(fill="x", padx=12)
    bar.start(12)
    metin = tk.Text(kok, height=12, state="disabled", font=("Consolas", 9))
    metin.pack(fill="both", expand=True, padx=12, pady=12)
    bitti = threading.Event()

    def is_():
        try:
            calis()
        except SystemExit:
            pass
        finally:
            bitti.set()

    threading.Thread(target=is_, daemon=True).start()

    def don():
        try:
            while True:
                tur, m = Q.get_nowait()
                if tur == "adim":
                    etiket.config(text=m)
                metin.config(state="normal")
                metin.insert("end", m + "\n")
                metin.see("end")
                metin.config(state="disabled")
        except queue.Empty:
            pass
        if bitti.is_set() and Q.empty():
            kok.destroy()
            return
        kok.after(100, don)

    don()
    kok.mainloop()


if __name__ == "__main__":
    arayuz()

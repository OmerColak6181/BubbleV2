"""Bubble kurucu/başlatıcı (Windows). Bir kez exe yapılır, bir daha değişmez.
Yaptığı: Python yoksa kurar -> Bubble'ı GitHub'dan indirir -> sanal ortam + paketler ->
kısayol -> Bubble'ı başlatır. Her açılışta GitHub'da yeni sürüm varsa önce günceller.
Kişisel veriler repoda değil, ~/.config altında: güncelleme onlara dokunmaz."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

DEPO = "OmerColak6181/BubbleV2"
DAL = "windows"
KOK = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Bubble"
UYG = KOK / "app"
VENV = KOK / "venv"
SHA_DOSYASI = KOK / "surum.txt"
REQ_DOSYASI = KOK / "req.txt"
GIZLI = 0x08000000


def yaz(m):
    print(f"[Bubble] {m}", flush=True)


def calistir(argv, **kw):
    return subprocess.run(argv, capture_output=True, text=True, creationflags=GIZLI, **kw)


def python_bul():
    adaylar = [["py", "-3"], ["python"]]
    adaylar += [[str(p)] for p in sorted((Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python").glob("Python3*/python.exe"), reverse=True)]
    for a in adaylar:
        try:
            r = calistir(a + ["-c", "import sys;print(sys.version_info[:2]>=(3,10) and sys.maxsize>2**32)"])
            if r.returncode == 0 and r.stdout.strip() == "True":
                return a
        except Exception:
            continue
    return None


def python_kur():
    yaz("Python bulunamadı, kuruluyor (winget)...")
    r = subprocess.run(["winget", "install", "-e", "--id", "Python.Python.3.12", "--scope", "user",
                        "--accept-package-agreements", "--accept-source-agreements"])
    if r.returncode != 0:
        yaz("Python kurulamadı. python.org'dan Python 3.12 kurup (Add to PATH işaretli) tekrar aç.")
        input("Kapatmak için Enter...")
        sys.exit(1)


def url_al(url):
    istek = urllib.request.Request(url, headers={"User-Agent": "bubble-kurucu"})
    return urllib.request.urlopen(istek, timeout=30)


def son_surum():
    try:
        with url_al(f"https://api.github.com/repos/{DEPO}/commits/{DAL}") as r:
            return json.load(r)["sha"]
    except Exception:
        return None


def indir_ve_ac(sha):
    yaz("Bubble indiriliyor...")
    gecici = Path(tempfile.mkdtemp(prefix="bubble-"))
    zip_yolu = gecici / "b.zip"
    with url_al(f"https://codeload.github.com/{DEPO}/zip/refs/heads/{DAL}") as r, open(zip_yolu, "wb") as f:
        shutil.copyfileobj(r, f)
    with zipfile.ZipFile(zip_yolu) as z:
        z.extractall(gecici / "x")
    kaynak = next((gecici / "x").iterdir())
    if UYG.exists():
        shutil.rmtree(UYG, ignore_errors=True)
    KOK.mkdir(parents=True, exist_ok=True)
    shutil.move(str(kaynak), str(UYG))
    shutil.rmtree(gecici, ignore_errors=True)
    SHA_DOSYASI.write_text(sha, encoding="utf-8")


def venv_ve_paketler(py):
    vpy = VENV / "Scripts" / "python.exe"
    if not vpy.exists():
        yaz("Sanal ortam kuruluyor...")
        r = calistir(py + ["-m", "venv", str(VENV)])
        if r.returncode != 0:
            yaz("venv kurulamadı: " + r.stderr[-300:])
            input("Enter...")
            sys.exit(1)
    req = UYG / "requirements.txt"
    ozet = hashlib.sha256(req.read_bytes()).hexdigest() if req.exists() else ""
    eski = REQ_DOSYASI.read_text(encoding="utf-8") if REQ_DOSYASI.exists() else ""
    if ozet != eski:
        yaz("Paketler kuruluyor (ilk seferde birkaç dakika sürebilir)...")
        r = subprocess.run([str(vpy), "-m", "pip", "install", "--upgrade", "pip"], creationflags=GIZLI)
        r = subprocess.run([str(vpy), "-m", "pip", "install", "-r", str(req)])
        if r.returncode != 0:
            yaz("Paket kurulumu hata verdi, yukarıdaki satırlara bak.")
            input("Enter...")
            sys.exit(1)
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
    subprocess.run(["powershell", "-NoProfile", "-Command", betik], env=env, creationflags=GIZLI)
    isaret.write_text("ok", encoding="utf-8")


def main():
    KOK.mkdir(parents=True, exist_ok=True)
    sha = son_surum()
    eski = SHA_DOSYASI.read_text(encoding="utf-8") if SHA_DOSYASI.exists() else ""
    if not UYG.exists() or (sha and sha != eski):
        if sha is None:
            yaz("GitHub'a ulaşılamadı. İnternete bağlanıp tekrar dene.")
            input("Enter...")
            return
        indir_ve_ac(sha)
    py = python_bul()
    if py is None and not (VENV / "Scripts" / "python.exe").exists():
        python_kur()
        py = python_bul()
        if py is None:
            yaz("Python kuruldu ama bulunamadı. Bilgisayarı yeniden başlatıp tekrar aç.")
            input("Enter...")
            return
    venv_ve_paketler(py)
    kisayol_yap()
    yaz("Bubble başlatılıyor...")
    subprocess.Popen([str(VENV / "Scripts" / "pythonw.exe"), str(UYG / "bubble_baslat.py")], cwd=str(UYG),
                     creationflags=0x00000008 | 0x00000200)
    time.sleep(2)


if __name__ == "__main__":
    main()

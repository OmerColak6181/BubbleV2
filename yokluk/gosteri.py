"""Gerçek Konsole ve Kate açar; fareyi götürüp tıklar, gerçek klavyeyle yazar.
Pencereyi KWin betiğiyle ekranın ortasına koyar (Wayland'da başka yol yok).
Sadece okuma amaçlı komutlar yazılır; silme/sudo/yazma yok."""
import os, queue, random, re, subprocess, sys, threading, time
from evdev import ecodes as e

KOK = os.path.expanduser("~/bubble/yokluk")
NOTDIR = os.path.join(KOK, "notlar")

# Gerçekten yazılan, salt-okunur komutlar (sadece surucu.py tablosundaki karakterler)
KOMUTLAR = [
    "uname -a", "hostnamectl", "lscpu", "free -h", "df -h", "lsblk", "uptime",
    "cat /proc/loadavg", "cat /etc/os-release", "ip -br a", "systemctl --failed",
    "ls -la", "ls /var/log", "date", "nproc", "lsusb", "sensors",
    "journalctl -n 25 --no-pager", "nice -n 19 du -sh /var/log",
    'echo "Sistem taraniyor, her sey yolunda gorunuyor"',
    'echo "Bubble nobet tutuyor, kimse yokken de buradayim"',
    'echo "Disk dolmadan once buyuk klasorlere bakmak lazim"',
]
NOTLAR = [
    "Bubble nobet defteri\n\nBugun bilgisayar sessizdi. Once sistemin durumuna baktim, disk ve bellek normal gorunuyor.\n"
    "Sonra klonlarla labirentte kovalamaca oynadim, bir iki kere yakalandim ama sonunda kacmayi basardim.\n"
    "Yarin ilk is olarak sunucu kayitlarini gozden gecirmeyi dusunuyorum.\n",
    "Yapilacaklar listesi:\n- diskte yer acmak icin buyuk klasorleri kontrol et\n- kayitlarda hata var mi bak\n"
    "- yeni ses seceneklerini dene\n- gozleri biraz daha canli yap\n- labirente bir klon daha ekle\n",
    "Fikirler ve notlar\n\n1. Kenardan bakan gozler sana arada bir goz kirpsin.\n"
    "2. Labirentte klonlar daha akilli davransin, birbirlerini kollasinlar.\n"
    "3. Terminalde gunluk bir ozet yazdirip raporun icine koymak guzel olur.\n"
    "4. Ekrana kucuk resimler cizmek eglenceli olabilir.\n",
    "Sunucu durumu\n\nHer sey yolunda gorunuyor ama yine de duzenli kontrol etmek lazim.\n"
    "Ozellikle disk doluluguna ve calisan servislere dikkat etmeli.\n"
    "Bir sorun cikarsa ilk bakilacak yer sistem kayitlari ve hatali servis listesi.\n",
]

BETIK = r'''
var HEDEF = "HEDEFSINIF";
var yapildi = false;
function duzenle(w) {
  if (yapildi || !w) return;
  var sinif = String(w.resourceClass || "").toLowerCase();
  if (sinif.indexOf(HEDEF) < 0) return;
  var a = null;
  try { a = workspace.clientArea(KWin.PlacementArea, w); } catch (e1) {}
  if (!a || !a.width) { try { a = workspace.clientArea(KWin.PlacementArea, workspace.activeScreen, workspace.currentDesktop); } catch (e2) {} }
  if (!a || !a.width) { var s = workspace.virtualScreenSize; a = {x: 0, y: 0, width: s.width, height: s.height}; }
  var gw = a.width * 0.7, gh = a.height * 0.72;
  var g = {x: a.x + (a.width - gw) / 2, y: a.y + (a.height - gh) / 2, width: gw, height: gh};
  if (w.frameGeometry !== undefined) { w.frameGeometry = g; } else { w.geometry = g; }
  if (workspace.activeWindow !== undefined) { workspace.activeWindow = w; } else { workspace.activeClient = w; }
  yapildi = true;
}
if (workspace.windowAdded) { workspace.windowAdded.connect(duzenle); } else { workspace.clientAdded.connect(duzenle); }
'''


def _gdbus(yontem, *arg, yol="/Scripting", arayuz="org.kde.kwin.Scripting"):
    try:
        r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", yol,
                            "--method", f"{arayuz}.{yontem}", *arg],
                           capture_output=True, text=True, timeout=5)
        return r.returncode, r.stdout
    except Exception:
        return 1, ""


def betikAc(hedef):
    """Yeni açılacak pencereyi ortalayan KWin betiğini yükler. Dönüş: betik adı (ya da None)."""
    os.makedirs(KOK, exist_ok=True)
    yol = os.path.join(KOK, f"kwin-{hedef}.js")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(BETIK.replace("HEDEFSINIF", hedef))
    ad = f"bubble-yokluk-{hedef}"
    _gdbus("unloadScript", ad)
    kod, cikti = _gdbus("loadScript", yol, ad)
    m = re.search(r"(\d+)", cikti or "")
    if kod != 0 or not m:
        return None
    sid = m.group(1)
    if _gdbus("start")[0] != 0:
        if _gdbus("run", yol=f"/Scripting/Script{sid}", arayuz="org.kde.kwin.Script")[0] != 0:
            _gdbus("run", yol=f"/{sid}", arayuz="org.kde.kwin.Script")
    return ad


def betikKapat(ad):
    if ad:
        _gdbus("unloadScript", ad)


def bilgiTopla():
    """Gerçek sistem bilgisini sessizce toplar (rapor için)."""
    o = []
    try:
        s = subprocess.run(["df", "-h", "/"], capture_output=True, text=True, timeout=5).stdout.splitlines()[-1].split()
        o.append(f"Disk %{s[4].rstrip('%')} dolu")
    except Exception:
        pass
    try:
        m = subprocess.run(["free", "-h"], capture_output=True, text=True, timeout=5).stdout.splitlines()
        a = [x for x in m if x.startswith("Mem")][0].split()
        o.append(f"RAM {a[2]}/{a[1]}")
    except Exception:
        pass
    try:
        o.append("yük " + open("/proc/loadavg").read().split()[0])
    except Exception:
        pass
    try:
        n = subprocess.run(["systemctl", "--failed", "--no-legend", "--plain"], capture_output=True,
                           text=True, timeout=5).stdout.strip().splitlines()
        o.append(f"{len(n)} hatalı servis" if n else "hatalı servis yok")
    except Exception:
        pass
    return o


def _kapat(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(3)
        except Exception:
            p.kill()


def _ac(suruc, dur, komut, hedef):
    """Pencereyi aç, ortalansın, fareyle üstüne gidip tıkla. Dönüş: süreç ya da None."""
    ad = betikAc(hedef)
    try:
        p = subprocess.Popen(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        betikKapat(ad)
        return None, None
    dur.wait(2.5)
    if dur.is_set():
        return p, ad
    suruc.isinla(0.5 + random.uniform(-.03, .03), 0.5 + random.uniform(-.03, .03), dur=dur)
    suruc.tikla()
    dur.wait(0.8)
    return p, ad


def terminalGosterisi(suruc, dur, mod=None):
    p, ad = _ac(suruc, dur, ["konsole", "--separate", "--nofork"], "konsole")
    if p is None:
        return
    try:
        for i, c in enumerate(random.sample(KOMUTLAR, random.randint(5, 8))):
            if dur.is_set() or not suruc.yaz(c + "\n", dur=dur, hiz=random.uniform(.8, 1.1)):
                return
            dur.wait(random.uniform(3, 7))
            if i % 3 == 2 and not dur.is_set():
                suruc.yaz("clear\n", dur=dur)
                dur.wait(1)
        if mod:
            for b in bilgiTopla():
                mod.bilgi(b)
        if not dur.is_set():
            suruc.yaz("exit\n", dur=dur)
            for n in range(20):
                if p.poll() is not None:
                    break
                dur.wait(0.2)
    finally:
        _kapat(p)
        betikKapat(ad)


def yazmaGosterisi(suruc, dur, mod=None):
    os.makedirs(NOTDIR, exist_ok=True)
    dosya = os.path.join(NOTDIR, time.strftime("not-%Y%m%d-%H%M%S.txt"))
    p, ad = _ac(suruc, dur, ["kate", "-n", dosya], "kate")
    if p is None:
        return
    try:
        if not suruc.yaz(random.choice(NOTLAR), dur=dur, hiz=random.uniform(.9, 1.2), hata=0.015):
            return
        dur.wait(random.uniform(2, 4))
        if dur.is_set():
            return
        suruc.tus(e.KEY_S, e.KEY_LEFTCTRL)      # kaydet
        dur.wait(1.5)
        suruc.tus(e.KEY_Q, e.KEY_LEFTCTRL)      # Kate'i kapat
        if mod:
            mod.bilgi("not kaydettim: " + os.path.basename(dosya))
        for n in range(20):
            if p.poll() is not None:
                break
            dur.wait(0.2)
    finally:
        _kapat(p)
        betikKapat(ad)


def cizimGosterisi(suruc, dur, mod=None):
    """cizim.py penceresini açar; Bubble paletten renk seçip sürükleyerek resmi boyar."""
    yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cizim.py")
    ad = betikAc("bubblecizim")
    p = subprocess.Popen([sys.executable, yol], stdout=subprocess.PIPE, text=True)
    q = queue.Queue()

    def oku():
        for s in p.stdout:
            q.put(s.strip())
        q.put(None)
    threading.Thread(target=oku, daemon=True).start()

    def al(zaman):
        t = time.time()
        while time.time() - t < zaman and not dur.is_set():
            try:
                return q.get(timeout=0.3)
            except queue.Empty:
                continue
        return "HATA"
    konu, plan, cizdi = "", [], 0
    try:
        while True:                                  # 1) resim hazır, kalibrasyon noktası
            s = al(60)
            if s is None or s.startswith("HATA"):
                return
            a = s.split()
            if a and a[0] == "KONU":
                konu = " ".join(a[1:])
            elif a and a[0] == "KAL":
                suruc.isinla(float(a[1]), float(a[2]), dur=dur)
                break
        while True:                                  # 2) çizim planı
            s = al(20)
            if s is None or s.startswith("HATA"):
                return
            a = s.split()
            if a and a[0] == "SON":
                break
            if a and a[0] == "RENK":
                plan.append(("renk", [float(a[2]), float(a[3])]))
            elif a and a[0] == "CIZGI":
                plan.append(("cizgi", [float(x) for x in a[2:7]]))
        for tip, a in plan:                          # 3) boya
            if dur.is_set():
                return
            if tip == "renk":
                suruc.isinla(a[0], a[1], dur=dur)
                suruc.tikla()
                continue
            suruc.isinla(a[0], a[1], sure=random.uniform(.07, .16), dur=dur)
            suruc.bas()
            try:
                time.sleep(0.03)
                suruc.dogru(a[2], a[3], 0.04 + a[4] * 0.012, dur=dur)
            finally:
                suruc.birak()
            cizdi += 1
        dur.wait(3)
        for n in range(30):
            if p.poll() is not None:
                break
            dur.wait(0.2)
    finally:
        _kapat(p)
        betikKapat(ad)
        if mod and cizdi:
            mod.bilgi(f"resim çizdim: {konu} (galeri: ~/bubble/yokluk/galeri)")

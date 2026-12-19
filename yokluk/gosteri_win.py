"""Windows gösterileri (gosteri.py'nin karşılığı). KWin/Konsole/Kate yok:
terminal ve not defteri gösterisi Bubble'ın kendi pencerelerinde (terminal.py) yapılır;
komutlar SAHTEDİR, gerçek hiçbir komut çalışmaz. Resim çizme cizim.py'yi aynen kullanır."""
import os
import queue
import random
import subprocess
import sys
import threading
import time

from yokluk import surucu_win as sw

KOK = os.path.dirname(os.path.abspath(__file__))
KOMUTLAR = ["df -h", "free -h", "uptime", "sensors", "systemctl --failed", "lsblk",
            "ip -br a", "date", "uname -a", "cat /proc/loadavg"]
NOTLAR = [
    "Bubble nobet defteri\n\nBugun bilgisayar sessizdi. Once sistemin durumuna baktim.\n"
    "Sonra klonlarla labirentte kovalamaca oynadim, sonunda kacmayi basardim.\n",
    "Yapilacaklar listesi:\n- diskte yer acmak icin buyuk klasorleri kontrol et\n"
    "- yeni ses seceneklerini dene\n- labirente bir klon daha ekle\n",
    "Fikirler ve notlar\n\n1. Kenardan bakan gozler sana arada bir goz kirpsin.\n"
    "2. Klonlar birbirlerini kollasin.\n3. Ekrana kucuk resimler cizmek eglenceli olabilir.\n",
]


def _kapat(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(3)
        except Exception:
            p.kill()


def _pencere(mod, dur):
    """terminal.py penceresini açar, HAZIR gelene kadar bekler. Hazır değilse None (yazı yazılmaz)."""
    p = subprocess.Popen([sys.executable, os.path.join(KOK, "terminal.py"), mod],
                         stdout=subprocess.PIPE, text=True)
    hazir = threading.Event()

    def oku():
        for s in p.stdout:
            if s.strip() == "HAZIR":
                hazir.set()
    threading.Thread(target=oku, daemon=True).start()
    for _ in range(100):
        if hazir.is_set() or dur.is_set() or p.poll() is not None:
            break
        time.sleep(0.1)
    if not hazir.is_set() or p.poll() is not None:
        _kapat(p)
        return None
    return p


def _odaklan(suruc, dur):
    suruc.isinla(0.5 + random.uniform(-.03, .03), 0.5 + random.uniform(-.03, .03), dur=dur)
    suruc.tikla()
    dur.wait(0.8)


def terminalGosterisi(suruc, dur, mod=None):
    p = _pencere("terminal", dur)
    if p is None:
        return
    try:
        _odaklan(suruc, dur)
        for i, c in enumerate(random.sample(KOMUTLAR, random.randint(4, 6))):
            if dur.is_set() or p.poll() is not None or not suruc.yaz(c + "\n", dur=dur, hiz=random.uniform(.8, 1.1)):
                return
            dur.wait(random.uniform(3, 6))
        if mod:
            mod.bilgi("terminal gösterisi yaptım")
        if not dur.is_set():
            suruc.tus(sw.VK_ESCAPE)
            for _ in range(20):
                if p.poll() is not None:
                    break
                dur.wait(0.2)
    finally:
        _kapat(p)


def yazmaGosterisi(suruc, dur, mod=None):
    p = _pencere("defter", dur)
    if p is None:
        return
    try:
        _odaklan(suruc, dur)
        if not suruc.yaz(random.choice(NOTLAR), dur=dur, hiz=random.uniform(.9, 1.2), hata=0.015):
            return
        dur.wait(random.uniform(2, 4))
        if mod:
            mod.bilgi("not yazdım (kaydedilmedi, sadece gösteri)")
        if not dur.is_set():
            suruc.tus(sw.VK_ESCAPE)
            for _ in range(20):
                if p.poll() is not None:
                    break
                dur.wait(0.2)
    finally:
        _kapat(p)


def cizimGosterisi(suruc, dur, mod=None):
    """cizim.py penceresini açar; Bubble paletten renk seçip sürükleyerek resmi boyar."""
    p = subprocess.Popen([sys.executable, os.path.join(KOK, "cizim.py")], stdout=subprocess.PIPE, text=True)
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
        while True:
            s = al(60)
            if s is None or s.startswith("HATA"):
                return
            a = s.split()
            if a and a[0] == "KONU":
                konu = " ".join(a[1:])
            elif a and a[0] == "KAL":
                suruc.isinla(float(a[1]), float(a[2]), dur=dur)
                break
        while True:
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
        for tip, a in plan:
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
        for _ in range(30):
            if p.poll() is not None:
                break
            dur.wait(0.2)
    finally:
        _kapat(p)
        if mod and cizdi:
            mod.bilgi(f"resim çizdim: {konu} (galeri: ~/bubble/yokluk/galeri)")

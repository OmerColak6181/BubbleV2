"""Bubble'ın yazma gösterisi penceresi (tam ekran, kendi çizimi).
  python3 terminal.py terminal   -> sahte Konsole; hiçbir komut gerçekten çalışmaz, çıktılar uydurma
  python3 terminal.py defter     -> not defteri; yazılanı sadece gösterir
Bubble gerçek klavyeyi (uinput) sürer, pencere yazılanı gösterir.
Stdout: 'HAZIR', 'BILGI ...'"""
import random, sys, time
from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QPainter, QColor, QFont, QFontMetrics
from PyQt6.QtWidgets import QApplication, QWidget

IZINLI = ["df -h", "free -h", "uptime", "sensors", "systemctl --failed", "lsblk",
          "ip -br a", "date", "uname -a", "cat /proc/loadavg"]
PROMPT = "bubble@lab:~$ "

# ---- SAHTE ÇIKTILAR: gerçek komut ÇALIŞMAZ, hiçbir gerçek bilgi yazılmaz ----
ADLAR = ["gateway", "nas-01", "cam-kapi", "priz-salon", "tv-oda", "yazici-lab", "sunucu-02",
         "laptop-dev", "telefon-a1", "kamera-bahce", "iot-hub", "rpi-node"]
PORTLAR = [(22, "ssh"), (53, "domain"), (80, "http"), (443, "https"), (445, "microsoft-ds"),
           (554, "rtsp"), (1883, "mqtt"), (5000, "upnp"), (8080, "http-proxy"), (9100, "jetdirect")]


def _mac():
    return ":".join(f"{random.randint(0, 255):02X}" for _ in range(6))


def _hostlar(n):
    son = random.sample(range(2, 250), n)
    return [f"192.168.1.{x}" for x in sorted(son)]


def _nmap(cmd):
    hedef = cmd.split()[-1] if len(cmd.split()) > 1 and not cmd.split()[-1].startswith("-") else "192.168.1.0/24"
    n = random.randint(5, 8)
    L = [f"Starting Nmap 7.94 ( https://nmap.org ) at {time.strftime('%Y-%m-%d %H:%M')}",
         f"Initiating ARP Ping Scan against {hedef} [256 hosts]",
         "Completed ARP Ping Scan, 256 hosts scanned", "Initiating SYN Stealth Scan",
         "Scanning %d hosts [1000 ports/host]" % n, ""]
    for ip in _hostlar(n):
        L += [f"Nmap scan report for {random.choice(ADLAR)} ({ip})",
              f"Host is up ({random.uniform(0.0004, 0.02):.4f}s latency)."]
        L.append("PORT      STATE SERVICE")
        for p, sv in sorted(random.sample(PORTLAR, random.randint(1, 4))):
            L.append(f"{str(p) + '/tcp':<9} open  {sv}")
        L += [f"MAC Address: {_mac()}", ""]
    L.append(f"Nmap done: 256 IP addresses ({n} hosts up) scanned in {random.uniform(2.5, 9):.2f} seconds")
    return L


def _arpscan(cmd):
    L = ["Interface: wlan0, type: EN10MB, MAC: " + _mac(), "Starting arp-scan 1.10.0 with 256 hosts"]
    L += [f"{ip}\t{_mac().lower()}\t{random.choice(ADLAR)}" for ip in _hostlar(random.randint(5, 8))]
    L += ["", "8 packets received by filter, 0 packets dropped by kernel", "Ending arp-scan: 256 hosts scanned"]
    return L


def _ping(cmd):
    h = cmd.split()[-1] if len(cmd.split()) > 1 else "192.168.1.1"
    L = [f"PING {h} ({h}) 56(84) bytes of data."]
    for i in range(1, 6):
        L.append(f"64 bytes from {h}: icmp_seq={i} ttl=64 time={random.uniform(0.4, 3):.2f} ms")
    L += ["", f"--- {h} ping statistics ---", "5 packets transmitted, 5 received, 0% packet loss, time 4006ms"]
    return L


def _trace(cmd):
    h = cmd.split()[-1] if len(cmd.split()) > 1 else "10.0.0.1"
    L = [f"traceroute to {h}, 30 hops max, 60 byte packets"]
    for i in range(1, random.randint(5, 8)):
        L.append(f"{i:>2}  10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}  "
                 f"{random.uniform(0.5, 40):.3f} ms  {random.uniform(0.5, 40):.3f} ms")
    return L


def _sabit(satirlar):
    return lambda cmd: list(satirlar)


SABIT = {
    "df -h": _sabit(["Filesystem      Size  Used Avail Use% Mounted on",
                     "/dev/nvme0n1p2  466G  213G  230G  48% /", "tmpfs           7.8G  1.2M  7.8G   1% /run",
                     "/dev/sda1       932G  411G  521G  45% /data"]),
    "free -h": _sabit(["               total        used        free      shared  buff/cache   available",
                       "Mem:            15Gi       5.1Gi       4.8Gi       312Mi       5.4Gi       9.9Gi",
                       "Swap:          4.0Gi          0B       4.0Gi"]),
    "uptime": _sabit([" 14:07:22 up 3 days,  2:41,  1 user,  load average: 0.42, 0.51, 0.47"]),
    "sensors": _sabit(["coretemp-isa-0000", "Package id 0:  +46.0°C  (high = +100.0°C)",
                       "Core 0:        +44.0°C", "Core 1:        +45.0°C", "nvme-pci-0100", "Composite:    +38.9°C"]),
    "systemctl --failed": _sabit(["0 loaded units listed."]),
    "lsblk": _sabit(["NAME        MAJ:MIN RM   SIZE RO TYPE MOUNTPOINTS", "sda           8:0    0 931.5G  0 disk",
                     "└─sda1        8:1    0 931.5G  0 part /data", "nvme0n1     259:0    0 465.8G  0 disk",
                     "├─nvme0n1p1 259:1    0   512M  0 part /boot/efi", "└─nvme0n1p2 259:2    0 465.3G  0 part /"]),
    "ip -br a": _sabit(["lo      UNKNOWN  127.0.0.1/8", "wlan0   UP       192.168.1.42/24"]),
    "date": lambda cmd: [time.strftime("%a %d %b %Y %H:%M:%S")],
    "uname -a": _sabit(["Linux lab 6.8.0-generic #1 SMP PREEMPT_DYNAMIC x86_64 GNU/Linux"]),
    "cat /proc/loadavg": _sabit(["0.42 0.51 0.47 1/612 20931"]),
}
ONEK = [("nmap", _nmap), ("sudo nmap", _nmap), ("arp-scan", _arpscan), ("sudo arp-scan", _arpscan),
        ("ping", _ping), ("traceroute", _trace)]


def sahte_cikti(cmd):
    if cmd in SABIT:
        return SABIT[cmd](cmd)
    for on, f in ONEK:
        if cmd == on or cmd.startswith(on + " "):
            return f(cmd)
    return None



def yaz(m):
    try:
        print(m, flush=True)
    except (BrokenPipeError, OSError):
        QApplication.quit()


class Pencere(QWidget):
    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        self.cikti, self.satir, self.kuyruk = [], "", []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setGeometry(QApplication.primaryScreen().geometry())
        self.font = QFont("Monospace", 15)
        self.font.setStyleHint(QFont.StyleHint.TypeWriter)
        if mod == "defter":
            self.cikti = []
        self.t0 = time.time()
        zm = QTimer(self)
        zm.timeout.connect(self.update)
        zm.start(400)                      # imleç yanıp sönsün, düşük CPU
        ak = QTimer(self)
        ak.timeout.connect(self.akit)
        ak.start(55)   # çıktı satır satır aksın
        QTimer.singleShot(240000, QApplication.quit)   # öksüz kalırsa kendi kapansın
        self.showFullScreen()
        QTimer.singleShot(1000, lambda: yaz("HAZIR"))

    def keyPressEvent(self, e):
        k, t = e.key(), e.text()
        if k == Qt.Key.Key_Escape:
            QApplication.quit()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.enter()
        elif k == Qt.Key.Key_Backspace:
            self.satir = self.satir[:-1]
        elif t and t.isprintable():
            self.satir += t
        self.update()

    def enter(self):
        if self.mod == "defter":
            self.cikti.append(self.satir)
            self.satir = ""
            return
        cmd = self.satir.strip()
        self.kuyruk.append(PROMPT + self.satir)
        self.satir = ""
        if not cmd:
            return
        c = sahte_cikti(cmd)
        if c is None:
            c = [f"bash: {cmd.split()[0]}: komut bulunamadı"]
        self.kuyruk += c

    def akit(self):
        if self.kuyruk:
            self.cikti.append(self.kuyruk.pop(0))
            self.cikti = self.cikti[-300:]
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setFont(self.font)
        defter = self.mod == "defter"
        p.fillRect(self.rect(), QColor("#1b1b24" if defter else "#0c0c10"))
        fm = QFontMetrics(self.font)
        lh = fm.height() + 4
        ust = 60 if defter else 20
        if defter:
            p.fillRect(0, 0, self.width(), 40, QColor("#FF6B35"))
            p.setPen(QColor("#1b1b24"))
            p.drawText(16, 28, "Notlar  —  taslak.txt")
        satirlar = list(self.cikti) + [(self.satir if defter else PROMPT + self.satir)]
        nmax = max(1, (self.height() - ust - 20) // lh)
        satirlar = satirlar[-nmax:]
        for i, s in enumerate(satirlar):
            renk = "#e8e8f0" if defter else ("#FF8A57" if s.startswith("bubble@") else "#c9d1d9")
            p.setPen(QColor(renk))
            p.drawText(24, ust + (i + 1) * lh, s)
        son = satirlar[-1]
        cx = 24 + fm.horizontalAdvance(son)
        if int((time.time() - self.t0) * 2.5) % 2 == 0:
            p.fillRect(QRectF(cx + 2, ust + len(satirlar) * lh - fm.ascent(), 10, fm.height()),
                       QColor("#FF6B35"))


def main():
    mod = sys.argv[1] if len(sys.argv) > 1 else "terminal"
    app = QApplication(sys.argv)
    pencere = Pencere(mod)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

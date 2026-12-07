"""Bubble ritim modu: müzik çalıyorsa kulaklık tak + vuruşa göre hareket et.

- Müzik/video ayrımı: playerctl (MPRIS) ile çalan şeyin adresine/oynatıcısına bakar.
  Sadece OKUR, müzik sunucusuna dokunmaz.
- Vuruş: parec ile ses çıkışının monitörünü dinler (sadece müzik varken), bas enerjisi.
- Gereken: playerctl, parec (pulseaudio-utils), numpy.
- Kapatmak için: BUBBLE_RITIM=0
- Müzik sayılacak adresleri artırmak için: RITIM_MUZIK_ADRESLERI="regex"
"""
import os
import re
import subprocess
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal

MUZIK_ADRES = re.compile(
    os.environ.get(
        "RITIM_MUZIK_ADRESLERI",
        r":3000|music\.youtube\.com|spotify|soundcloud|deezer|youtube-music",
    ),
    re.I,
)
MUZIK_OYNATICI = {"spotify", "elisa", "strawberry", "rhythmbox", "lollypop",
                  "audacious", "clementine", "amarok", "cmus", "deadbeef"}
YOKLAMA_SN = 2.0


def _calan_muzik_var_mi():
    """MPRIS: 'Playing' durumundaki oynatıcılardan biri müzikse True."""
    try:
        cikti = subprocess.run(
            ["playerctl", "-a", "metadata", "--format",
             "{{status}}|{{playerName}}|{{xesam:url}}|{{title}}"],
            capture_output=True, text=True, timeout=3,
        ).stdout
    except Exception:
        return False
    for satir in cikti.splitlines():
        parca = satir.split("|", 3)
        if len(parca) < 4 or parca[0] != "Playing":
            continue
        oynatici = parca[1].split(".")[0].lower()
        if oynatici in MUZIK_OYNATICI:
            return True
        if MUZIK_ADRES.search(parca[2]):
            return True
    return False


class RitimIzleyici(QObject):
    muzik_degisti = pyqtSignal(bool)
    vurus = pyqtSignal(float)

    def __init__(self, web_view, parent=None):
        super().__init__(parent)
        self._view = web_view
        self._calisiyor = False
        self._muzik = False
        self._parec = None
        self.muzik_degisti.connect(self._js_muzik)
        self.vurus.connect(self._js_vurus)

    # ---- JS köprüsü ----
    def _js(self, kod):
        try:
            self._view.page().runJavaScript(kod)
        except Exception:
            pass

    def _js_muzik(self, acik):
        self._js("window.bubble && window.bubble.setMusic(%s)" % ("true" if acik else "false"))

    def _js_vurus(self, guc):
        self._js("window.bubble && window.bubble.beat(%.2f)" % guc)

    # ---- yaşam döngüsü ----
    def baslat(self):
        if os.environ.get("BUBBLE_RITIM") == "0" or self._calisiyor:
            return
        self._calisiyor = True
        threading.Thread(target=self._dongu, daemon=True).start()

    def durdur(self):
        self._calisiyor = False
        self._parec_kapat()

    def _dongu(self):
        while self._calisiyor:
            muzik = _calan_muzik_var_mi()
            if muzik != self._muzik:
                self._muzik = muzik
                self.muzik_degisti.emit(muzik)
                if muzik:
                    threading.Thread(target=self._dinle, daemon=True).start()
            time.sleep(YOKLAMA_SN)

    def _parec_kapat(self):
        p, self._parec = self._parec, None
        if p:
            try:
                p.terminate()
            except Exception:
                pass

    # ---- vuruş yakalama ----
    def _dinle(self):
        try:
            import numpy as np
        except Exception:
            return
        RATE, N = 22050, 1024
        try:
            self._parec = subprocess.Popen(
                ["parec", "-d", "@DEFAULT_MONITOR@", "--format=s16le",
                 "--rate=%d" % RATE, "--channels=1", "--latency-msec=30"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
        except Exception:
            return
        p = self._parec
        pencere = np.hanning(N)
        frekans = np.fft.rfftfreq(N, 1.0 / RATE)
        bas = (frekans >= 40) & (frekans <= 150)
        gecmis, son, es = [], 0.0, 0.0
        while self._calisiyor and self._muzik and p.poll() is None:
            ham = p.stdout.read(N * 2)
            if len(ham) < N * 2:
                break
            x = np.frombuffer(ham, dtype=np.int16).astype(np.float32) / 32768.0
            e = float(np.sum(np.abs(np.fft.rfft(x * pencere))[bas] ** 2))
            es = 0.5 * es + 0.5 * e
            e = es
            gecmis.append(e)
            if len(gecmis) > 22:  # ~1 sn
                gecmis.pop(0)
            ort = sum(gecmis) / len(gecmis)
            simdi = time.time()
            if len(gecmis) > 8 and e > ort * 1.6 and e > 0.5 and simdi - son > 0.4:
                son = simdi
                self.vurus.emit(min(1.0, max(0.35, (e / ort - 1.2) / 1.2)))
        if self._parec is p:
            self._parec_kapat()

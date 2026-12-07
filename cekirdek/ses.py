"""Bubble ses modülü (edge-tts). Metni cümle cümle sese çevirip çalar.

Kullanım:
    from cekirdek.ses import Ses
    ses = Ses(konusuyor_degisti=lambda b: print("konuşuyor:", b))
    ses.konus("Merhaba, ben Bubble.")
    ses.sustur()

Test:  python3 ses.py "Merhaba, ben Bubble."
Ayar (ortam değişkeni):
    BUBBLE_SES=0            sesi kapatır
    BUBBLE_SES_SES=...      varsayılan tr-TR-EmelNeural (erkek: tr-TR-AhmetNeural)
    BUBBLE_SES_HIZ=+0%      örn. +10% veya -10%
"""
import asyncio
import hashlib
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading

VARSAYILAN_SES = os.environ.get("BUBBLE_SES_SES", "tr-TR-EmelNeural")
HIZ = os.environ.get("BUBBLE_SES_HIZ", "+0%")
ACIK = os.environ.get("BUBBLE_SES", "1") != "0"
ONBELLEK = os.path.expanduser("~/.cache/bubble-ses")
ONBELLEK_MAX_KARAKTER = 40  # sadece kısa cümleler saklanır
BITTI = object()


# Yazıda doğru, konuşmada farklı okunacak kelimeler: "yazılış": "okunuş"
TELAFFUZ = {
    "bubble": "Babıl",
}


def _telaffuz(metin):
    for yazilis, okunus in TELAFFUZ.items():
        metin = re.sub(rf"\b{re.escape(yazilis)}", okunus, metin, flags=re.I)
    return metin


def _temizle(metin):
    metin = re.sub(r"```.*?```", " ", metin, flags=re.S)
    metin = re.sub(r"`([^`]*)`", r"\1", metin)
    metin = re.sub(r"https?://\S+", " ", metin)
    metin = re.sub(r"[*_#>~|]+", " ", metin)
    metin = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", " ", metin)
    return _telaffuz(re.sub(r"\s+", " ", metin).strip())


def _cumlelere_bol(metin):
    parcalar = re.split(r"(?<=[.!?…])\s+|\n+", metin)
    return [p.strip() for p in parcalar if p and p.strip()]


def _oynat_komutu(dosya):
    """(argv, env) döner; oynatıcı yoksa None. Windows'ta ffplay/mpv yoksa PowerShell MediaPlayer."""
    k = _oynatici()
    if k:
        return k + [dosya], None
    if os.name == "nt":
        betik = ("Add-Type -AssemblyName presentationCore;$p=New-Object System.Windows.Media.MediaPlayer;"
                 "$p.Open([uri]$env:BUBBLE_MP3);$t=0;"
                 "while(-not $p.NaturalDuration.HasTimeSpan -and $t -lt 50){Start-Sleep -m 100;$t++};$p.Play();"
                 "if($p.NaturalDuration.HasTimeSpan){Start-Sleep -m ([int]$p.NaturalDuration.TimeSpan.TotalMilliseconds+300)};$p.Close()")
        env = dict(os.environ)
        env["BUBBLE_MP3"] = dosya
        return ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", betik], env
    return None


def _oynatici():
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
    if shutil.which("mpv"):
        return ["mpv", "--no-video", "--really-quiet"]
    return None


class Ses:
    def __init__(self, konusuyor_degisti=None, ses=VARSAYILAN_SES, hiz=HIZ):
        self.ses = ses
        self.hiz = hiz
        self.konusuyor_degisti = konusuyor_degisti
        self.aktif = ACIK
        self._uretim = queue.Queue()  # (metin) bekleyenler
        self._hazir = queue.Queue(maxsize=2)  # (dosya, silinsin_mi) çalınacaklar
        self._nesil = 0  # sustur() çağrılınca artar, eski işler çöpe gider
        self._proc = None
        self._kilit = threading.Lock()
        self._konusuyor = False
        os.makedirs(ONBELLEK, exist_ok=True)
        self._tmp = tempfile.mkdtemp(prefix="bubble-ses-")
        threading.Thread(target=self._uretici, daemon=True).start()
        threading.Thread(target=self._calici, daemon=True).start()

    # ---- dışarıya açık ----
    def konus(self, metin):
        if not self.aktif:
            return
        if _oynat_komutu("x") is None:
            print("[ses] ffplay veya mpv bulunamadı: sudo apt install mpv")
            return
        for cumle in _cumlelere_bol(_temizle(metin or "")):
            self._uretim.put((self._nesil, cumle))

    def sustur(self):
        with self._kilit:
            self._nesil += 1
            for q in (self._uretim, self._hazir):
                try:
                    while True:
                        q.get_nowait()
                except queue.Empty:
                    pass
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()
        self._durum(False)

    # ---- iç işler ----
    def _durum(self, deger):
        if deger != self._konusuyor:
            self._konusuyor = deger
            if self.konusuyor_degisti:
                try:
                    self.konusuyor_degisti(deger)
                except Exception as e:
                    print("[ses] geri çağırma hatası:", e)

    def _dosya_uret(self, cumle):
        anahtar = hashlib.md5(f"{self.ses}|{self.hiz}|{cumle}".encode()).hexdigest()
        onbellek_yolu = os.path.join(ONBELLEK, anahtar + ".mp3")
        if os.path.exists(onbellek_yolu):
            if os.path.getsize(onbellek_yolu) > 500:
                return onbellek_yolu, False
            os.remove(onbellek_yolu)  # bozuk/boş önbellek dosyası
        kisa = len(cumle) <= ONBELLEK_MAX_KARAKTER
        hedef = onbellek_yolu if kisa else os.path.join(self._tmp, anahtar + ".mp3")
        import edge_tts
        try:
            asyncio.run(edge_tts.Communicate(cumle, self.ses, rate=self.hiz).save(hedef))
        except Exception:
            if os.path.exists(hedef):
                os.remove(hedef)
            raise
        if not os.path.exists(hedef) or os.path.getsize(hedef) < 500:
            if os.path.exists(hedef):
                os.remove(hedef)
            raise RuntimeError("edge-tts boş ses dosyası üretti (internet/servis sorunu olabilir)")
        return hedef, not kisa

    def _uretici(self):
        while True:
            nesil, cumle = self._uretim.get()
            if nesil != self._nesil:
                continue
            try:
                dosya, sil = self._dosya_uret(cumle)
            except Exception as e:
                print("[ses] üretim hatası:", e)
                continue
            if nesil != self._nesil:
                continue
            self._hazir.put((nesil, dosya, sil))

    def _calici(self):
        while True:
            try:
                nesil, dosya, sil = self._hazir.get(timeout=0.6)
            except queue.Empty:
                if self._uretim.empty() and self._hazir.empty():
                    self._durum(False)
                continue
            if nesil != self._nesil:
                continue
            oyn = _oynat_komutu(dosya)
            if oyn is None:
                continue
            self._durum(True)
            try:
                self._proc = subprocess.Popen(
                    oyn[0], env=oyn[1],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=0x08000000 if os.name == "nt" else 0,
                )
                self._proc.wait()
            except Exception as e:
                print("[ses] oynatma hatası:", e)
            if sil:
                try:
                    os.remove(dosya)
                except OSError:
                    pass


if __name__ == "__main__":
    import sys
    import time

    s = Ses(konusuyor_degisti=lambda b: print("konuşuyor:", b))
    s.konus(" ".join(sys.argv[1:]) or "Merhaba, ben Bubble. Sesim geldi mi?")
    time.sleep(1)
    while s._konusuyor or not s._uretim.empty() or not s._hazir.empty():
        time.sleep(0.3)
    time.sleep(1)

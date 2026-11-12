#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bubble — 3D Hologram Arayüzü
============================
Python + pygame ile gerçek zamanlı, tam ekran, mor temalı holografik
asistan görselleştirmesi. Saf Python 3D projeksiyon matematiği kullanır
(OpenGL gerekmez). Görsel tarafı olduğu gibi korunmuştur - sohbet artık
Bubble'ın GERÇEK çekirdeğine (bubble_baslat.py içindeki HologramSunucu
üzerinden) bağlanıyor, yerel/sahte bir "beyin" yok.

ÇALIŞTIRMA SIRASI ÖNEMLİ: önce `python3 bubble_baslat.py` çalışıyor
olmalı (çekirdek + soket sunucusu orada açılıyor), sonra bu dosya
(genelde bubble_baslat.py küçük Bubble'a tıklayınca/Alt+Space ile
otomatik başlatır, elle çalıştırmana gerek yok).

Çalıştırma (bağımsız test için):
    pip install pygame
    python bubble_hologram.py

Kontroller:
    C / ENTER : Sohbet panelini aç
    ENTER     : Mesajı gönder (panel açıkken)
    BACKSPACE : Karakter sil
    ESC       : Paneli kapat / uygulamadan çık
    SPACE     : Enerji dalgası gönder
    M         : Mail paneli (fare: tıkla = aç, tekerlek = kaydır,
                GERİ düğmesi / ESC / ← = listeye dön)

Gizli test kancaları (geliştirme için):
    BUBBLE_WINDOWED=1    pencere modunda aç (1280x720)
    BUBBLE_AUTOEXIT=N    N kare sonra otomatik çık
    BUBBLE_SKIP_BOOT=1   açılış dizisini atla
    BUBBLE_FORCE_CHAT=1  sohbet paneli açık başla
    BUBBLE_HOLOGRAM_HOST / BUBBLE_HOLOGRAM_PORT
                          çekirdek soket sunucusunun adresi
                          (varsayılan 127.0.0.1:8765)
"""

import os
import sys
import math
import random
import datetime
import json
import queue
import socket
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

# ---------------------------------------------------------------------------
# Yapılandırma
# ---------------------------------------------------------------------------
WINDOWED = os.environ.get("BUBBLE_WINDOWED") == "1"
AUTO_EXIT = int(os.environ.get("BUBBLE_AUTOEXIT", "0"))
SKIP_BOOT = os.environ.get("BUBBLE_SKIP_BOOT") == "1"
FORCE_CHAT = os.environ.get("BUBBLE_FORCE_CHAT") == "1"
SUNUCU_HOST = os.environ.get("BUBBLE_HOLOGRAM_HOST", "127.0.0.1")
SUNUCU_PORT = int(os.environ.get("BUBBLE_HOLOGRAM_PORT", "8765"))

BG            = (6, 3, 16)        # karanlık arka plan
PURPLE        = (168, 96, 255)    # ana mor
PURPLE_BRIGHT = (224, 186, 255)   # parlak mor / beyaza yakın
PURPLE_DIM    = (96, 48, 176)     # koyu mor
PURPLE_DEEP   = (58, 26, 110)     # çok koyu mor
MAGENTA       = (255, 96, 226)    # vurgu
WHITE         = (240, 236, 255)
# Panel/metin tonları (tema.py bunları temaya göre değiştirir; aşağıdakiler eski mor yedek)
PANEL         = (12, 6, 30)
INPUT         = (6, 3, 18)
SOLUK         = (176, 160, 205)
SOLUK2        = (140, 126, 170)
ETIKET        = (140, 120, 200)
METIN2        = (216, 206, 245)
KARARTMA      = (2, 0, 10)


def _tema_modulu():
    """arayuz/tema.py'yi dosya yoluyla yükler (arayuz paketini import etmeden)."""
    import importlib.util
    yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arayuz", "tema.py")
    spec = importlib.util.spec_from_file_location("bubble_tema", yol)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tema_uygula():
    """Seçili temanın renklerini yukarıdaki sabitlere yazar. Hata olursa eski renkler kalır."""
    try:
        renkler = _tema_modulu().hologram_renkleri()
    except Exception as hata:
        print(f"[hologram] tema yüklenemedi, eski renkler kullanılıyor: {hata}")
        return
    globals().update(renkler)


def _tema_damga():
    try:
        return _tema_modulu().damga()
    except Exception:
        return 0.0


tema_uygula()

FPS = 60

BOOT_LINES = [
    (0.0, "B.U.B.B.L.E ÇEKİRDEK BAŞLATILIYOR"),
    (0.5, "KUANTUM BELLEK HARİTALANIYOR .......... TAMAM"),
    (1.1, "HOLOGRAM PROJEKSİYON KALİBRASYONU ..... TAMAM"),
    (1.7, "NÖRAL ARAYÜZ SENKRONİZASYONU .......... %100"),
    (2.4, "TÜM SİSTEMLER ÇEVRİMİÇİ"),
]
BOOT_DUR = 3.3


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------
# Hologramda dönen parçacık için hazır renkler (ad, RGB) - istenirse sohbetten #rrggbb de verilebilir
MAIL_RENKLERI = [
    ("kırmızı", (255, 60, 60)), ("turuncu", (255, 150, 50)), ("sarı", (255, 214, 92)),
    ("yeşil", (70, 230, 120)), ("turkuaz", (60, 230, 230)), ("mavi", (70, 140, 255)),
    ("pembe", (255, 96, 226)), ("beyaz", (240, 236, 255)),
]


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def blend(c1, c2, t):
    """c1 -> c2 renk geçişi (t: 0..1)."""
    t = clamp(t, 0.0, 1.0)
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


# --- 3D döndürme yardımcıları (önceden hesaplanmış sin/cos ile) -------------
def rot_x(p, s, c):
    return (p[0], p[1] * c - p[2] * s, p[1] * s + p[2] * c)


def rot_y(p, s, c):
    return (p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c)


def rot_z(p, s, c):
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c, p[2])


def make_radial_sprite(size, color, alpha_func):
    """Halka halka çizerek radyal alfa degrade sprite'ı üretir."""
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    cx = cy = size // 2
    rmax = size // 2 - 1
    for r in range(1, rmax + 1):
        a = int(clamp(alpha_func(r / rmax), 0, 1) * 255)
        if a <= 0:
            continue
        pygame.draw.circle(surf, (color[0], color[1], color[2], a), (cx, cy), r, 1)
    return surf


def wrap_text(text, font, max_w):
    """Basit kelime tabanlı metin sarma."""
    words = text.split()
    lines, cur = [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if font.size(trial)[0] <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def fit_text(text, font, max_w):
    """Tek satıra sığacak şekilde sonuna … ekleyerek kısaltır."""
    if font.size(text)[0] <= max_w:
        return text
    while text and font.size(text + "…")[0] > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def _uzun_satiri_kir(satir, font, max_w):
    """Boşluksuz çok uzun parçaları (örn. URL) karakter bazında böler."""
    if font.size(satir)[0] <= max_w:
        return [satir]
    parcalar, cur = [], ""
    for ch in satir:
        if cur and font.size(cur + ch)[0] > max_w:
            parcalar.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        parcalar.append(cur)
    return parcalar


def wrap_paragraphs(text, font, max_w):
    """Satır sonlarını koruyarak sarar (mail gövdesi için)."""
    satirlar = []
    for par in (text or "").split("\n"):
        if not par.strip():
            satirlar.append("")
            continue
        for ln in wrap_text(par, font, max_w):
            satirlar.extend(_uzun_satiri_kir(ln, font, max_w))
    return satirlar


def kisa_gonderen(s):
    s = (s or "").strip()
    if "<" in s:
        ad = s.split("<", 1)[0].strip().strip('"').strip()
        return ad or s.split("<", 1)[1].rstrip("> ").strip()
    return s or "?"


def kisa_tarih(iso):
    try:
        d = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if d.date() == datetime.date.today():
        return d.strftime("%H:%M")
    return d.strftime("%d.%m %H:%M")


def uzun_tarih(iso):
    try:
        return datetime.datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return ""


# ---------------------------------------------------------------------------
# Çekirdek bağlantısı — GERÇEK Bubble beyni buradan geliyor
# ---------------------------------------------------------------------------
class CekirdekBaglantisi:
    """
    Bu pencere (pygame) ayrı bir process olarak çalışıyor - Bubble'ın
    gerçek çekirdeğine (bubble_baslat.py içindeki HologramSunucu) yerel
    bir TCP soketi üzerinden bağlanır. Eskiden burada sahte/yerel bir
    "beyin" (anahtar kelime eşleştirmesi) vardı - artık YOK, her cevap
    gerçek niyet_analiz -> yurutucu -> AI zincirinden geliyor.

    Ağ okuma işi ayrı bir arka plan thread'inde olur, gelen paketler
    thread-safe bir kuyruğa yazılır; pygame'in ana döngüsü
    (BubbleApp.update_chat) bu kuyruğu her karede kontrol eder - yani
    çizim/oyun döngüsü ağ I/O'su yüzünden asla bloklanmaz. Bağlantı
    koparsa arka planda sessizce yeniden bağlanmayı dener.
    """

    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.gelen_kuyruk = queue.Queue()
        self._soket = None
        self._kilit = threading.Lock()
        threading.Thread(target=self._baglanti_dongusu, daemon=True).start()

    def baglimi(self) -> bool:
        with self._kilit:
            return self._soket is not None

    def _baglanti_dongusu(self):
        ilk_deneme = True
        while True:
            try:
                s = socket.create_connection((self.host, self.port), timeout=5)
            except OSError:
                time.sleep(2)
                continue
            # create_connection() bağlantı denemesi için koyduğu 5 saniyelik
            # zaman aşımını soket üzerinde BIRAKIYOR - resetlenmezse, okuma
            # döngüsündeki recv() de aynı süreyle sınırlı kalır ve kullanıcı
            # 5 saniyeden uzun süre sessiz kaldığında (ki normal bir durum,
            # herkes anında yazmaz) "bağlantı koptu" sanılıp gereksiz yere
            # yeniden bağlanmaya çalışılırdı. Burada sonsuz bloklamaya
            # (bloklayan/timeout'suz mod) geri döndürüyoruz.
            s.settimeout(None)
            with self._kilit:
                self._soket = s
            self.gelen_kuyruk.put({"tip": "_baglandi", "ilk": ilk_deneme})
            ilk_deneme = False
            self._okuma_dongusu(s)
            with self._kilit:
                self._soket = None
            self.gelen_kuyruk.put({"tip": "_koptu"})
            time.sleep(2)

    def _okuma_dongusu(self, s: socket.socket):
        arabellek = b""
        try:
            while True:
                veri = s.recv(4096)
                if not veri:
                    return
                arabellek += veri
                while b"\n" in arabellek:
                    satir, arabellek = arabellek.split(b"\n", 1)
                    if not satir.strip():
                        continue
                    try:
                        paket = json.loads(satir.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    self.gelen_kuyruk.put(paket)
        except OSError:
            return

    def gonder(self, paket: dict) -> bool:
        with self._kilit:
            s = self._soket
        if s is None:
            return False
        try:
            s.sendall((json.dumps(paket, ensure_ascii=False) + "\n").encode("utf-8"))
            return True
        except OSError:
            return False


# ---------------------------------------------------------------------------
# Ana uygulama
# ---------------------------------------------------------------------------
class BubbleApp:
    def __init__(self):
        pygame.init()
        if WINDOWED:
            self.screen = pygame.display.set_mode((1280, 720))
        else:
            try:
                self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            except pygame.error:
                self.screen = pygame.display.set_mode((1280, 720))
        self.w, self.h = self.screen.get_size()
        pygame.display.set_caption("Bubble — Hologram Arayüz")
        pygame.mouse.set_visible(False)
        pygame.key.set_repeat(250, 40)

        self.clock = pygame.time.Clock()
        self.t = 0.0
        self.frame = 0
        self.fps = FPS
        self.running = True

        k = self.k = clamp(self.h / 1080.0, 0.62, 1.6)

        # ---- fontlar ----
        fname = "dejavusans,segoeui,arial,verdana,tahoma"
        mono = "consolas,dejavusansmono,couriernew,menlo"
        self.f_small = pygame.font.SysFont(fname, int(13 * k))
        self.f_mid   = pygame.font.SysFont(fname, int(16 * k))
        self.f_big   = pygame.font.SysFont(fname, int(22 * k), bold=True)
        self.f_title = pygame.font.SysFont(fname, int(44 * k), bold=True)
        self.f_mono  = pygame.font.SysFont(mono, int(13 * k))
        self.f_mono_small = pygame.font.SysFont(mono, int(11 * k))

        # ---- geometri ----
        self.cx = self.w // 2
        self.cy = int(self.h * 0.46)
        self.R = int(min(self.w, self.h) * 0.17)
        self.cam = self.R * 5.0
        self.build_geometry()

        # ---- önceden render edilen katmanlar ----
        self.build_overlays()

        # ---- durum ----
        self.booted = SKIP_BOOT
        self.boot_t = BOOT_DUR if SKIP_BOOT else 0.0
        self.intro = 1.0 if SKIP_BOOT else 0.0
        self.flicker = 1.0
        self.glitch_until = -1.0
        self.next_glitch = random.uniform(4.0, 8.0)

        self.ripples = []
        self.speech = 0.0
        self.wave = [0.0] * 56
        self.wave_target = [0.0] * 56

        self.sys_vals = {"temp": 3.421, "power": 98.4, "mem": 62.4, "net": 12.8}
        self.sys_timer = 0.0

        self.build_data_streams()
        self.blips = [(random.uniform(0.2, 0.95), random.uniform(0, math.tau),
                       random.uniform(0, math.tau)) for _ in range(4)]

        # ---- sohbet durumu ----
        self.chat_open = FORCE_CHAT
        self.chat_slide = 1.0 if FORCE_CHAT else 0.0
        self.chat_greeted = False
        self.input_text = ""
        self.history = []            # ("user"|"jarvis", metin)
        self.bubble_queue = []
        self.bubble_target = ""
        self.onay_bekleniyor = False
        self.cekirdek = CekirdekBaglantisi(SUNUCU_HOST, SUNUCU_PORT)
        self.reveal_n = 0.0
        if FORCE_CHAT:
            self.open_chat()

        # ---- mail bildirim paneli durumu ----
        self.mailler = []            # {"id","kimden","konu","ozet","tarih","yildiz"} - en yeni başta
        self.mail_panel_open = False
        self.mail_slide = 0.0
        self._mail_bilinen_idler = set()  # yeni gelenler için toast ayrımı
        self._mail_yildiz_rects = []      # her karede draw_mail_panel doldurur: [(rect, mail_id)]
        self.mail_secili = None           # açık mailin id'si (None = liste görünümü)
        self.mail_icerik = {}             # id -> sunucudan gelen "mail_icerik" paketi (tam metin)
        self.mail_kaydir = 0.0            # liste kaydırması (piksel, yumuşatılmış)
        self.mail_kaydir_hedef = 0.0
        self.mail_icerik_kaydir = 0.0     # açık mailin gövde kaydırması
        self.mail_icerik_kaydir_hedef = 0.0
        self._mail_maks_kaydir = 0.0
        self._mail_icerik_maks = 0.0
        self._mail_satir_h = int(60 * k)
        self._mail_satir_rects = []       # [(rect, mail_id)] - satıra tıklayınca aç
        self._mail_buton_rects = []       # [(rect, aksiyon)]
        self._mail_sarma_onbellek = None  # (anahtar, satırlar) - gövde her karede yeniden sarılmasın
        self.mail_not = ("", 0.0)         # (metin, bitiş zamanı) - panelde kısa geri bildirim
        self.sabit_ogeler = []            # sunucudan: seçtiklerin [{tur,id,baslik,renk,okunmamis}]
        self._parcacik_yorunge = {}       # (tur,id) -> yörünge parametreleri
        self._parcacik_hedefleri = []     # [(x, y, yarıçap, öğe)] - draw_orb doldurur (tıklama için)
        self._glow_onbellek = {}          # renk -> ışıma sprite'ı
        self.parcacik_renk_secimi = list(MAIL_RENKLERI[0][1])
        self._mail_renk_rects = []

    # ------------------------------------------------------------------
    # Geometri kurulumu
    # ------------------------------------------------------------------
    def build_geometry(self):
        R = self.R
        # Küre: enlem daireleri + boylam yayları
        self.sphere_lines = []
        for lat_deg in (-60, -30, 0, 30, 60):
            lat = math.radians(lat_deg)
            r = R * math.cos(lat)
            y = R * math.sin(lat)
            pts = []
            n = 40
            for i in range(n + 1):
                a = math.tau * i / n
                pts.append((r * math.cos(a), y, r * math.sin(a)))
            self.sphere_lines.append(pts)
        for lon_deg in range(0, 180, 20):
            lon = math.radians(lon_deg)
            pts = []
            n = 40
            for i in range(n + 1):
                a = math.tau * i / n
                pts.append((R * math.cos(a) * math.cos(lon),
                            R * math.sin(a),
                            R * math.cos(a) * math.sin(lon)))
            self.sphere_lines.append(pts)

        # Jiroskop halkaları
        self.rings = [
            {"R": R * 1.42, "spin": 0.55, "tilt_x": 0.55, "tilt_z": 0.10,
             "wob": 0.31, "nodes": 3},
            {"R": R * 1.66, "spin": -0.38, "tilt_x": 1.15, "tilt_z": 0.45,
             "wob": 0.23, "nodes": 4},
            {"R": R * 1.92, "spin": 0.22, "tilt_x": 0.25, "tilt_z": 1.05,
             "wob": 0.17, "nodes": 5},
        ]

        # Yörünge parçacıkları
        self.particles = []
        for _ in range(92):
            rad = R * random.uniform(1.5, 2.5)
            th = random.uniform(0, math.tau)
            ph = math.acos(random.uniform(-1, 1))
            pos = (rad * math.sin(ph) * math.cos(th),
                   rad * math.cos(ph) * 0.55,
                   rad * math.sin(ph) * math.sin(th))
            self.particles.append({
                "p": pos,
                "speed": random.uniform(0.15, 0.6) * random.choice((1, -1)),
                "ang": random.uniform(0, math.tau),
                "bright": random.random() < 0.12,
            })

        # Kadran işaretleri (ekran uzayı)
        self.ticks = []
        for i in range(72):
            self.ticks.append((i, i % 6 == 0))

    def build_overlays(self):
        w, h = self.w, self.h
        # Tarama çizgileri
        self.scanlines = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(0, h, 3):
            pygame.draw.line(self.scanlines, (0, 0, 0, 66), (0, y), (w, y), 1)

        # Vinyet (kenar karartması) — halka yöntemiyle radyal alfa
        diag = int(math.hypot(w, h) / 2) + 8
        self.vignette = pygame.Surface((w, h), pygame.SRCALPHA)
        small = make_radial_sprite(160, (0, 0, 0), lambda d: 0.66 * d ** 2.4)
        big = pygame.transform.smoothscale(small, (diag * 2, diag * 2))
        self.vignette.blit(big, (w // 2 - diag, h // 2 - diag))

        # Işıma sprite'ları
        self.core_glow = pygame.transform.smoothscale(
            make_radial_sprite(160, PURPLE, lambda d: (1 - d) ** 2.1),
            (self.R * 5, self.R * 5))
        self.ambient_glow = pygame.transform.smoothscale(
            make_radial_sprite(160, PURPLE_DEEP, lambda d: (1 - d) ** 1.7 * 0.9),
            (self.R * 11, self.R * 11))
        self.dot_glow = pygame.transform.smoothscale(
            make_radial_sprite(64, PURPLE_BRIGHT, lambda d: (1 - d) ** 2.0),
            (26, 26))

        # Tarama bandı (aşağı süzülen parlak şerit)
        bh = max(60, int(h * 0.09))
        self.scanband = pygame.Surface((w, bh), pygame.SRCALPHA)
        for y in range(bh):
            a = int(26 * math.sin(math.pi * y / bh))
            pygame.draw.line(self.scanband, (*PURPLE_BRIGHT, a), (0, y), (w, y), 1)

        # Karartma katmanı (sohbet açılınca)
        self.dim = pygame.Surface((w, h), pygame.SRCALPHA)
        self.dim.fill((*KARARTMA, 118))

    def build_data_streams(self):
        self.streams = []
        n = 26
        for i in range(n):
            side = i % 2
            x = random.randint(14, int(self.w * 0.14)) if side == 0 \
                else random.randint(int(self.w * 0.86), self.w - 60)
            self.streams.append({
                "x": x,
                "y": random.uniform(0, self.h),
                "speed": random.uniform(18, 55),
                "text": self.random_hex(),
                "alpha": random.uniform(0.25, 0.7),
            })

    @staticmethod
    def random_hex():
        return "0x" + "".join(random.choice("0123456789ABCDEF")
                              for _ in range(random.randint(3, 7)))

    # ------------------------------------------------------------------
    # 3D projeksiyon
    # ------------------------------------------------------------------
    def orb_transform(self, p):
        """Küre/halka/parçacık için global dönüşüm."""
        p = rot_y(p, self.oy_s, self.oy_c)
        p = rot_x(p, self.ox_s, self.ox_c)
        return p

    def project(self, p):
        f = self.cam / (self.cam + p[2])
        return (self.cx + p[0] * f * self.orb_scale,
                self.cy + p[1] * f * self.orb_scale, f)

    def depth_color(self, z, base=None, front=None, lo=0.22, hi=1.0):
        base = PURPLE if base is None else base
        front = PURPLE_BRIGHT if front is None else front
        d = clamp((self.R - z) / (2 * self.R), 0.0, 1.0)
        col = blend(BG, base, lo + (hi - lo) * d)
        if d > 0.72:
            col = blend(col, front, (d - 0.72) * 2.2)
        return blend(BG, col, self.intro * self.flicker)

    # ------------------------------------------------------------------
    # Sohbet
    # ------------------------------------------------------------------
    def open_chat(self):
        self.chat_open = True
        pygame.mouse.set_visible(True)
        if not self.chat_greeted:
            self.chat_greeted = True
            self.bubble_queue.append(
                "Merhaba. Ben Bubble, holografik asistanınız. "
                "Size nasıl yardımcı olabilirim?")

    def _fare_guncelle(self):
        """Fare; sohbet/mail paneli açıkken ya da hologramda tıklanacak parçacık varken görünür."""
        pygame.mouse.set_visible(bool(self.chat_open or self.mail_panel_open or self.sabit_ogeler))

    def close_chat(self):
        self.chat_open = False
        self._fare_guncelle()

    def send_message(self):
        text = self.input_text.strip()
        if not text:
            return
        self.history.append(("user", text))
        self.input_text = ""
        if len(self.history) > 60:
            self.history = self.history[-60:]

        # Riskli bir adım için onay bekleniyorsa, bu mesaj normal bir
        # sohbet mesajı değil - evet/hayır cevabı olarak yorumlanır ve
        # çekirdeğe onay_cevap paketiyle geri gönderilir.
        if self.onay_bekleniyor:
            self.onay_bekleniyor = False
            onay = text.strip().lower().startswith(("evet", "e", "yes", "y"))
            if not self.cekirdek.gonder({"tip": "onay_cevap", "onay": onay}):
                self.bubble_queue.append(
                    "⚠ Çekirdek bağlantısı kopmuş görünüyor, onay iletilemedi.")
            return

        if not self.cekirdek.baglimi():
            self.bubble_queue.append(
                "⚠ Bubble çekirdeğine şu an bağlı değilim - bubble_baslat.py'nin "
                "çalıştığından emin ol.")
            return

        if not self.cekirdek.gonder({"tip": "mesaj", "metin": text}):
            self.bubble_queue.append("⚠ Mesaj gönderilemedi, bağlantı koptu.")

    def _paketi_isle(self, paket: dict) -> None:
        tip = paket.get("tip")
        if tip == "yanit":
            self.bubble_queue.append(paket.get("metin", ""))
        elif tip == "hata":
            self.bubble_queue.append(f"⚠ {paket.get('metin', 'bilinmeyen hata')}")
        elif tip == "bilgi":
            self.bubble_queue.append(f"⏳ {paket.get('metin', '')}")
        elif tip == "onay_sor":
            self.onay_bekleniyor = True
            self.bubble_queue.append(
                f"⚠ ONAY GEREKLİ: {paket.get('mesaj', '')} "
                f"(yanıtlamak için 'evet' ya da 'hayır' yazıp gönderin)")
        elif tip == "_baglandi":
            if not paket.get("ilk", False):
                self.bubble_queue.append("Bubble çekirdeğine yeniden bağlanıldı.")
        elif tip == "_koptu":
            self.bubble_queue.append(
                "⚠ Bubble çekirdeğiyle bağlantı koptu, yeniden bağlanmaya çalışıyorum...")
        elif tip == "mail_listesi":
            # Yeni mail uyarısını artık sunucu söylüyor (hatırlatma -> "yanit" paketi)
            self.mailler = paket.get("mailler", [])
        elif tip == "parcaciklar":
            self.sabit_ogeler = paket.get("ogeler", [])
            canli = {(o.get("tur"), o.get("id")) for o in self.sabit_ogeler}
            self._parcacik_yorunge = {k: v for k, v in self._parcacik_yorunge.items() if k in canli}
            self._fare_guncelle()
        elif tip == "mail_bilgi":
            self.mail_not = (paket.get("metin", ""), self.t + 4.0)
        elif tip == "mail_icerik":
            self.mail_icerik[paket.get("id")] = paket
            while len(self.mail_icerik) > 30:
                self.mail_icerik.pop(next(iter(self.mail_icerik)))

    def open_mail_panel(self):
        self.mail_panel_open = True
        pygame.mouse.set_visible(True)

    def close_mail_panel(self):
        self.mail_panel_open = False
        self.mail_secili = None
        self._fare_guncelle()

    def _mail_bul(self, mail_id):
        return next((m for m in self.mailler if m.get("id") == mail_id), None)

    def _sabit_bul(self, mail_id):
        return next((o for o in self.sabit_ogeler if o.get("tur") == "mail" and o.get("id") == mail_id), None)

    def _mail_yildiz_degistir(self, mail):
        if mail is None:
            return
        mail["yildiz"] = not mail.get("yildiz", False)
        self.cekirdek.gonder({"tip": "mail_yildizla", "id": mail.get("id"), "yildiz": mail["yildiz"]})

    def _mail_ac(self, mail_id):
        mail = self._mail_bul(mail_id)
        if mail is None:
            return
        self.mail_secili = mail_id
        self.mail_icerik_kaydir = self.mail_icerik_kaydir_hedef = 0.0
        self._mail_sarma_onbellek = None
        mail["okundu"] = True  # sunucu da aynısını yapıyor; ekranda anında görünsün
        self.cekirdek.gonder({"tip": "mail_ac", "id": mail_id})

    def _mail_geri(self):
        self.mail_secili = None

    def _mail_buton(self, aksiyon):
        mail = self._mail_bul(self.mail_secili) if self.mail_secili else None
        if aksiyon == "kapat":
            self.close_mail_panel()
        elif aksiyon == "geri":
            self._mail_geri()
        elif aksiyon == "yildiz":
            self._mail_yildiz_degistir(mail)
        elif aksiyon == "pin" and mail:
            mid = mail.get("id")
            if self._sabit_bul(mid):
                ok = self.cekirdek.gonder({"tip": "parcacik_kaldir", "tur": "mail", "id": mid})
            else:
                ok = self.cekirdek.gonder({"tip": "parcacik_koy", "tur": "mail", "id": mid,
                                           "renk": list(self.parcacik_renk_secimi)})
            if not ok:
                self.mail_not = ("⚠ Çekirdek bağlantısı yok, işlem yapılamadı.", self.t + 3.5)
        elif aksiyon == "sustur" and mail:
            if self.cekirdek.gonder({"tip": "mail_sustur", "id": mail.get("id")}):
                self.mail_not = ("Bu göndericiden gelen mailler için bildirim kapatıldı.", self.t + 3.5)
            else:
                self.mail_not = ("⚠ Çekirdek bağlantısı yok, işlem yapılamadı.", self.t + 3.5)

    def _mail_tiklama(self, pos):
        if self.mail_slide < 0.9:
            return
        for rect, aksiyon in self._mail_buton_rects:
            if rect.collidepoint(pos):
                self._mail_buton(aksiyon)
                return
        if self.mail_secili is None:
            for rect, mail_id in self._mail_yildiz_rects:
                if rect.collidepoint(pos):
                    self._mail_yildiz_degistir(self._mail_bul(mail_id))
                    return
            for rect, mail_id in self._mail_satir_rects:
                if rect.collidepoint(pos):
                    self._mail_ac(mail_id)
                    return
        else:
            for rect, rgb in self._mail_renk_rects:
                if rect.collidepoint(pos):
                    self.parcacik_renk_secimi = list(rgb)
                    if self._sabit_bul(self.mail_secili):  # zaten hologramdaysa rengi hemen değişsin
                        self.cekirdek.gonder({"tip": "parcacik_renk", "tur": "mail",
                                              "id": self.mail_secili, "renk": list(rgb)})
                    return

    def _parcacik_tiklama(self, pos):
        """Hologramda dönen parçacığa tıklayınca o maili aç."""
        en, en_d = None, 1e9
        for x, y, r, oge in self._parcacik_hedefleri:
            d = math.hypot(pos[0] - x, pos[1] - y)
            if d <= r and d < en_d:
                en, en_d = oge, d
        if en is not None and en.get("tur") == "mail":
            self.open_mail_panel()
            self._mail_ac(en.get("id"))

    def _mail_kaydir_adim(self, adim):
        """adim > 0 aşağı, < 0 yukarı (tekerlek ve ok tuşları)."""
        if self.mail_secili is None:
            self.mail_kaydir_hedef = clamp(
                self.mail_kaydir_hedef + adim * self._mail_satir_h, 0, self._mail_maks_kaydir)
        else:
            self.mail_icerik_kaydir_hedef = clamp(
                self.mail_icerik_kaydir_hedef + adim * self.f_mid.get_linesize() * 3, 0, self._mail_icerik_maks)

    def update_chat(self, dt):
        target = 1.0 if self.chat_open else 0.0
        self.chat_slide += (target - self.chat_slide) * min(1.0, dt * 9)

        mail_target = 1.0 if self.mail_panel_open else 0.0
        self.mail_slide += (mail_target - self.mail_slide) * min(1.0, dt * 9)
        a = min(1.0, dt * 14)  # yumuşak kaydırma
        self.mail_kaydir += (self.mail_kaydir_hedef - self.mail_kaydir) * a
        self.mail_icerik_kaydir += (self.mail_icerik_kaydir_hedef - self.mail_icerik_kaydir) * a

        # çekirdekten gelen paketleri işle (ağ okuma ayrı thread'de,
        # burada sadece kuyruktan boşaltıyoruz - engellemez)
        while True:
            try:
                paket = self.cekirdek.gelen_kuyruk.get_nowait()
            except queue.Empty:
                break
            self._paketi_isle(paket)

        if self.bubble_target:
            self.reveal_n += dt * 52.0
            if self.reveal_n >= len(self.bubble_target):
                self.history.append(("jarvis", self.bubble_target))
                self.bubble_target = ""
                self.reveal_n = 0.0
        elif self.bubble_queue:
            self.bubble_target = self.bubble_queue.pop(0)
            self.reveal_n = 0.0

        self.speech = 1.0 if self.bubble_target else max(0.0, self.speech - dt * 2.2)

    # ------------------------------------------------------------------
    # Güncelleme
    # ------------------------------------------------------------------
    def update(self, dt):
        self.t += dt
        t = self.t

        if not self.booted:
            self.boot_t += dt
            if self.boot_t >= BOOT_DUR:
                self.booted = True
        else:
            self.intro = clamp(self.intro + dt / 1.1, 0.0, 1.0)

        # titreme / glitch
        self.flicker = 0.93 + random.random() * 0.07
        if random.random() < 0.015:
            self.flicker = 0.72
        if t > self.next_glitch:
            self.glitch_until = t + random.uniform(0.10, 0.22)
            self.next_glitch = t + random.uniform(4.0, 10.0)

        # küre dönüş açıları
        spin = t * 0.42
        tilt = 0.34 + math.sin(t * 0.5) * 0.06
        self.oy_s, self.oy_c = math.sin(spin), math.cos(spin)
        self.ox_s, self.ox_c = math.sin(tilt), math.cos(tilt)
        self.orb_scale = 1.0 + 0.02 * math.sin(t * 1.3) + 0.05 * self.speech * abs(math.sin(t * 7))

        # enerji dalgaları
        for rp in self.ripples[:]:
            rp["r"] += dt * self.R * 2.4
            rp["a"] -= dt * 260
            if rp["a"] <= 0:
                self.ripples.remove(rp)

        # dalga formu
        speaking = self.speech > 0.05
        for i in range(len(self.wave)):
            if speaking:
                self.wave_target[i] = random.uniform(0.15, 1.0)
            else:
                self.wave_target[i] = 0.10 + 0.08 * math.sin(t * 2.6 + i * 0.42)
            self.wave[i] += (self.wave_target[i] - self.wave[i]) * min(1.0, dt * 10)

        # sistem değerleri
        self.sys_timer += dt
        if self.sys_timer > 0.6:
            self.sys_timer = 0.0
            self.sys_vals["temp"] = clamp(self.sys_vals["temp"] + random.uniform(-0.02, 0.02), 3.2, 3.7)
            self.sys_vals["power"] = clamp(self.sys_vals["power"] + random.uniform(-0.3, 0.3), 96.5, 99.9)
            self.sys_vals["mem"] = clamp(self.sys_vals["mem"] + random.uniform(-0.4, 0.4), 55.0, 78.0)
            self.sys_vals["net"] = clamp(self.sys_vals["net"] + random.uniform(-0.5, 0.5), 9.0, 16.0)

        # veri akışları
        for s in self.streams:
            s["y"] -= s["speed"] * dt
            if s["y"] < -20:
                s["y"] = self.h + random.uniform(0, 80)
                s["text"] = self.random_hex()
                s["x"] = (random.randint(14, int(self.w * 0.14)) if random.random() < 0.5
                          else random.randint(int(self.w * 0.86), self.w - 60))

        self.update_chat(dt)

    # ------------------------------------------------------------------
    # Çizim yardımcıları
    # ------------------------------------------------------------------
    def draw_polyline_3d(self, surf, pts3d, transform=True):
        prev = None
        prev_z = 0.0
        for p in pts3d:
            q = self.orb_transform(p) if transform else p
            sx, sy, _f = self.project(q)
            if prev is not None:
                col = self.depth_color((q[2] + prev_z) * 0.5)
                pygame.draw.line(surf, col, prev, (sx, sy), 1)
            prev = (sx, sy)
            prev_z = q[2]

    # ------------------------------------------------------------------
    # Çizim aşamaları
    # ------------------------------------------------------------------
    def draw_background(self, surf):
        surf.fill(BG)
        # ortam ışıması
        g = self.ambient_glow
        surf.blit(g, (self.cx - g.get_width() // 2, self.cy - g.get_height() // 2))

    def draw_grid(self, surf):
        w, h, t = self.w, self.h, self.t
        horizon = int(h * 0.80)
        cx = w // 2
        fade = self.intro * self.flicker
        scroll = (t * 0.22) % 1.0
        rows = 14
        for i in range(rows):
            zz = (i + scroll) / rows
            y = horizon + int((h - horizon) * zz * zz)
            if y >= h:
                continue
            col = blend(BG, PURPLE_DIM, (0.10 + 0.34 * zz) * fade)
            pygame.draw.line(surf, col, (0, y), (w, y), 1)
        n = 22
        for i in range(n + 1):
            fx = i / n - 0.5
            x1 = cx + int(fx * 2 * w * 0.16)
            x2 = cx + int(fx * 2 * w * 0.78)
            it = clamp(0.26 * (1 - abs(fx) * 1.6), 0, 1) * fade
            if it <= 0.01:
                continue
            pygame.draw.line(surf, blend(BG, PURPLE_DIM, it), (x1, horizon), (x2, h), 1)
        # ufuk çizgisi
        pygame.draw.line(surf, blend(BG, PURPLE, 0.30 * fade), (0, horizon), (w, horizon), 1)

    def draw_orb(self, surf):
        t = self.t
        R = self.R
        cx, cy = self.cx, self.cy

        # çekirdek ışıması
        pulse = 1.0 + 0.06 * math.sin(t * 2.1) + 0.16 * self.speech * abs(math.sin(t * 9))
        g = self.core_glow
        gw = int(g.get_width() * 0.62 * pulse)
        core = pygame.transform.scale(g, (gw, gw))
        surf.blit(core, (cx - gw // 2, cy - gw // 2))

        # iç çekirdek küresi (küçük, parlak)
        inner_r = int(R * 0.30 * pulse)
        pygame.draw.circle(surf, self.depth_color(-R * 0.6, PURPLE, PURPLE_BRIGHT, 0.5, 1.0),
                           (cx, cy), inner_r)
        pygame.draw.circle(surf, blend(BG, PURPLE_BRIGHT, 0.9 * self.intro),
                           (cx, cy), max(2, inner_r // 3))

        # tel kafes küre
        for line in self.sphere_lines:
            self.draw_polyline_3d(surf, line)

        # jiroskop halkaları
        for ring in self.rings:
            n = 64
            pts = []
            tx = ring["tilt_x"] + math.sin(t * ring["wob"]) * 0.25
            tz = ring["tilt_z"] + math.cos(t * ring["wob"] * 0.8) * 0.2
            sx_, cx_ = math.sin(tx), math.cos(tx)
            sz_, cz_ = math.sin(tz), math.cos(tz)
            spin = t * ring["spin"]
            for i in range(n + 1):
                a = math.tau * i / n
                p = (ring["R"] * math.cos(a), 0.0, ring["R"] * math.sin(a))
                p = rot_x(p, sx_, cx_)
                p = rot_z(p, sz_, cz_)
                pts.append(p)
            self.draw_polyline_3d(surf, pts)

            # halka üzerindeki düğüm noktaları
            for k in range(ring["nodes"]):
                a = spin * 1.6 + math.tau * k / ring["nodes"]
                p = (ring["R"] * math.cos(a), 0.0, ring["R"] * math.sin(a))
                p = rot_x(p, sx_, cx_)
                p = rot_z(p, sz_, cz_)
                q = self.orb_transform(p)
                sxp, syp, f = self.project(q)
                d = clamp((R - q[2]) / (2 * R), 0, 1)
                s = int(20 * f * (0.6 + 0.4 * d))
                if s > 2:
                    glow = pygame.transform.scale(self.dot_glow, (s, s))
                    surf.blit(glow, (int(sxp - s / 2), int(syp - s / 2)))
                pygame.draw.circle(surf, self.depth_color(q[2], PURPLE_BRIGHT, WHITE, 0.5, 1.0),
                                   (int(sxp), int(syp)), max(1, int(2 * f)))

        # parçacıklar
        for pt in self.particles:
            ang = pt["ang"] + t * pt["speed"]
            p = rot_y(pt["p"], math.sin(ang), math.cos(ang))
            q = self.orb_transform(p)
            sxp, syp, f = self.project(q)
            col = self.depth_color(q[2], PURPLE, PURPLE_BRIGHT, 0.15, 0.95)
            size = max(1, int(2 * f))
            pygame.draw.rect(surf, col, (int(sxp), int(syp), size, size))
            if pt["bright"]:
                s = int(14 * f)
                glow = pygame.transform.scale(self.dot_glow, (s, s))
                surf.blit(glow, (int(sxp - s / 2), int(syp - s / 2)))

        self._ciz_sabit_parcaciklar(surf)

        # enerji dalgaları
        for rp in self.ripples:
            it = clamp(rp["a"] / 220.0, 0, 1) * self.intro
            r = int(rp["r"])
            pygame.draw.circle(surf, blend(BG, PURPLE_BRIGHT, 0.75 * it), (cx, cy), r, 2)
            pygame.draw.circle(surf, blend(BG, PURPLE, 0.30 * it), (cx, cy), r + 5, 4)

    def draw_orb_frame(self, surf):
        """Küreyi çevreleyen ekran-uzayı HUD çerçevesi."""
        t = self.t
        cx, cy, R = self.cx, self.cy, self.R
        fade = self.intro * self.flicker

        # dönen altıgen
        hex_r = R * 2.18 + 4 * math.sin(t * 0.9)
        pts = []
        for i in range(6):
            a = t * 0.18 + i * math.tau / 6
            pts.append((cx + hex_r * math.cos(a), cy + hex_r * math.sin(a)))
        pygame.draw.aalines(surf, blend(BG, PURPLE, 0.34 * fade), True, pts)

        # karşı yönlerde dönen yaylar
        rr = R * 1.98
        rect = pygame.Rect(int(cx - rr), int(cy - rr), int(rr * 2), int(rr * 2))
        a0 = t * 0.7
        pygame.draw.arc(surf, blend(BG, PURPLE_BRIGHT, 0.6 * fade), rect, a0, a0 + 0.9, 2)
        pygame.draw.arc(surf, blend(BG, PURPLE_BRIGHT, 0.6 * fade), rect, a0 + math.pi, a0 + math.pi + 0.9, 2)
        a1 = -t * 0.5
        rr2 = R * 2.32
        rect2 = pygame.Rect(int(cx - rr2), int(cy - rr2), int(rr2 * 2), int(rr2 * 2))
        pygame.draw.arc(surf, blend(BG, MAGENTA, 0.42 * fade), rect2, a1, a1 + 0.5, 2)
        pygame.draw.arc(surf, blend(BG, MAGENTA, 0.42 * fade), rect2, a1 + math.tau / 2, a1 + math.tau / 2 + 0.5, 2)

        # kadran işaretleri
        tr = R * 2.52
        for i, major in self.ticks:
            a = -t * 0.06 + i * math.tau / 72
            ln = 10 if major else 4
            x1 = cx + tr * math.cos(a)
            y1 = cy + tr * math.sin(a)
            x2 = cx + (tr + ln) * math.cos(a)
            y2 = cy + (tr + ln) * math.sin(a)
            col = blend(BG, PURPLE_BRIGHT if major else PURPLE,
                        (0.55 if major else 0.28) * fade)
            pygame.draw.line(surf, col, (x1, y1), (x2, y2), 1)

        # merkez nişangah
        cr = int(R * 0.42)
        col = blend(BG, PURPLE_BRIGHT, (0.30 + 0.15 * math.sin(t * 3)) * fade)
        pygame.draw.circle(surf, col, (cx, cy), cr, 1)
        pygame.draw.line(surf, col, (cx - cr - 8, cy), (cx - cr + 4, cy), 1)
        pygame.draw.line(surf, col, (cx + cr - 4, cy), (cx + cr + 8, cy), 1)

    def draw_data_streams(self, surf):
        for s in self.streams:
            a = s["alpha"] * self.intro * self.flicker
            col = blend(BG, PURPLE, clamp(a, 0, 1))
            surf.blit(self.f_mono_small.render(s["text"], True, col), (s["x"], int(s["y"])))

    def _glow(self, renk, boyut):
        anahtar = tuple(renk)
        spr = self._glow_onbellek.get(anahtar)
        if spr is None:
            spr = make_radial_sprite(96, (255, 255, 255), lambda d: (1 - d) ** 1.3)
            spr.fill((anahtar[0], anahtar[1], anahtar[2], 255), special_flags=pygame.BLEND_RGBA_MULT)
            self._glow_onbellek[anahtar] = spr
        return pygame.transform.smoothscale(spr, (boyut, boyut))

    def _ciz_sabit_parcaciklar(self, surf):
        """Kullanıcının SEÇTİĞİ öğeler: küre etrafında diğer parçacıklar gibi dönen, renkli
        ışıyan noktalar. Okunmamışsa nabız atar ve genişleyen halka çıkar."""
        self._parcacik_hedefleri = []
        if not self.sabit_ogeler:
            return
        t, R, k = self.t, self.R, self.k
        fade = self.intro * self.flicker
        for j, oge in enumerate(self.sabit_ogeler):
            anahtar = (oge.get("tur"), oge.get("id"))
            y = self._parcacik_yorunge.get(anahtar)
            if y is None:
                rnd = random.Random(f"{anahtar[0]}:{anahtar[1]}")
                rad = R * (1.62 + 0.11 * (j % 4))
                th = rnd.uniform(0, math.tau)
                ph = math.acos(rnd.uniform(-0.75, 0.75))
                y = self._parcacik_yorunge[anahtar] = {
                    "p": (rad * math.sin(ph) * math.cos(th), rad * math.cos(ph) * 0.55,
                          rad * math.sin(ph) * math.sin(th)),
                    "speed": (0.2 + rnd.random() * 0.2) * rnd.choice((1, -1)),
                    "ang": rnd.uniform(0, math.tau),
                    "faz": rnd.uniform(0, math.tau),
                }
            ang = y["ang"] + t * y["speed"]
            q = self.orb_transform(rot_y(y["p"], math.sin(ang), math.cos(ang)))
            sxp, syp, f = self.project(q)
            renk = tuple(oge.get("renk") or (255, 60, 60))
            okunmamis = bool(oge.get("okunmamis"))
            nabiz = (0.85 + 0.35 * abs(math.sin(t * 3.2 + y["faz"]))) if okunmamis else 0.7
            boyut = max(8, int(74 * f * k * nabiz))
            glow = self._glow(renk, boyut)
            surf.blit(glow, (int(sxp - boyut / 2), int(syp - boyut / 2)))
            if okunmamis:  # okunmamış daha parlak
                surf.blit(glow, (int(sxp - boyut / 2), int(syp - boyut / 2)))
            cr = max(3, int(5 * f * k))
            pygame.draw.circle(surf, blend(BG, renk, fade), (int(sxp), int(syp)), cr)
            pygame.draw.circle(surf, blend(BG, WHITE, 0.9 * fade), (int(sxp), int(syp)), max(1, cr // 2))
            if okunmamis:
                ph_ = (t * 1.2 + y["faz"]) % 1.0
                pygame.draw.circle(surf, blend(BG, renk, (1 - ph_) * 0.9 * fade), (int(sxp), int(syp)),
                                   max(4, int((8 + 14 * ph_) * f * k)), 1)
            self._parcacik_hedefleri.append((sxp, syp, max(14 * k, 11 * f * k), oge))

    def draw_parcacik_etiketleri(self, surf):
        """Fare bir parçacığın üstündeyse başlığını göster."""
        if self.chat_open or self.mail_panel_open or not self._parcacik_hedefleri:
            return
        mx, my = pygame.mouse.get_pos()
        en, en_d = None, 1e9
        for x, y, r, oge in self._parcacik_hedefleri:
            d = math.hypot(mx - x, my - y)
            if d <= r and d < en_d:
                en, en_d = (x, y, r, oge), d
        if en is None:
            return
        x, y, r, oge = en
        k = self.k
        renk = tuple(oge.get("renk") or (255, 60, 60))
        pygame.draw.circle(surf, renk, (int(x), int(y)), int(r), 1)
        baslik = self.f_small.render(fit_text(oge.get("baslik", ""), self.f_small, int(380 * k)), True, WHITE)
        ipucu = self.f_small.render("TIKLA: AÇ", True, blend(BG, renk, 0.95))
        bw = max(baslik.get_width(), ipucu.get_width()) + int(20 * k)
        bh = baslik.get_height() + ipucu.get_height() + int(14 * k)
        bx = int(clamp(x + r + 8, 6, self.w - bw - 6))
        by = int(clamp(y - bh / 2, 6, self.h - bh - 6))
        kutu = pygame.Surface((bw, bh), pygame.SRCALPHA)
        kutu.fill((*PANEL, 228))
        surf.blit(kutu, (bx, by))
        pygame.draw.rect(surf, renk, (bx, by, bw, bh), 1)
        surf.blit(baslik, (bx + int(10 * k), by + int(5 * k)))
        surf.blit(ipucu, (bx + int(10 * k), by + int(5 * k) + baslik.get_height() + int(4 * k)))

    def draw_hud(self, surf):
        w, h, k, t = self.w, self.h, self.k, self.t
        fade = self.intro * self.flicker
        if fade <= 0.01:
            return

        # ---- köşe braketleri ----
        m, L = int(16 * k), int(40 * k)
        col = blend(BG, PURPLE, 0.7 * fade)
        for (x, y, dx, dy) in ((m, m, 1, 1), (w - m, m, -1, 1),
                               (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
            pygame.draw.line(surf, col, (x, y), (x + dx * L, y), 2)
            pygame.draw.line(surf, col, (x, y), (x, y + dy * L), 2)

        # ---- başlık ----
        title = self.f_title.render("B.U.B.B.L.E", True, blend(BG, PURPLE_BRIGHT, 0.92 * fade))
        surf.blit(title, (w // 2 - title.get_width() // 2, int(20 * k)))
        sub = self.f_small.render("HOLOGRAFİK ASİSTAN ARAYÜZÜ  •  v4.2.1", True,
                                  blend(BG, PURPLE, 0.75 * fade))
        surf.blit(sub, (w // 2 - sub.get_width() // 2, int(20 * k) + title.get_height()))
        tlen = title.get_width()
        pygame.draw.line(surf, blend(BG, PURPLE, 0.5 * fade),
                         (w // 2 - tlen // 2 - int(70 * k), int(42 * k)),
                         (w // 2 - tlen // 2 - int(12 * k), int(42 * k)), 1)
        pygame.draw.line(surf, blend(BG, PURPLE, 0.5 * fade),
                         (w // 2 + tlen // 2 + int(12 * k), int(42 * k)),
                         (w // 2 + tlen // 2 + int(70 * k), int(42 * k)), 1)

        # ---- sol üst: sistem durumu ----
        sv = self.sys_vals
        lx, ly = int(34 * k), int(96 * k)
        mail_sayisi = sum(1 for m in self.mailler if not m.get("okundu", True))
        lines = [
            ("SİSTEM", "ÇEVRİMİÇİ", PURPLE_BRIGHT),
            ("ÇEKİRDEK SICAKLIĞI", f"{sv['temp']:.3f} K", PURPLE),
            ("REAKTÖR ÇIKIŞI", f"%{sv['power']:.1f}", PURPLE),
            ("KUANTUM BELLEK", f"{sv['mem']:.1f} / 128 TB", PURPLE),
            ("AĞ BANT GENİŞLİĞİ", f"{sv['net']:.1f} Tb/s", PURPLE),
            ("OKUNMAMIŞ MAİL", str(mail_sayisi), MAGENTA if mail_sayisi else PURPLE),
        ]
        for i, (label, val, c) in enumerate(lines):
            y = ly + i * int(22 * k)
            surf.blit(self.f_small.render(label, True, blend(BG, PURPLE_DIM, 0.95 * fade)
                                          if i else blend(BG, PURPLE, 0.9 * fade)), (lx, y))
            surf.blit(self.f_small.render(val, True, blend(BG, c, 0.95 * fade)),
                      (lx + int(190 * k), y))
        # yanıp sönen durum noktası
        if (t * 1.6) % 1 < 0.6:
            pygame.draw.circle(surf, blend(BG, MAGENTA, 0.9 * fade),
                               (lx - int(12 * k), ly + int(6 * k)), int(3 * k))

        # ---- sağ üst: saat / fps ----
        now = datetime.datetime.now()
        days = ["PAZARTESİ", "SALI", "ÇARŞAMBA", "PERŞEMBE", "CUMA", "CUMARTESİ", "PAZAR"]
        months = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN",
                  "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]
        right = [
            self.f_big.render(now.strftime("%H:%M:%S"), True, blend(BG, PURPLE_BRIGHT, 0.95 * fade)),
            self.f_small.render(f"{now.day} {months[now.month - 1]} {now.year}  •  {days[now.weekday()]}",
                                True, blend(BG, PURPLE, 0.8 * fade)),
            self.f_small.render(f"FPS {self.fps:02d}   •   ÇÖZÜNÜRLÜK {w}×{h}",
                                True, blend(BG, PURPLE, 0.6 * fade)),
        ]
        ry = int(96 * k)
        for i, s in enumerate(right):
            surf.blit(s, (w - int(34 * k) - s.get_width(), ry + i * int(24 * k)))

        # ---- sol alt: radar ----
        rx, ry2, rr = int(120 * k), h - int(130 * k), int(72 * k)
        rcol = blend(BG, PURPLE, 0.55 * fade)
        for fr in (0.33, 0.66, 1.0):
            pygame.draw.circle(surf, blend(BG, PURPLE_DIM, 0.5 * fade),
                               (rx, ry2), int(rr * fr), 1)
        pygame.draw.line(surf, blend(BG, PURPLE_DIM, 0.4 * fade), (rx - rr, ry2), (rx + rr, ry2), 1)
        pygame.draw.line(surf, blend(BG, PURPLE_DIM, 0.4 * fade), (rx, ry2 - rr), (rx, ry2 + rr), 1)
        sweep = t * 1.5
        for kk in range(22):
            a = sweep - kk * 0.028
            it = (1 - kk / 22) * 0.75 * fade
            pygame.draw.line(surf, blend(BG, PURPLE_BRIGHT, it),
                             (rx, ry2), (rx + rr * math.cos(a), ry2 + rr * math.sin(a)), 1)
        for dist, ang, phase in self.blips:
            ba = ang + t * 0.05
            bx = rx + rr * dist * math.cos(ba)
            by = ry2 + rr * dist * math.sin(ba)
            it = (0.4 + 0.6 * abs(math.sin(t * 2 + phase))) * fade
            pygame.draw.circle(surf, blend(BG, MAGENTA, it), (int(bx), int(by)), int(3 * k))
        surf.blit(self.f_small.render("PROKSİMİTE TARAMASI", True, blend(BG, PURPLE, 0.6 * fade)),
                  (rx - rr, ry2 + rr + int(8 * k)))

        # ---- sağ alt: yönelim okuması ----
        yaw = (t * 24) % 360
        pitch = math.sin(t * 0.5) * 8
        roll = math.sin(t * 0.33) * 4
        info = [
            f"YALPA {roll:+.1f}°   YUNUS {pitch:+.1f}°   SAVRULMA {yaw:.1f}°",
            "MOD: HOLOGRAM   •   PROJEKSİYON: KARARLI",
        ]
        for i, txt in enumerate(info):
            s = self.f_small.render(txt, True, blend(BG, PURPLE, (0.7 - i * 0.2) * fade))
            surf.blit(s, (w - int(34 * k) - s.get_width(), h - int(70 * k) + i * int(20 * k)))

        # ---- alt orta: dalga formu ----
        n = len(self.wave)
        bw, gap = int(6 * k), int(4 * k)
        total = n * (bw + gap)
        x0 = w // 2 - total // 2
        y0 = h - int(64 * k)
        for i, v in enumerate(self.wave):
            bh = int(v * 44 * k) + 2
            it = clamp(0.25 + v * 0.75, 0, 1) * fade
            col = blend(BG, PURPLE_BRIGHT if v > 0.6 else PURPLE, it)
            pygame.draw.rect(surf, col, (x0 + i * (bw + gap), y0 - bh, bw, bh * 2))

        # kontrol ipuçları
        if not self.chat_open and not self.mail_panel_open:
            hint = self.f_small.render(
                "[C] SOHBET   •   [M] MAİLLER   •   [SPACE] ENERJİ DALGASI   •   [ESC] ÇIKIŞ",
                True, blend(BG, PURPLE, (0.42 + 0.18 * math.sin(t * 2)) * fade))
            surf.blit(hint, (w // 2 - hint.get_width() // 2, h - int(34 * k)))

    def draw_chat_panel(self, surf):
        s = self.chat_slide
        if s < 0.02:
            return
        w, h, k = self.w, self.h, self.k
        pw = min(int(w * 0.52), int(860 * k))
        ph = min(int(h * 0.68), int(600 * k))
        px = w // 2 - pw // 2
        py = h // 2 - ph // 2 + int((1 - s) * 60)

        if s > 0.5:
            surf.blit(self.dim, (0, 0))

        panel = pygame.Surface((pw, ph), pygame.SRCALPHA)
        panel.fill((*PANEL, int(228 * s)))
        # kenarlık
        pygame.draw.rect(panel, (*PURPLE, int(150 * s)), panel.get_rect(), 2)
        glow_rect = panel.get_rect().inflate(8, 8)
        pygame.draw.rect(panel, (*PURPLE, int(40 * s)), glow_rect, 2)
        # köşe vurguları
        L = 18
        for (x, y, dx, dy) in ((0, 0, 1, 1), (pw, 0, -1, 1), (0, ph, 1, -1), (pw, ph, -1, -1)):
            pygame.draw.line(panel, (*PURPLE_BRIGHT, int(230 * s)), (x, y), (x + dx * L, y), 2)
            pygame.draw.line(panel, (*PURPLE_BRIGHT, int(230 * s)), (x, y), (x, y + dy * L), 2)

        # başlık çubuğu
        hh = int(44 * k)
        pygame.draw.line(panel, (*PURPLE, int(120 * s)), (0, hh), (pw, hh), 1)
        panel.blit(self.f_big.render("SOHBET PROTOKOLÜ", True, (*PURPLE_BRIGHT, int(240 * s))),
                   (int(18 * k), hh // 2 - self.f_big.get_height() // 2))
        chan = self.f_small.render("KANAL: ŞİFRELİ  •  KUANTUM-BANT", True, (*PURPLE, int(190 * s)))
        panel.blit(chan, (pw - chan.get_width() - int(18 * k),
                          hh // 2 - chan.get_height() // 2))
        if (self.t * 1.4) % 1 < 0.6:
            pygame.draw.circle(panel, (*MAGENTA, int(230 * s)), (int(10 * k), hh // 2), int(4 * k))

        # giriş alanı
        ih = int(52 * k)
        input_rect = pygame.Rect(int(14 * k), ph - ih - int(12 * k),
                                 pw - int(28 * k), ih)
        pygame.draw.rect(panel, (*INPUT, int(220 * s)), input_rect)
        pygame.draw.rect(panel, (*PURPLE, int(140 * s)), input_rect, 1)
        prompt = self.f_mid.render(">", True, (*MAGENTA, int(230 * s)))
        panel.blit(prompt, (input_rect.x + int(12 * k),
                            input_rect.y + ih // 2 - prompt.get_height() // 2))
        txt_surf = self.f_mid.render(self.input_text, True, (*WHITE, int(240 * s)))
        tx = input_rect.x + int(30 * k)
        panel.blit(txt_surf, (tx, input_rect.y + ih // 2 - txt_surf.get_height() // 2))
        if self.chat_open and (self.t * 2.2) % 1 < 0.55:
            cxcur = tx + txt_surf.get_width() + 2
            pygame.draw.rect(panel, (*PURPLE_BRIGHT, int(220 * s)),
                             (cxcur, input_rect.y + int(10 * k), 2, ih - int(20 * k)))

        hint = self.f_small.render("[ENTER] GÖNDER    [ESC] PANELİ KAPAT", True,
                                   (*PURPLE, int(150 * s)))
        panel.blit(hint, (int(16 * k), ph - int(10 * k) - 0))

        # mesaj geçmişi (en alttan yukarı)
        msg_top = hh + int(12 * k)
        msg_bottom = input_rect.y - int(10 * k)
        max_w = pw - int(44 * k)
        entries = list(self.history)
        if self.bubble_target:
            entries.append(("jarvis", self.bubble_target[:int(self.reveal_n)]))
        y = msg_bottom
        for who, text in reversed(entries):
            if y < msg_top + int(20 * k):
                break
            lines = wrap_text(text, self.f_mid, max_w - int(60 * k))
            tag = "BUBBLE ▸" if who == "jarvis" else "SİZ ▸"
            tag_col = (*PURPLE_BRIGHT, int(235 * s)) if who == "jarvis" else (*MAGENTA, int(235 * s))
            body_col = (*METIN2, int(235 * s)) if who == "jarvis" else (*WHITE, int(235 * s))
            for j, ln in enumerate(reversed(lines)):
                y -= self.f_mid.get_linesize()
                if y < msg_top:
                    break
                panel.blit(self.f_mid.render(ln, True, body_col), (int(22 * k) + int(64 * k), y))
            y_first = y
            panel.blit(self.f_small.render(tag, True, tag_col), (int(22 * k), y_first))
            y -= int(8 * k)

        surf.blit(panel, (px, py))

    def draw_mail_panel(self, surf):
        s = self.mail_slide
        if s < 0.02:
            return
        w, h, k = self.w, self.h, self.k
        pw = min(int(w * 0.58), int(900 * k))
        ph = min(int(h * 0.80), int(720 * k))
        px = w // 2 - pw // 2
        py = h // 2 - ph // 2 + int((1 - s) * 60)

        if s > 0.5:
            surf.blit(self.dim, (0, 0))

        panel = pygame.Surface((pw, ph), pygame.SRCALPHA)
        panel.fill((*PANEL, int(228 * s)))
        pygame.draw.rect(panel, (*PURPLE, int(150 * s)), panel.get_rect(), 2)
        L = 18
        for (x, y, dx, dy) in ((0, 0, 1, 1), (pw, 0, -1, 1), (0, ph, 1, -1), (pw, ph, -1, -1)):
            pygame.draw.line(panel, (*PURPLE_BRIGHT, int(230 * s)), (x, y), (x + dx * L, y), 2)
            pygame.draw.line(panel, (*PURPLE_BRIGHT, int(230 * s)), (x, y), (x, y + dy * L), 2)

        hh = int(44 * k)
        pygame.draw.line(panel, (*PURPLE, int(120 * s)), (0, hh), (pw, hh), 1)
        mx, my = pygame.mouse.get_pos()
        etkin = s > 0.9
        self._mail_yildiz_rects = []
        self._mail_satir_rects = []
        self._mail_buton_rects = []
        self._mail_renk_rects = []
        pad = int(22 * k)
        bh = self.f_small.get_height() + int(10 * k)

        def buton(metin, x, y, aksiyon, renk=PURPLE_BRIGHT, sag=False):
            yuzey = self.f_small.render(metin, True, (*renk, int(235 * s)))
            bw = yuzey.get_width() + int(20 * k)
            bx = x - bw if sag else x
            rect_abs = pygame.Rect(px + bx, py + y, bw, bh)
            ustunde = etkin and rect_abs.collidepoint(mx, my)
            zemin = pygame.Surface((bw, bh), pygame.SRCALPHA)
            zemin.fill((*PURPLE, int((90 if ustunde else 30) * s)))
            panel.blit(zemin, (bx, y))
            pygame.draw.rect(panel, (*PURPLE, int(160 * s)), (bx, y, bw, bh), 1)
            panel.blit(yuzey, (bx + int(10 * k), y + int(5 * k)))
            self._mail_buton_rects.append((rect_abs, aksiyon))
            return bw

        by = (hh - bh) // 2
        kapat_w = buton("KAPAT ✕", pw - int(14 * k), by, "kapat", sag=True)
        okunmamis = sum(1 for m in self.mailler if not m.get("okundu", True))

        if self.mail_secili is not None and self._mail_bul(self.mail_secili) is None:
            self.mail_secili = None  # liste güncellenirken mail düştüyse listeye dön

        # ======================= LİSTE GÖRÜNÜMÜ =======================
        if self.mail_secili is None:
            panel.blit(self.f_big.render("MAİLLER", True, (*PURPLE_BRIGHT, int(240 * s))),
                       (pad, hh // 2 - self.f_big.get_height() // 2))
            adet = self.f_small.render(f"{len(self.mailler)} MAİL  •  {okunmamis} OKUNMAMIŞ", True,
                                       (*MAGENTA, int(210 * s)))
            panel.blit(adet, (pw - int(14 * k) - kapat_w - int(16 * k) - adet.get_width(),
                              hh // 2 - adet.get_height() // 2))

            top = hh + int(8 * k)
            bottom = ph - int(34 * k)
            row_h = self._mail_satir_h = int(60 * k)
            alan = pygame.Rect(0, top, pw, bottom - top)
            alan_abs = alan.move(px, py)
            n = len(self.mailler)
            self._mail_maks_kaydir = max(0.0, n * row_h - alan.h)
            self.mail_kaydir_hedef = clamp(self.mail_kaydir_hedef, 0, self._mail_maks_kaydir)
            self.mail_kaydir = clamp(self.mail_kaydir, 0, self._mail_maks_kaydir)
            bar_w = int(10 * k)

            if not self.mailler:
                bos = self.f_mid.render("Henüz mail yok.", True, (*PURPLE, int(200 * s)))
                panel.blit(bos, (pad, top + int(10 * k)))
            else:
                panel.set_clip(alan)
                ilk = int(self.mail_kaydir // row_h)
                for i in range(ilk, min(n, ilk + alan.h // row_h + 2)):
                    mail = self.mailler[i]
                    ry = top + i * row_h - int(self.mail_kaydir)
                    rect = pygame.Rect(int(8 * k), ry, pw - int(16 * k) - bar_w, row_h - int(4 * k))
                    rect_abs = rect.move(px, py).clip(alan_abs)
                    if rect_abs.w <= 0 or rect_abs.h <= 0:
                        continue
                    okundu = mail.get("okundu", True)
                    if etkin and rect_abs.collidepoint(mx, my):
                        zemin = pygame.Surface(rect.size, pygame.SRCALPHA)
                        zemin.fill((*PURPLE, int(46 * s)))
                        panel.blit(zemin, rect.topleft)
                    if not okundu:
                        pygame.draw.circle(panel, (*MAGENTA, int(240 * s)),
                                           (rect.x + int(10 * k), rect.y + int(16 * k)), max(3, int(4 * k)))
                    yildizli = bool(mail.get("yildiz"))
                    yildiz_surf = self.f_mid.render("★" if yildizli else "☆", True,
                        (255, 214, 92, int(240 * s)) if yildizli else (*SOLUK2, int(200 * s)))
                    sx, sy = rect.x + int(22 * k), rect.y + int(4 * k)
                    panel.blit(yildiz_surf, (sx, sy))
                    yr = pygame.Rect(px + sx, py + sy, max(yildiz_surf.get_width(), int(26 * k)),
                                     max(yildiz_surf.get_height(), int(26 * k))).clip(alan_abs)
                    if yr.w > 0 and yr.h > 0:
                        self._mail_yildiz_rects.append((yr, mail.get("id")))
                    self._mail_satir_rects.append((rect_abs, mail.get("id")))

                    text_x = rect.x + int(22 * k) + int(30 * k)
                    sag = rect.right - int(10 * k)
                    tarih = self.f_small.render(kisa_tarih(mail.get("tarih")), True,
                                                (*SOLUK2, int(210 * s)))
                    panel.blit(tarih, (sag - tarih.get_width(), rect.y + int(6 * k)))
                    baslik = fit_text(f"{kisa_gonderen(mail.get('kimden'))}  —  {mail.get('konu', '')}",
                                      self.f_mid, sag - tarih.get_width() - int(12 * k) - text_x)
                    renk = (*WHITE, int(240 * s)) if not okundu else (*SOLUK, int(215 * s))
                    panel.blit(self.f_mid.render(baslik, True, renk), (text_x, rect.y + int(3 * k)))
                    ozet = fit_text(mail.get("ozet", ""), self.f_small, sag - text_x)
                    renk2 = (*METIN2, int(210 * s)) if not okundu else (*SOLUK2, int(190 * s))
                    panel.blit(self.f_small.render(ozet, True, renk2),
                               (text_x, rect.y + int(3 * k) + self.f_mid.get_linesize() + int(2 * k)))
                    pygame.draw.line(panel, (*PURPLE_DIM, int(80 * s)),
                                     (rect.x, rect.bottom + int(1 * k)), (rect.right, rect.bottom + int(1 * k)), 1)
                panel.set_clip(None)
                if self._mail_maks_kaydir > 0:  # kaydırma çubuğu
                    thumb = max(int(30 * k), int(alan.h * alan.h / (n * row_h)))
                    ty = top + int((alan.h - thumb) * (self.mail_kaydir / self._mail_maks_kaydir))
                    pygame.draw.rect(panel, (*PURPLE, int(150 * s)),
                                     (pw - int(10 * k), ty, int(4 * k), thumb), border_radius=2)
            ipucu = "[TEKERLEK] KAYDIR  •  [TIKLA] MAİLİ AÇ  •  [M] / [ESC] KAPAT"

        # ======================= MAİL AÇIK =======================
        else:
            mail = self._mail_bul(self.mail_secili)
            buton("←  GERİ", int(14 * k), by, "geri")
            panel.blit(self.f_big.render("MAİL", True, (*PURPLE_BRIGHT, int(240 * s))),
                       (pad + int(110 * k), hh // 2 - self.f_big.get_height() // 2))
            y = hh + int(14 * k)
            genis = pw - 2 * pad
            for ln in wrap_text(mail.get("konu") or "(konu yok)", self.f_big, genis)[:3]:
                panel.blit(self.f_big.render(ln, True, (*WHITE, int(245 * s))), (pad, y))
                y += self.f_big.get_linesize()
            y += int(6 * k)
            for etiket, deger in (("KİMDEN", mail.get("kimden", "")), ("TARİH", uzun_tarih(mail.get("tarih")))):
                if not deger:
                    continue
                panel.blit(self.f_small.render(etiket, True, (*ETIKET, int(220 * s))), (pad, y))
                panel.blit(self.f_small.render(fit_text(deger, self.f_small, genis - int(80 * k)), True,
                                               (*METIN2, int(230 * s))), (pad + int(80 * k), y))
                y += self.f_small.get_linesize() + int(2 * k)
            y += int(8 * k)
            pygame.draw.line(panel, (*PURPLE_DIM, int(120 * s)), (pad, y), (pw - pad, y), 1)

            top_b = y + int(10 * k)
            bottom_b = ph - int(116 * k)
            ic = self.mail_icerik.get(mail.get("id"))
            if ic is None:
                metin = "Yükleniyor…"
            elif ic.get("hata"):
                metin = f"⚠ {ic['hata']}"
            elif ic.get("govde"):
                metin = ic["govde"]
            else:
                metin = ((ic.get("ozet") or mail.get("ozet") or "") +
                         "\n\n(Bu mailin tam metni kayıtlı değil, sadece özet gösteriliyor.)")
            maks_w = pw - 2 * pad - int(12 * k)
            anahtar = (mail.get("id"), maks_w, metin)
            if self._mail_sarma_onbellek is None or self._mail_sarma_onbellek[0] != anahtar:
                self._mail_sarma_onbellek = (anahtar, wrap_paragraphs(metin, self.f_mid, maks_w))
            satirlar = self._mail_sarma_onbellek[1]
            lh = self.f_mid.get_linesize() + int(2 * k)
            alan = pygame.Rect(pad, top_b, pw - 2 * pad, bottom_b - top_b)
            self._mail_icerik_maks = max(0.0, len(satirlar) * lh - alan.h)
            self.mail_icerik_kaydir_hedef = clamp(self.mail_icerik_kaydir_hedef, 0, self._mail_icerik_maks)
            self.mail_icerik_kaydir = clamp(self.mail_icerik_kaydir, 0, self._mail_icerik_maks)
            panel.set_clip(alan)
            ilk = int(self.mail_icerik_kaydir // lh)
            for i in range(ilk, min(len(satirlar), ilk + alan.h // lh + 2)):
                if satirlar[i]:
                    panel.blit(self.f_mid.render(satirlar[i], True, (*METIN2, int(235 * s))),
                               (alan.x, alan.y + i * lh - int(self.mail_icerik_kaydir)))
            panel.set_clip(None)
            if self._mail_icerik_maks > 0:
                thumb = max(int(30 * k), int(alan.h * alan.h / (len(satirlar) * lh)))
                ty = alan.y + int((alan.h - thumb) * (self.mail_icerik_kaydir / self._mail_icerik_maks))
                pygame.draw.rect(panel, (*PURPLE, int(150 * s)),
                                 (pw - int(14 * k), ty, int(4 * k), thumb), border_radius=2)

            sabit = self._sabit_bul(mail.get("id"))
            by2 = ph - int(106 * k)
            x = pad
            x += buton("★ YILDIZI KALDIR" if mail.get("yildiz") else "☆ YILDIZLA", x, by2, "yildiz",
                       renk=(255, 214, 92)) + int(10 * k)
            x += buton("◉ HOLOGRAMDAN KALDIR" if sabit else "◉ HOLOGRAMA KOY", x, by2, "pin",
                       renk=tuple(sabit["renk"]) if sabit else (255, 130, 130)) + int(10 * k)
            buton("GÖNDERİCİYİ SUSTUR", x, by2, "sustur")
            # parçacık rengi seçimi (hologramdaysa seçince hemen değişir)
            gecerli = tuple(sabit["renk"]) if sabit else tuple(self.parcacik_renk_secimi)
            sy, sw = ph - int(74 * k), int(18 * k)
            etiket = "PARÇACIK RENGİ"
            panel.blit(self.f_small.render(etiket, True, (*ETIKET, int(220 * s))),
                       (pad, sy + (sw - self.f_small.get_height()) // 2))
            sx = pad + self.f_small.size(etiket)[0] + int(14 * k)
            for _ad, rgb in MAIL_RENKLERI:
                pygame.draw.rect(panel, (*rgb, int(235 * s)), (sx, sy, sw, sw), border_radius=3)
                if tuple(rgb) == gecerli:
                    pygame.draw.rect(panel, (255, 255, 255, int(240 * s)),
                                     (sx - 3, sy - 3, sw + 6, sw + 6), 2, border_radius=4)
                self._mail_renk_rects.append((pygame.Rect(px + sx, py + sy, sw, sw), list(rgb)))
                sx += sw + int(9 * k)
            if self.t < self.mail_not[1]:
                panel.blit(self.f_small.render(fit_text(self.mail_not[0], self.f_small, pw - 2 * pad), True,
                                               (*MAGENTA, int(230 * s))),
                           (pad, ph - int(48 * k)))
            ipucu = "[ESC] / [←] GERİ  •  [TEKERLEK] KAYDIR  •  [M] KAPAT"

        hint = self.f_small.render(ipucu, True, (*PURPLE, int(150 * s)))
        panel.blit(hint, (int(16 * k), ph - int(24 * k)))
        surf.blit(panel, (px, py))

    def draw_boot(self, surf):
        if self.booted:
            return
        w, h, k = self.w, self.h, self.k
        surf.fill(BG)
        bx, by = int(w * 0.18), int(h * 0.34)
        head = self.f_big.render("B.U.B.B.L.E  —  GÜVENLİ ÇEKİRDEK ÖNYÜKLEME", True, PURPLE_BRIGHT)
        surf.blit(head, (bx, by - int(50 * k)))
        for start, line in BOOT_LINES:
            if self.boot_t >= start:
                shown = line[:int((self.boot_t - start) * 60) + 1]
                surf.blit(self.f_mono.render("> " + shown, True, PURPLE), (bx, by))
            by += int(26 * k)
        # ilerleme çubuğu
        prog = clamp(self.boot_t / BOOT_DUR, 0, 1)
        bw = int(w * 0.36)
        pygame.draw.rect(surf, PURPLE_DEEP, (bx, by + int(16 * k), bw, int(8 * k)))
        pygame.draw.rect(surf, PURPLE, (bx, by + int(16 * k), int(bw * prog), int(8 * k)))
        pygame.draw.rect(surf, PURPLE_BRIGHT, (bx, by + int(16 * k), bw, int(8 * k)), 1)
        surf.blit(self.scanlines, (0, 0))

    def apply_glitch(self, surf):
        if self.t >= self.glitch_until:
            return
        w, h = self.w, self.h
        for _ in range(3):
            gy = random.randint(0, h - 24)
            gh = random.randint(4, 18)
            dx = random.randint(-26, 26)
            try:
                band = surf.subsurface(pygame.Rect(0, gy, w, gh)).copy()
            except ValueError:
                continue
            surf.blit(band, (dx, gy))
        y = random.randint(0, h - 1)
        pygame.draw.line(surf, blend(BG, MAGENTA, 0.5), (0, y), (w, y), 1)

    # ------------------------------------------------------------------
    # Ana döngü
    # ------------------------------------------------------------------
    def draw(self):
        surf = self.screen
        if not self.booted:
            self.draw_boot(surf)
            pygame.display.flip()
            return
        self.draw_background(surf)
        self.draw_grid(surf)
        self.draw_data_streams(surf)
        self.draw_orb(surf)
        self.draw_orb_frame(surf)
        self.draw_hud(surf)
        self.draw_parcacik_etiketleri(surf)
        self.draw_chat_panel(surf)
        self.draw_mail_panel(surf)
        self.apply_glitch(surf)
        # tarama bandı
        bh = self.scanband.get_height()
        by = int((self.t * self.h * 0.14) % (self.h + bh)) - bh
        surf.blit(self.scanband, (0, by))
        surf.blit(self.scanlines, (0, 0))
        surf.blit(self.vignette, (0, 0))
        pygame.display.flip()

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.TEXTINPUT:
                if self.chat_open and self.booted:
                    self.input_text = (self.input_text + event.text)[-200:]
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.mail_panel_open:
                    self._mail_tiklama(event.pos)
                elif not self.chat_open and self.booted:
                    self._parcacik_tiklama(event.pos)
            elif event.type == pygame.MOUSEWHEEL:
                if self.mail_panel_open:
                    self._mail_kaydir_adim(-event.y)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if self.chat_open:
                        self.close_chat()
                    elif self.mail_panel_open:
                        if self.mail_secili is not None:
                            self._mail_geri()
                        else:
                            self.close_mail_panel()
                    else:
                        self.running = False
                elif self.chat_open:
                    if event.key == pygame.K_RETURN or event.key == pygame.K_KP_ENTER:
                        self.send_message()
                    elif event.key == pygame.K_BACKSPACE:
                        self.input_text = self.input_text[:-1]
                elif self.mail_panel_open:
                    if event.key == pygame.K_m:
                        self.close_mail_panel()
                    elif event.key in (pygame.K_BACKSPACE, pygame.K_LEFT) and self.mail_secili is not None:
                        self._mail_geri()
                    elif event.key == pygame.K_DOWN:
                        self._mail_kaydir_adim(1)
                    elif event.key == pygame.K_UP:
                        self._mail_kaydir_adim(-1)
                    elif event.key == pygame.K_PAGEDOWN:
                        self._mail_kaydir_adim(5)
                    elif event.key == pygame.K_PAGEUP:
                        self._mail_kaydir_adim(-5)
                elif self.booted:
                    if event.key in (pygame.K_c, pygame.K_RETURN, pygame.K_KP_ENTER):
                        self.open_chat()
                    elif event.key == pygame.K_m:
                        self.open_mail_panel()
                    elif event.key == pygame.K_SPACE:
                        self.ripples.append({"r": self.R * 1.05, "a": 230.0})

    def _tema_kontrol(self):
        """Tema dosyası değiştiyse (sohbet penceresinden seçildi) renkleri yeniler."""
        damga = _tema_damga()
        if damga != self._tema_damgasi:
            self._tema_damgasi = damga
            tema_uygula()
            self.build_overlays()
            self._glow_onbellek.clear()

    def run(self):
        print("Bubble hologram başlatıldı — [C] Sohbet, [SPACE] Enerji dalgası, [ESC] Çıkış")
        self.fps = FPS
        self._tema_damgasi = _tema_damga()
        while self.running:
            if self.frame % 30 == 0:
                self._tema_kontrol()
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            self.fps = int(self.clock.get_fps())
            self.handle_events()
            self.update(dt)
            self.draw()
            self.frame += 1
            if AUTO_EXIT and self.frame >= AUTO_EXIT:
                self.running = False
        pygame.quit()


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    BubbleApp().run()

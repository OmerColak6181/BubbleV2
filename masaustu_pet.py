#!/usr/bin/env python3
"""
Masaüstü AI Pet - v3
----------------------
Ekranda dolaşan, konuşan, senin cevaplarını dinleyen VE sunucularını
kontrol edebilen küçük bir masaüstü arkadaşı.

Yenilikler (v3):
- Sirk/karnaval temalı, renkli gradyanlı, kuyruklu konuşma balonu
- Sunucu kontrolü: pete "müzik durum", "müzik başlat", "oyun durdur" gibi
  yazarak ~/muzik-sunucu ve ~/meyve-oyunu projelerini yönetebilirsin
  (SERVERS sözlüğünü kendi klasörlerine göre düzenleyebilirsin)
- ~/.config/masaustu-pet.env dosyasından API key okuma desteği
  (systemd servisi ve elle export etmek istemeyenler için)

v2'den kalanlar:
- Tıklayınca yazı kutusu açılır, ona cevap yazabilirsin
- Sistem tepsisinde simge + sağ tık menüsünde "Çıkış" -> düzgün kapatma
- Pencere artık klavye odağını çalmıyor, başka yerde yazarken karışmıyor
- Her zaman en üstte kalması güçlendirildi
- Aynı hazır cümle art arda tekrar etmiyor

Kurulum:
    pip install PyQt6 requests psutil --break-system-packages

Çalıştırma:
    export OPENROUTER_API_KEY="senin-api-keyin"   # https://openrouter.ai/keys
    python3 masaustu_pet.py

    (ya da key'i export etmek yerine ~/.config/masaustu-pet.env dosyasına
    OPENROUTER_API_KEY=... satırı olarak yazabilirsin)

Sunucu komutları (cevap kutusuna yaz):
    "müzik durum" / "oyun durum" / "durum"  -> tüm sunucuların durumu
    "müzik başlat" / "müzik durdur"
    "oyun başlat" / "oyun durdur"

Dosya/klasör komutları (~/bubble-klasoru içinde, AI'ya GİTMEZ, kota harcamaz):
    "listele"                    -> klasördeki dosyaları göster
    "oku <dosya>"                -> içeriğini göster
    "yaz <dosya>: <içerik>"      -> dosyayı oluştur/üstüne yaz
    "ekle <dosya>: <içerik>"     -> dosyanın sonuna ekle
    "not <metin>"                -> notlar.txt'ye zaman damgalı not ekle
    "sil kalıcı <dosya>"         -> dosyayı sil (kazayla silmeyi önlemek için
                                     "kalıcı" kelimesi zorunlu)
    "vault ara <sorgu>"          -> Obsidian notların + notlar.txt içinde
                                     arama yapar (AI'ya gitmez, kota harcamaz)
    "vault yenile"               -> notları elle yeniden indeksler

Not: Genel sohbette (yukarıdaki komutlardan biri eşleşmezse) Bubble artık
Obsidian vault'undaki ve notlar.txt'deki ilgili notları otomatik olarak
prompt'a ekliyor (vault_qa.py, Gemini embedding ile).

Araştırma / agent modu (AI KOTASINI KULLANIR, birkaç saniye sürebilir):
    "araştır <konu>"             -> DuckDuckGo'da arar, ilk birkaç kaynağı
                                     okur, bir yazı yazar ve bubble-klasoru
                                     içine dosya olarak kaydeder

AI sağlayıcısı: varsayılan OpenRouter (ücretsiz model). DeepSeek'e geçmek
istersen ~/.config/masaustu-pet.env dosyana AI_API_URL / AI_API_KEY /
AI_MODEL satırlarını ekle (dosyanın içindeki yorum satırlarına bak).

Otomatik başlatma: install_autostart.sh scriptine bak.

Kapatmak için: sistem tepsisindeki simgeye sağ tık -> Çıkış
Arka planda takılı kalmış eski kopyaları temizlemek için terminalde:
    pkill -f masaustu_pet.py
"""

import os
import sys
import json
import signal
import random
import platform
import re
import subprocess
import urllib.parse
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QLineEdit, QSystemTrayIcon, QMenu, QPushButton
)
from PyQt6.QtCore import Qt, QTimer, QPoint, QRectF, QPointF
from PyQt6.QtGui import (
    QPainter, QColor, QFont, QMouseEvent, QIcon, QPixmap, QAction,
    QLinearGradient, QRadialGradient, QBrush, QPen, QPolygonF, QPainterPath,
    QImage,
)

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False


def _load_env_file():
    """API key'leri iki yerden okumaya çalışır (ilk bulduğunu kullanır,
    zaten export edilmiş bir şeye dokunmaz):
    1) script ile aynı klasördeki .env (Windows/taşınabilir kurulumlar için)
    2) ~/.config/masaustu-pet.env (eski Linux kurulumu)"""
    candidates = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
        os.path.expanduser("~/.config/masaustu-pet.env"),
    ]
    for env_path in candidates:
        if not os.path.exists(env_path):
            continue
        try:
            with open(env_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    os.environ.setdefault(key, value)
        except OSError:
            pass


_load_env_file()  # UPDATE_TOKEN vb. asagida okunmadan once .env yuklenmis olsun


# ============================================================
# OTOMATIK GUNCELLEME (self-update)
# ------------------------------------------------------------
# Bubble her 6 saatte bir (ve acilista bir kere), asagidaki GitHub
# reposundaki version.txt'yi kontrol eder. Sayı, gomulu CURRENT_VERSION'dan
# buyukse, ayni repodaki masaustu_pet.py'nin GUNCEL halini indirip
# kullanicinin diskine (LOCALAPPDATA\Bubble\) kaydeder ve Bubble'i
# yeniden baslatir. Bir sonraki her acilista, once bu indirilmis "canli"
# kopya var mi ve gomulu surumden yeni mi diye bakilir, oyleyse DOGRUDAN
# o calistirilir (yeniden derlemeye gerek kalmadan kod guncellenmis olur).
#
# KURULUM (bir kere yapman yeterli):
#   1) GitHub'da PRIVATE bir repo ac (orn: "bubble-guncelleme").
#   2) Icine iki dosya koy: "version.txt" (icinde sadece "1" yazsin) ve
#      "masaustu_pet.py" (bu dosyanin guncel hali, ayni bu).
#   3) GitHub -> Settings -> Developer settings -> Fine-grained tokens'tan,
#      SADECE bu repoya "Contents: Read-only" izni olan bir token uret.
#   4) Asagidaki UPDATE_OWNER / UPDATE_REPO'yu kendi kullanici adin/repo
#      adinla degistir, token'i ~/.config/masaustu-pet.env dosyana
#      "BUBBLE_UPDATE_TOKEN=..." satiri olarak ekle (koda gomme).
#
# YENI SURUM YAYINLAMAK ICIN (rebuild GEREKMEZ):
#   GitHub'daki masaustu_pet.py'yi guncelle, version.txt'deki sayiyi bir
#   arttir (orn "1" -> "2"). Hepsi bu - tum Bubble'lar en gec 6 saat
#   icinde kendiliginden guncellenir.
# ============================================================

UPDATE_OWNER = os.environ.get("BUBBLE_UPDATE_OWNER", "").strip()   # <-- github kullanici adin
UPDATE_REPO = os.environ.get("BUBBLE_UPDATE_REPO", "").strip()     # <-- private repo adi
UPDATE_BRANCH = os.environ.get("BUBBLE_UPDATE_BRANCH", "main").strip()
UPDATE_TOKEN = os.environ.get("BUBBLE_UPDATE_TOKEN", "").strip()   # <-- salt-okunur token

CURRENT_VERSION = 1  # <-- her yeni EXE derlemesinde bunu arttirmayi unutma

_UPDATE_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Bubble"
)
# Onemli: bu dosyalar _UPDATE_DIR icine ORIJINAL adlariyla indirilir (ozel
# "_live" eki YOK) - cunku masaustu_pet_live.py "import bubble_server" /
# "from vault_qa import ..." yaptiginda, Python bu modulleri _UPDATE_DIR'da
# ayni isimle bulabilsin diye (asagida sys.path'e ekleniyor).
_SYNC_FILES = ["masaustu_pet.py", "vault_qa.py", "bubble_server.py"]
_LIVE_SOURCE_PATH = os.path.join(_UPDATE_DIR, "masaustu_pet.py")
_LIVE_VERSION_PATH = os.path.join(_UPDATE_DIR, "live_version.txt")
_AUTO_UPDATE_FLAG_PATH = os.path.join(_UPDATE_DIR, "auto_update.txt")


def _gh_get_raw(path: str) -> str:
    """GitHub private repodan bir dosyanin duz metin icerigini indirir."""
    import base64
    url = f"https://api.github.com/repos/{UPDATE_OWNER}/{UPDATE_REPO}/contents/{path}"
    headers = {"Accept": "application/vnd.github.v3+json"}
    if UPDATE_TOKEN:
        headers["Authorization"] = f"token {UPDATE_TOKEN}"
    resp = requests.get(url, headers=headers, params={"ref": UPDATE_BRANCH}, timeout=12)
    resp.raise_for_status()
    return base64.b64decode(resp.json()["content"]).decode("utf-8")


def _local_live_version() -> int:
    try:
        with open(_LIVE_VERSION_PATH, "r", encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return CURRENT_VERSION


def _auto_update_enabled() -> bool:
    try:
        with open(_AUTO_UPDATE_FLAG_PATH, "r", encoding="utf-8") as f:
            return f.read().strip() != "off"
    except OSError:
        return True  # varsayilan: acik


def _set_auto_update(enabled: bool):
    os.makedirs(_UPDATE_DIR, exist_ok=True)
    with open(_AUTO_UPDATE_FLAG_PATH, "w", encoding="utf-8") as f:
        f.write("on" if enabled else "off")


def check_for_update() -> bool:
    """GitHub'daki surumu kontrol eder; yeniyse TUM dosyalari (masaustu_pet.py
    + vault_qa.py + bubble_server.py) indirip diske yazar. Yeni bir surum
    uygulandiysa True doner (bu durumda restart_app() cagrilmali)."""
    if not (HAS_REQUESTS and UPDATE_TOKEN and UPDATE_OWNER and UPDATE_REPO):
        return False  # ayarlanmamis, sessizce atla
    remote_version = int(_gh_get_raw("version.txt").strip())
    if remote_version <= _local_live_version():
        return False

    os.makedirs(_UPDATE_DIR, exist_ok=True)
    fetched = {}
    for fname in _SYNC_FILES:
        try:
            source = _gh_get_raw(fname)
        except Exception as exc:
            if fname == "masaustu_pet.py":
                raise  # asil dosya inemezse guncelleme tamamen basarisiz sayilmali
            print(f"[update] {fname} atlandi (repo'da yok olabilir): {exc}", file=sys.stderr)
            continue
        compile(source, fname, "exec")  # bozuksa burada patlar, HICBIR dosya yazilmaz
        fetched[fname] = source

    for fname, source in fetched.items():
        with open(os.path.join(_UPDATE_DIR, fname), "w", encoding="utf-8") as f:
            f.write(source)
    with open(_LIVE_VERSION_PATH, "w", encoding="utf-8") as f:
        f.write(str(remote_version))
    return True


def restart_app():
    """Bubble'i kapatip yeniden acar (yeni surum boylece devreye girer)."""
    try:
        if getattr(sys, "frozen", False):
            # Derlenmis .exe: sys.executable Bubble.exe'nin kendisi, ekstra
            # argumana gerek yok.
            subprocess.Popen([sys.executable])
        else:
            # "python3 masaustu_pet.py" ile calisan gelistirme modu: script
            # yolunu da vermezsek bos bir Python konsolu acilir.
            subprocess.Popen([sys.executable] + sys.argv)
    except Exception as exc:
        print(f"[update] yeniden baslatma basarisiz: {exc}", file=sys.stderr)
        return
    os._exit(0)


def _maybe_run_live_copy():
    """Daha once indirilmis, gomulu surumden daha yeni bir kopya varsa,
    bu donmus/derlenmis kod yerine ONU calistirir."""
    if os.environ.get("BUBBLE_NO_SELFUPDATE") or not os.path.exists(_LIVE_SOURCE_PATH):
        return
    if _local_live_version() <= CURRENT_VERSION:
        return  # indirilen kopya gomuluden yeni degil, gomulu kodla devam
    try:
        with open(_LIVE_SOURCE_PATH, "r", encoding="utf-8") as f:
            source = f.read()
        code = compile(source, _LIVE_SOURCE_PATH, "exec")
    except Exception as exc:
        print(f"[update] indirilen surum bozuk, gomulu surumle devam ediliyor: {exc}", file=sys.stderr)
        return
    os.environ["BUBBLE_NO_SELFUPDATE"] = "1"  # ic ice calismasin
    # _UPDATE_DIR'i sys.path'in EN BASINA koy - yoksa "import bubble_server" /
    # "from vault_qa import ..." indirilen YENI kopyalari degil, orijinal
    # kurulum klasorundeki ESKI dosyalari bulur (once ondan bu yuzden
    # "sunucu ozelligi gelmiyor" gibi sorunlar cikiyordu).
    if _UPDATE_DIR not in sys.path:
        sys.path.insert(0, _UPDATE_DIR)
    exec(code, {"__name__": "__main__", "__file__": _LIVE_SOURCE_PATH})
    sys.exit(0)


_maybe_run_live_copy()

try:
    from vault_qa import get_context_for_query, build_index
    HAS_VAULT_QA = True
except ImportError:
    HAS_VAULT_QA = False

try:
    import bubble_server
    HAS_BUBBLE_SERVER = True
except ImportError:
    HAS_BUBBLE_SERVER = False


def _load_ai_config():
    global OPENROUTER_API_KEY, AI_API_URL, AI_API_KEY, AI_MODEL
    global RESEARCH_API_URL, RESEARCH_API_KEY, RESEARCH_MODEL
    OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
    AI_API_URL = os.environ.get("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions").strip()
    AI_API_KEY = os.environ.get("AI_API_KEY", "").strip() or OPENROUTER_API_KEY
    AI_MODEL = os.environ.get("AI_MODEL", "openai/gpt-oss-20b:free").strip()
    RESEARCH_API_URL = os.environ.get("RESEARCH_API_URL", "").strip() or AI_API_URL
    RESEARCH_API_KEY = os.environ.get("RESEARCH_API_KEY", "").strip() or AI_API_KEY
    RESEARCH_MODEL = os.environ.get("RESEARCH_MODEL", "").strip() or AI_MODEL


_load_ai_config()

# Terminal komutu (tool-calling) için: OpenRouter'daki ücretsiz model
# fonksiyon çağırmayı desteklemiyor, bu yüzden destekleyen Groq'u (zaten
# RESEARCH_* olarak .env'de tanımlı) tercih ediyoruz.
TOOLS_API_URL = RESEARCH_API_URL
TOOLS_API_KEY = RESEARCH_API_KEY
TOOLS_MODEL = RESEARCH_MODEL

# WhatsApp köprüsü (whatsapp-bubble/index.js), mesajları diske
# gecmis.json olarak yazıyor - Bubble "Ensar'la ne konuştuk" gibi sorularda
# bu dosyayı doğrudan okuyor (aşağıda WHATSAPP_GECMIS_PATH).

# ---- Bubble'ın klasörü ----
# Bubble sadece bu klasörün İÇİNDE dosya okuyabilir/yazabilir/silebilir.
# Bu komutlar AI'ya HİÇ gitmez, tamamen yerel çalışır -> günlük AI kotanı yormaz.
BUBBLE_DIR = os.path.expanduser("~/bubble-klasoru")


def _ensure_workspace():
    os.makedirs(BUBBLE_DIR, exist_ok=True)


def _safe_path(filename: str):
    """Klasör dışına çıkışı (../.. gibi) engeller. Güvenli değilse None döner."""
    filename = filename.strip().strip('"').strip("'")
    if not filename:
        return None
    base = os.path.normpath(BUBBLE_DIR)
    target = os.path.normpath(os.path.join(base, filename))
    if target != base and not target.startswith(base + os.sep):
        return None
    return target


def list_workspace() -> str:
    _ensure_workspace()
    entries = sorted(os.listdir(BUBBLE_DIR))
    if not entries:
        return "bubble-klasoru şu an boş."
    lines = []
    for name in entries:
        full = os.path.join(BUBBLE_DIR, name)
        if os.path.isdir(full):
            lines.append(f"📁 {name}")
        else:
            size = os.path.getsize(full)
            lines.append(f"📄 {name} ({size} B)")
    return "\n".join(lines)


def read_workspace_file(filename: str) -> str:
    path = _safe_path(filename)
    if not path or not os.path.isfile(path):
        return f"'{filename}' bulunamadı."
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except Exception as e:
        return f"Okunamadı: {e}"
    if len(content) > 500:
        content = content[:500] + "\n... (devamı var, dosya uzun)"
    return content if content.strip() else "(dosya boş)"


def write_workspace_file(filename: str, content: str, append: bool = False) -> str:
    path = _safe_path(filename)
    if not path:
        return f"Geçersiz dosya adı: {filename}"
    _ensure_workspace()
    try:
        file_exists_with_content = append and os.path.exists(path) and os.path.getsize(path) > 0
        mode = "a" if append else "w"
        with open(path, mode, encoding="utf-8") as f:
            f.write(("\n" + content) if file_exists_with_content else content)
        return f"'{filename}' {'güncellendi' if append else 'kaydedildi'} ✅"
    except Exception as e:
        return f"Yazılamadı: {e}"


OBSIDIAN_VAULT_PATH = (
    os.environ.get("OBSIDIAN_VAULT_PATH", "").strip()
    or os.path.join(BUBBLE_DIR, "Obsidian Notlarım")
)
OBSIDIAN_NOTES_FILE = os.path.join(OBSIDIAN_VAULT_PATH, "Bubble Notlarım.md")


def append_note(text: str) -> str:
    _ensure_workspace()
    timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    line = f"[{timestamp}] {text}\n"

    # eski dosya (yedek/geri uyumluluk için, vault_qa hâlâ tarıyor)
    try:
        path = os.path.join(BUBBLE_DIR, "notlar.txt")
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass

    # asıl hedef: Obsidian vault'u -> Obsidian'dan da görünür/düzenlenebilir
    try:
        os.makedirs(os.path.dirname(OBSIDIAN_NOTES_FILE), exist_ok=True)
        with open(OBSIDIAN_NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(line)
        return "Not Obsidian'a kaydedildi 📝"
    except Exception as e:
        return f"Not kaydedilemedi: {e}"


def delete_workspace_file(filename: str) -> str:
    path = _safe_path(filename)
    if not path or not os.path.isfile(path):
        return f"'{filename}' bulunamadı."
    try:
        os.remove(path)
        return f"'{filename}' silindi 🗑️"
    except Exception as e:
        return f"Silinemedi: {e}"


def handle_file_command(text: str):
    """Kullanıcı mesajı bir dosya komutuysa cevabı döndürür (AI'ya gitmez),
    değilse None döner (normal AI akışına devam edilir).

    Komutlar:
        listele                        -> klasördeki dosyaları göster
        oku <dosya>                    -> içeriğini göster
        yaz <dosya>: <içerik>          -> dosyayı oluştur/üstüne yaz
        ekle <dosya>: <içerik>         -> dosyanın sonuna ekle
        not <metin>                    -> notlar.txt'ye zaman damgalı not ekle
        sil kalıcı <dosya>             -> dosyayı sil (kazayla silmeyi önlemek
                                           için "kalıcı" kelimesi zorunlu)
    """
    t = text.strip()
    tl = t.lower()

    if tl in ("listele", "dosyalar", "klasör", "klasor", "klasördekiler"):
        return list_workspace()

    m = re.match(r"^sil\s+kal[ıi]c[ıi]\s+(.+)$", t, re.IGNORECASE)
    if m:
        return delete_workspace_file(m.group(1).strip())
    if tl.startswith("sil "):
        return "Kalıcı olarak silmek için şöyle yaz: 'sil kalıcı <dosya adı>'"

    m = re.match(r"^oku\s+(.+)$", t, re.IGNORECASE)
    if m:
        return read_workspace_file(m.group(1).strip())

    m = re.match(r"^ekle\s+([^\s:]+)\s*:\s*(.*)$", t, re.IGNORECASE)
    if m:
        return write_workspace_file(m.group(1).strip(), m.group(2), append=True)

    m = re.match(r"^yaz\s+([^\s:]+)\s*:\s*(.*)$", t, re.IGNORECASE)
    if m:
        return write_workspace_file(m.group(1).strip(), m.group(2), append=False)

    m = re.match(r"^not[:\s]+(.+)$", t, re.IGNORECASE)
    if m:
        return append_note(m.group(1).strip())

    m = re.match(r"^vault\s+ara[:\s]+(.+)$", t, re.IGNORECASE)
    if m and HAS_VAULT_QA:
        result = get_context_for_query(m.group(1).strip())
        return result or "İlgili not bulamadım."

    if tl in ("vault yenile", "vault indeksle") and HAS_VAULT_QA:
        build_index(verbose=False)
        return "Vault yeniden indekslendi ✅"

    return None


_URL_RE = re.compile(r"https?://\S+")
_SUMMARIZE_KEYWORDS = ("özet", "ozet", "not al", "notlar", "kaydet")


def _fetch_page_text(url: str, timeout: int = 15) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; BubblePet/1.0)"}
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    html = resp.text
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = soup.get_text(separator="\n")
    except ImportError:
        # bs4 kurulu değilse basit regex ile etiketleri temizle
        text = re.sub(r"<script.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<style.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return "\n".join(lines)


def handle_web_command(text: str):
    """Mesajda hem bir link hem de 'özetle/not al' gibi bir kelime varsa
    siteyi indirir, AI ile özetler (BU ADIM AI KOTASINI KULLANIR) ve
    özeti notlar.txt dosyasına kaydeder. Değilse None döner."""
    if not HAS_REQUESTS:
        return None
    url_match = _URL_RE.search(text)
    if not url_match:
        return None
    tl = text.lower()
    if not any(k in tl for k in _SUMMARIZE_KEYWORDS):
        return None

    url = url_match.group(0).rstrip(").,!?")

    try:
        page_text = _fetch_page_text(url)
    except Exception as e:
        print(f"[pet] Site indirilemedi: {e}", file=sys.stderr)
        return f"Siteye ulaşamadım: {e}"

    print(f"[pet] Siteden çıkarılan metin uzunluğu: {len(page_text)} karakter", file=sys.stderr)

    if len(page_text.strip()) < 80:
        return (
            "Sayfadan yeterli metin çıkaramadım — bu site muhtemelen içeriği "
            "JavaScript ile sonradan yüklüyor, ben ise sadece ham HTML'i okuyorum."
        )

    snippet = page_text[:6000]
    prompt = (
        "Aşağıda bir web sayfasından alınmış ham metin var. Bunu Türkçe, "
        "3-5 cümlelik net bir özet haline getir. Markdown kullanma, sadece "
        "özeti yaz, başka hiçbir şey ekleme.\n\n"
        f"URL: {url}\n\nMETİN:\n{snippet}"
    )
    summary = ask_ai(
        prompt, max_tokens=600,
        api_url=RESEARCH_API_URL, api_key=RESEARCH_API_KEY, model=RESEARCH_MODEL,
    )
    if not summary:
        return (
            "Özetleme başarısız oldu. Gerçek sebep terminaldeki "
            "'[pet] AI sağlayıcı hata detayı: ...' satırında yazıyor, oraya bakalım."
        )

    _ensure_workspace()
    timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    try:
        with open(os.path.join(BUBBLE_DIR, "notlar.txt"), "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {url}\n{summary}\n\n")
    except Exception as e:
        return f"Özetledim ama nota kaydedemedim: {e}\n\nÖzet: {summary}"

    return f"Özetledim ve nota kaydettim:\n{summary}"


# ---- Araştırma / "agent" modu ----
# Kullanıcı "araştır <konu>" yazınca: DuckDuckGo'da arama yapar, ilk birkaç
# sonucu indirir, AI'ya bunlardan bir yazı yazdırır ve bubble-klasoru içine
# dosya olarak kaydeder. Not: bu adım hem arama hem birkaç sayfa indirme hem
# de AI isteği içerdiği için birkaç saniye sürebilir ve o sırada pencere
# tepkisiz görünebilir (küçük bir proje için kabul edilebilir, ama ilerde
# bir arka plan thread'ine taşınabilir).

_DUCKDUCKGO_URL = "https://html.duckduckgo.com/html/"


def web_search_duckduckgo(query: str, max_results: int = 4):
    """DuckDuckGo HTML arama sonuçlarından (başlık, url) listesi döner.
    API key gerekmez. DuckDuckGo sayfa yapısını değiştirirse bozulabilir."""
    if not HAS_REQUESTS:
        return []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; BubblePet/1.0)"}
    try:
        resp = requests.post(_DUCKDUCKGO_URL, data={"q": query}, headers=headers, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        print(f"[pet] DuckDuckGo arama hatası: {e}", file=sys.stderr)
        return []

    results = []
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.DOTALL):
        url = m.group(1)
        title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        # DuckDuckGo linkleri bazen /l/?uddg=... şeklinde yönlendirme oluyor,
        # gerçek adresi bu parametreden çözüyoruz.
        if "uddg=" in url:
            parsed = urllib.parse.urlparse(url)
            real = urllib.parse.parse_qs(parsed.query).get("uddg")
            if real:
                url = urllib.parse.unquote(real[0])
        if not url.startswith("http"):
            continue
        # YouTube (ve benzeri video siteleri) sayfa metni olarak neredeyse
        # hiçbir şey vermez (içerik JS ile videoya gömülü) - kaynak olarak
        # baştan eleniyor, boşuna indirme denemesi yapılmasın.
        if any(d in url for d in ("youtube.com", "youtu.be")):
            continue
        results.append((title, url))
        if len(results) >= max_results:
            break
    return results


def research_topic(topic: str) -> str:
    """Konuyu arar, kaynakları indirir, AI'ya yazı yazdırır ve dosyaya kaydeder."""
    results = web_search_duckduckgo(topic, max_results=5)
    if not results:
        return "İnternette arama yapamadım (DuckDuckGo'ya ulaşılamadı)."

    sources_text = []
    used_urls = []
    for title, url in results:
        try:
            page_text = _fetch_page_text(url)
        except Exception as e:
            print(f"[pet] {url} indirilemedi: {e}", file=sys.stderr)
            continue
        if len(page_text.strip()) < 80:
            continue
        sources_text.append(f"KAYNAK: {title} ({url})\n{page_text[:2500]}")
        used_urls.append(url)
        if len(sources_text) >= 3:
            break

    if not sources_text:
        return (
            "Kaynakları bulabildim ama içeriklerini okuyamadım — muhtemelen "
            "siteler JavaScript ile yükleniyor. Farklı bir konu deneyebiliriz."
        )

    combined = "\n\n---\n\n".join(sources_text)
    prompt = (
        f"Aşağıda '{topic}' konusuyla ilgili birkaç web kaynağından alınmış ham "
        "metin var. Bunları kullanarak Türkçe, düzenli, 400-600 kelimelik bir "
        "yazı yaz. Markdown kullanma, sadece düz metin ve paragraflar halinde "
        "yaz. Kaynaklardaki bilgileri kendi cümlelerinle anlat, birebir "
        "kopyalama.\n\n" + combined
    )
    article = ask_ai(
        prompt, max_tokens=1200,
        api_url=RESEARCH_API_URL, api_key=RESEARCH_API_KEY, model=RESEARCH_MODEL,
    )
    if not article:
        return "Kaynakları buldum ama yazıyı oluşturamadım (AI isteği başarısız oldu)."

    _ensure_workspace()
    safe_name = re.sub(r"[^\w\-ğüşıöçĞÜŞİÖÇ ]", "", topic).strip().replace(" ", "_")[:40] or "arastirma"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"arastirma_{safe_name}_{timestamp}.txt"
    content = f"Konu: {topic}\n\nKaynaklar:\n" + "\n".join(used_urls) + "\n\n" + article

    path = os.path.join(BUBBLE_DIR, filename)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception as e:
        return f"Yazıyı oluşturdum ama dosyaya kaydedemedim: {e}\n\n{article}"

    # Obsidian vault'una da .md olarak kaydet (Araştırmalar/ klasörü altında)
    vault_note = "(Obsidian'a kaydedilemedi)"
    try:
        vault_dir = os.path.join(OBSIDIAN_VAULT_PATH, "Araştırmalar")
        os.makedirs(vault_dir, exist_ok=True)
        vault_path = os.path.join(vault_dir, f"{safe_name}_{timestamp}.md")
        with open(vault_path, "w", encoding="utf-8") as f:
            f.write(f"# {topic}\n\n**Kaynaklar:**\n" + "\n".join(f"- {u}" for u in used_urls) + f"\n\n{article}")
        vault_note = "Obsidian'a da kaydedildi"
    except Exception as e:
        print(f"[pet] araştırma vault'a kaydedilemedi: {e}", file=sys.stderr)

    preview = article[:300] + ("..." if len(article) > 300 else "")
    return f"'{filename}' dosyasına kaydettim ✅ (bubble-klasoru + {vault_note})\n\n{preview}"


def handle_research_command(text: str):
    """'araştır <konu>' komutunu yakalar, değilse None döner."""
    m = re.match(r"^ara[şs]t[ıi]r[:\s]+(.+)$", text.strip(), re.IGNORECASE)
    if not m:
        return None
    topic = m.group(1).strip()
    if not topic:
        return "Ne araştırmamı istediğini de yazmalısın, örn: 'araştır Tailscale nedir'"
    return research_topic(topic)


# ---- Sunucu kontrolü ----
# Pet'e yazarak durum kontrolü / başlatma / durdurma yapabileceğin projeler.
# Anahtar: kullanıcıya gösterilecek isim, değer: "node server.js" ile
# çalıştırılan projenin klasör yolu.
SERVERS = {
    "Müzik Sunucu": os.path.expanduser("~/muzik-sunucu"),
    "Meyve Oyunu": os.path.expanduser("~/meyve-oyunu"),
}

# Kullanıcının yazdığı metindeki hangi kelimenin hangi sunucuya işaret ettiği
SERVER_ALIASES = {
    "müzik": "Müzik Sunucu",
    "muzik": "Müzik Sunucu",
    "oyun": "Meyve Oyunu",
    "meyve": "Meyve Oyunu",
}


def find_server_process(path: str):
    """Verilen klasörde çalışan 'node server.js' process'ini bulur."""
    if not HAS_PSUTIL:
        return None
    for proc in psutil.process_iter(["pid", "cmdline", "cwd"]):
        try:
            cmdline = proc.info.get("cmdline") or []
            cwd = proc.info.get("cwd")
            if not cmdline or not cwd:
                continue
            if os.path.normpath(cwd) == os.path.normpath(path) and any(
                "server.js" in part for part in cmdline
            ):
                return proc
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return None


def server_status(path: str) -> bool:
    return find_server_process(path) is not None


def start_server(path: str):
    if not os.path.isdir(path):
        return False, "klasör bulunamadı"
    if find_server_process(path):
        return False, "zaten çalışıyor"
    try:
        subprocess.Popen(
            ["node", "server.js"],
            cwd=path,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True, "başlatıldı ✅"
    except FileNotFoundError:
        return False, "node bulunamadı"
    except Exception as e:
        return False, f"hata: {e}"


def stop_server(path: str):
    proc = find_server_process(path)
    if not proc:
        return False, "zaten kapalı"
    try:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            proc.kill()
        return True, "durduruldu 🛑"
    except Exception as e:
        return False, f"hata: {e}"


def handle_server_command(text: str):
    """Kullanıcı mesajı bir sunucu komutuysa cevabı döndürür, değilse None
    döner (böylece normal AI akışına devam edilir)."""
    if not HAS_PSUTIL:
        return None
    t = text.lower()

    target_name = None
    for alias, name in SERVER_ALIASES.items():
        if alias in t:
            target_name = name
            break

    if "durum" in t or "status" in t:
        if target_name is not None:
            running = server_status(SERVERS[target_name])
            return f"{target_name}: {'çalışıyor ✅' if running else 'kapalı ❌'}"
        lines = []
        for name, path in SERVERS.items():
            running = server_status(path)
            lines.append(f"{name}: {'çalışıyor ✅' if running else 'kapalı ❌'}")
        return "\n".join(lines)

    if target_name is None:
        return None

    path = SERVERS[target_name]
    if any(w in t for w in ("başlat", "baslat", "aç", "ac")):
        ok, msg = start_server(path)
        return f"{target_name}: {msg}"
    if any(w in t for w in ("durdur", "kapat")):
        ok, msg = stop_server(path)
        return f"{target_name}: {msg}"
    return None

PET_SIZE = 110
# Şapka gibi yukarı taşan aksesuarlar için pencerenin üstünde bırakılan boşluk.
# Küre PET_SIZE boyutunda kalıyor, sadece pencere bu kadar daha uzun açılıp
# üstteki fazladan alanı şapkanın apex'i (sivri ucu) için ayırıyor.
HAT_HEADROOM = 34
IDLE_MIN_MS = 25 * 60 * 1000   # 25 dakika
IDLE_MAX_MS = 60 * 60 * 1000   # 60 dakika

CANNED_LINES = [
    "Bugün ne kod yazıyoruz?",
    "muzik-sunucu ayakta mı, kontrol ettin mi?",
    "Biraz su içmeyi unutma.",
    "Tailscale bağlantın hâlâ açık mı?",
    "Atomic Habits'ten biraz okudun mu bugün?",
    "Şu an ne üzerinde çalışıyorsun?",
    "Bir kahve molası iyi fikir olabilir.",
    "Selam! Ben hâlâ buradayım.",
]

SYSTEM_PROMPT = (
    "Senin adın Bubble. Kullanıcının masaüstünde yaşayan, parlak ve yarı saydam "
    "küre şeklinde, sevimli ve esprili bir AI pet'sin. "
    "Türkçe konuş. Cevapların EN FAZLA 1-2 kısa cümle olsun, konuşma balonuna sığmalı. "
    "Kullanıcı bir Linux/Ubuntu geliştiricisi, self-hosted projeler yapıyor "
    "(müzik sunucusu, kart oyunu gibi). Doğal, samimi ve fazla resmi olmayan bir dille yaz. "
    "ASLA markdown biçimlendirmesi kullanma (yıldız, alt çizgi, başlık işareti gibi işaretler koyma), "
    "sadece düz metin yaz. Cümlelerini tam bitir, yarım bırakma. "
    "ÖNEMLİ: Sana arka plan bilgisi olarak kullanıcının notlarından alıntılar verilebilir. "
    "Bu notlar BAŞKA konular hakkında olabilir (başka yazılımlar, başka kişiler, başka projeler). "
    "Kendini ASLA bu notlardaki bir konuyla (örn. başka bir AI asistanı, başka bir kişi) karıştırma "
    "ve sen kimsin/özelliklerin ne diye sorulursa notlardaki bilgiyi değil SADECE kendi kimliğini "
    "(yukarıdaki tanımını) anlat. Not, soruyla gerçekten alakalı değilse tamamen yok say."
)

_last_line = None


def pick_canned_line():
    global _last_line
    choices = [l for l in CANNED_LINES if l != _last_line]
    line = random.choice(choices)
    _last_line = line
    return line


def clean_ai_text(text: str) -> str:
    """Gemini'nin eklediği markdown işaretlerini (**, *, _, #) temizler."""
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"\*(.*?)\*", r"\1", text)
    text = re.sub(r"_(.*?)_", r"\1", text)
    text = re.sub(r"^#+\s*", "", text, flags=re.MULTILINE)
    text = text.replace("*", "").replace("_", "").replace("#", "")
    return text.strip()


def _sanitize_reply(text: str) -> str:
    """Model bazen arka plana eklediğimiz not context'ini veya talimat
    metnini aynen geri kopyalayabiliyor; bunu temizler."""
    if not text:
        return text
    if "[İlgili notlarım]" in text or "SADECE senin arka plan bilgin" in text:
        # "Kullanıcı: ..." satırından sonrasını değil, ondan SONRA gelen
        # gerçek cevabı almaya çalış; yoksa en son paragrafı kullan.
        if "\nKullanıcı:" in text:
            after = text.split("\nKullanıcı:", 1)[1]
            after_lines = after.split("\n", 1)
            remainder = after_lines[1].strip() if len(after_lines) > 1 else ""
            text = remainder or after_lines[0].strip()
        parts = [p.strip() for p in text.split("\n\n") if p.strip()]
        text = parts[-1] if parts else text
    return text.strip()


DESTRUCTIVE_PATTERNS = [
    r"\brm\b", r"\brmdir\b", r"\bunlink\b", r"\bshred\b", r"\bmkfs\b",
    r"\bdd\s+if=", r"\btruncate\b", r":\(\)\{.*:\|:&.*\};:",
]


def _is_destructive(cmd: str) -> bool:
    return any(re.search(p, cmd, re.IGNORECASE) for p in DESTRUCTIVE_PATTERNS)


_IS_WINDOWS = platform.system() == "Windows"


def _run_shell_command(cmd: str, timeout: int = 20) -> str:
    try:
        if _IS_WINDOWS:
            # shell=True Windows'ta cmd.exe calistirir, PowerShell degil -
            # model PowerShell komutu (Get-ChildItem, Set-Content vb.)
            # yazdığında cmd.exe bunu anlamayip hata verirdi. PowerShell'i
            # acikca cagiriyoruz.
            result = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                capture_output=True, text=True, timeout=timeout,
            )
        else:
            # "&" ile biten (arka plana alinmis) komutlar - shell hemen
            # doner, ayrica kisa bir timeout yeterli, uzun bekleyip
            # kullaniciyi bosuna bekletmeyelim.
            is_background = cmd.rstrip().endswith("&")
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                timeout=5 if is_background else timeout,
            )
        output = (result.stdout or "") + (result.stderr or "")
        return output.strip()[:2000] or "(çıktı yok, komut muhtemelen başarıyla başlatıldı)"
    except subprocess.TimeoutExpired:
        if not _IS_WINDOWS and cmd.rstrip().endswith("&"):
            # arka plan sureci zaten calismaya basladi, bu sadece shell'in
            # cikisinin biraz gecikmesi - hata degil.
            return "(çıktı yok, komut arka planda başlatıldı)"
        return "Komut zaman aşımına uğradı (20sn)."
    except Exception as e:
        return f"Komut çalıştırılamadı: {e}"


_KNOWN_FOLDERS = ["desktop", "downloads", "documents", "pictures", "music", "videos"]


def _get_known_folder_path(name: str) -> str:
    """Windows/Linux'ta AYNI şekilde çağrılan, gerçek/yerelleştirilmiş
    klasör yolunu döndüren fonksiyon. Modelin doğru shell komutunu
    hatırlamasına bağlı değil - Python'un kendisi hesaplıyor, bu yüzden
    tutarlı ve güvenilir."""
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


def list_known_folder(folder: str) -> str:
    path = _get_known_folder_path(folder)
    if not os.path.isdir(path):
        return f"'{path}' klasörü bulunamadı."
    try:
        entries = os.listdir(path)
    except Exception as e:
        return f"Klasör okunamadı: {e}"
    files = [e for e in entries if os.path.isfile(os.path.join(path, e))]
    dirs = [e for e in entries if os.path.isdir(os.path.join(path, e))]
    preview = ", ".join(files[:20]) + (" ..." if len(files) > 20 else "")
    return (
        f"Yol: {path}\nKlasör sayısı: {len(dirs)}\nDosya sayısı: {len(files)}\n"
        f"Dosyalar: {preview or '(yok)'}"
    )


WHATSAPP_GECMIS_PATH = os.path.expanduser(
    "~/Projeler/Bubble/masaustu-pet/whatsapp-bubble/gecmis.json"
)


def _whatsapp_gecmis_yukle() -> dict:
    if not os.path.isfile(WHATSAPP_GECMIS_PATH):
        return {}
    try:
        with open(WHATSAPP_GECMIS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[pet] WhatsApp gecmis.json okunamadı: {e}", file=sys.stderr)
        return {}


def _whatsapp_jid_bul(gecmis: dict, isim_aranan: str):
    """index.js'teki jidBulIsimden ile aynı skor mantığı: tam eşleşme > ile
    başlama > içerme. Birden fazla yakın skor varsa adayları döner."""
    aranan = isim_aranan.lower().strip()

    def skorla(veri):
        ad = (veri.get("isim") or "").lower().strip()
        if ad == aranan:
            return 100
        if ad.startswith(aranan):
            return 80
        if aranan in ad:
            return 50
        return -1

    eslesenler = sorted(
        ((jid, veri, skorla(veri)) for jid, veri in gecmis.items()),
        key=lambda x: x[2], reverse=True,
    )
    eslesenler = [x for x in eslesenler if x[2] >= 0]
    if not eslesenler:
        return None, []
    if len(eslesenler) > 1 and eslesenler[0][2] - eslesenler[1][2] < 20:
        return None, [e[1].get("isim") for e in eslesenler[:5]]
    return eslesenler[0][1], []


def get_whatsapp_history(isim: str, adet: int = 30, kelime: str = "") -> str:
    """WhatsApp köprüsünün (index.js) diske yazdığı gecmis.json dosyasını
    doğrudan okur - HTTP isteği atmadığı için köprü servisi o an kapalı olsa
    bile çalışır. 'kelime' verilirse tüm geçmişte arama yapar, verilmezse
    'isim' ile eşleşen kişinin son mesajlarını getirir."""
    gecmis = _whatsapp_gecmis_yukle()
    if not gecmis:
        return "WhatsApp geçmiş dosyası (gecmis.json) bulunamadı ya da boş."

    if kelime:
        kelime_l = kelime.lower().strip()
        sonuclar = []
        for veri in gecmis.values():
            for m in veri.get("mesajlar", []):
                if kelime_l in (m.get("metin") or "").lower():
                    sonuclar.append({
                        "isim": veri.get("isim"), "kimden": m.get("kimden"),
                        "metin": m.get("metin"), "zaman": m.get("zaman", 0),
                    })
        if not sonuclar:
            return f"'{kelime}' kelimesini içeren bir WhatsApp mesajı bulunamadı."
        sonuclar.sort(key=lambda s: s["zaman"], reverse=True)
        satirlar = [f"{s['isim']} - {s['kimden']}: {s['metin']}" for s in sonuclar[:20]]
        return "Eşleşen mesajlar:\n" + "\n".join(satirlar)

    veri, adaylar = _whatsapp_jid_bul(gecmis, isim)
    if not veri:
        if adaylar:
            return f"'{isim}' isimli net bir eşleşme yok, benzer isimler: {', '.join(adaylar)}"
        return f"'{isim}' isimli biriyle WhatsApp geçmişi bulunamadı."

    mesajlar = veri.get("mesajlar", [])[-adet:]
    if not mesajlar:
        return f"{veri.get('isim', isim)} ile henüz kayıtlı mesaj yok."
    satirlar = [f"{m.get('kimden')}: {m.get('metin')}" for m in mesajlar]
    return f"{veri.get('isim', isim)} ile son {len(satirlar)} mesaj:\n" + "\n".join(satirlar)


# ---- Bubble'ın KENDİ sohbet geçmişi (masaüstü + telefon/tablet) ----
# WhatsApp'tan ayrı bir dosya: burada kullanıcının doğrudan Bubble'la
# (chat penceresi ya da telefon/tablet arayüzü üzerinden) yaptığı konuşmalar
# kalıcı olarak birikir - _chat_history/session.chat_history sadece son 8
# turu bellekte tutuyor, bu dosya ise hiç silinmeden büyür (kapasiteyle
# sınırlı) ve program yeniden başlasa da kaybolmaz.
BUBBLE_GECMIS_PATH = os.path.expanduser("~/.cache/masaustu-pet/bubble_gecmis.json")
BUBBLE_GECMIS_MAKS_KAYIT = 5000


def _bubble_gecmis_yukle() -> list:
    if not os.path.isfile(BUBBLE_GECMIS_PATH):
        return []
    try:
        with open(BUBBLE_GECMIS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[pet] bubble_gecmis.json okunamadı: {e}", file=sys.stderr)
        return []


def load_recent_history_for_context(n_turns: int = 4) -> list:
    """Program/sohbet penceresi yeniden açıldığında kısa vadeli hafızayı
    (chat_history) sıfırdan değil, diskteki son birkaç turdan başlatır -
    böylece bilgisayar kapatılıp açılsa bile Bubble kaldığı yeri hatırlar."""
    kayitlar = _bubble_gecmis_yukle()
    son = kayitlar[-(n_turns * 2):]
    return [
        {"role": "user" if k.get("kimden") == "ben" else "assistant", "content": k.get("metin", "")}
        for k in son
    ]


def _tokenize_tr(text: str) -> set:
    return set(w for w in re.findall(r"\w+", (text or "").lower()) if len(w) > 2)


def get_relevant_own_history_context(user_text: str, top_k: int = 2, haric_son_tur: int = 4) -> str:
    """bubble_gecmis.json'daki eski turlar arasında, şu anki mesajla kelime
    örtüşmesi en yüksek olanları bulur (embedding/API çağrısı YOK, saf Python
    kümesi kesişimi - binlerce kayıtta bile milisaniyeler sürer). Zaten
    chat_history'de duran en son birkaç tur burada tekrar edilmesin diye
    'haric_son_tur' kadarını atlıyoruz."""
    kayitlar = _bubble_gecmis_yukle()
    if len(kayitlar) < (haric_son_tur + 1) * 2:
        return ""

    turlar = []
    i = 0
    while i + 1 < len(kayitlar):
        u, a = kayitlar[i], kayitlar[i + 1]
        if u.get("kimden") == "ben" and a.get("kimden") == "bubble":
            turlar.append((u.get("metin", ""), a.get("metin", ""), u.get("zaman", 0)))
            i += 2
        else:
            i += 1

    aday_turlar = turlar[:-haric_son_tur] if len(turlar) > haric_son_tur else []
    if not aday_turlar:
        return ""

    sorgu_kelimeleri = _tokenize_tr(user_text)
    if not sorgu_kelimeleri:
        return ""

    skorlu = []
    for u_metin, a_metin, zaman in aday_turlar:
        kelimeler = _tokenize_tr(u_metin) | _tokenize_tr(a_metin)
        ortusme = len(sorgu_kelimeleri & kelimeler)
        if ortusme >= 2:
            skorlu.append((ortusme, u_metin, a_metin, zaman))

    if not skorlu:
        return ""
    skorlu.sort(key=lambda x: x[0], reverse=True)
    parcalar = []
    for _, u_metin, a_metin, zaman in skorlu[:top_k]:
        try:
            tarih = datetime.fromtimestamp(zaman).strftime("%d.%m.%Y")
        except Exception:
            tarih = "?"
        parcalar.append(f"[{tarih}] Sen: {u_metin}\nBubble: {a_metin}")
    return "\n\n".join(parcalar)


def bubble_gecmis_kaydet(user_text: str, reply: str, kaynak: str = "masaustu"):
    """Bubble'la yapılan bir konuşma turunu (kullanıcı + Bubble cevabı)
    diske kalıcı olarak ekler. kaynak: 'masaustu' (PetWindow) ya da
    'uzak' (telefon/tablet, RemoteChatSession) olabilir."""
    try:
        os.makedirs(os.path.dirname(BUBBLE_GECMIS_PATH), exist_ok=True)
        kayitlar = _bubble_gecmis_yukle()
        simdi = datetime.now().timestamp()
        kayitlar.append({"kimden": "ben", "metin": user_text, "zaman": simdi, "kaynak": kaynak})
        kayitlar.append({"kimden": "bubble", "metin": reply, "zaman": simdi, "kaynak": kaynak})
        if len(kayitlar) > BUBBLE_GECMIS_MAKS_KAYIT:
            kayitlar = kayitlar[-BUBBLE_GECMIS_MAKS_KAYIT:]
        with open(BUBBLE_GECMIS_PATH, "w", encoding="utf-8") as f:
            json.dump(kayitlar, f, ensure_ascii=False)
    except Exception as e:
        print(f"[pet] bubble_gecmis.json kaydedilemedi: {e}", file=sys.stderr)


def get_own_chat_history(gun_sayisi: int = 7, kelime: str = "") -> str:
    """Bubble'ın kendi (masaüstü + telefon/tablet) geçmiş sohbetlerini
    bubble_gecmis.json'dan okur. 'kelime' verilirse tüm geçmişte arar,
    verilmezse son 'gun_sayisi' gün içindeki konuşmaları özetler."""
    kayitlar = _bubble_gecmis_yukle()
    if not kayitlar:
        return "Henüz kayıtlı bir sohbet geçmişim yok."

    if kelime:
        kelime_l = kelime.lower().strip()
        eslesenler = [k for k in kayitlar if kelime_l in (k.get("metin") or "").lower()]
        if not eslesenler:
            return f"'{kelime}' geçen bir konuşma bulamadım."
        satirlar = [f"{k['kimden']}: {k['metin']}" for k in eslesenler[-20:]]
        return "Eşleşen konuşmalar:\n" + "\n".join(satirlar)

    esik = datetime.now().timestamp() - gun_sayisi * 86400
    son = [k for k in kayitlar if k.get("zaman", 0) >= esik]
    if not son:
        return f"Son {gun_sayisi} günde kayıtlı bir konuşma bulamadım."
    satirlar = [f"{k['kimden']}: {k['metin']}" for k in son[-60:]]
    return f"Son {gun_sayisi} gündeki konuşmalar ({len(son)} mesaj, en yeni {min(len(son),60)} tanesi):\n" + "\n".join(satirlar)


OWN_HISTORY_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_own_chat_history",
        "description": (
            "Kullanıcı Bubble'ın KENDİSİYLE (WhatsApp değil, doğrudan Bubble'la) "
            "geçmişte neler konuştuklarını sorduğunda kullan - 'geçen hafta ne "
            "konuşmuştuk', 'sana ne sormuştum' gibi. 'kelime' verilirse tüm "
            "geçmişte arar, verilmezse 'gun_sayisi' kadar geriye gider."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "gun_sayisi": {
                    "type": "integer",
                    "description": "Kaç gün geriye gidilsin (varsayılan 7)",
                },
                "kelime": {
                    "type": "string",
                    "description": "Belirli bir konuya değil, geçmişte bir kelime/ifade aramak için",
                },
            },
            "required": [],
        },
    },
}


WHATSAPP_HISTORY_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_whatsapp_history",
        "description": (
            "Kullanıcının WhatsApp'ta bir kişiyle geçmişte ne konuştuğunu sorduğunda "
            "('Ensar'la ne konuşmuştuk', 'Abim'e ne yazmıştım' gibi) bu aracı kullan. "
            "'kelime' parametresi verilirse tüm WhatsApp geçmişinde o kelimeyi arar, "
            "verilmezse 'isim' parametresindeki kişiyle son mesajları getirir."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "isim": {
                    "type": "string",
                    "description": "Kişinin WhatsApp'taki rehber ismi (kelime aramasında boş bırakılabilir)",
                },
                "adet": {
                    "type": "integer",
                    "description": "Kaç mesaj getirilsin (varsayılan 30)",
                },
                "kelime": {
                    "type": "string",
                    "description": "Belirli bir konuşmaya değil, tüm geçmişte bir kelime/ifade aramak için",
                },
            },
            "required": [],
        },
    },
}

KNOWN_FOLDER_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "list_known_folder",
        "description": (
            "Masaüstü, İndirilenler, Belgeler, Resimler, Müzik ya da Videolar "
            "klasörünün içeriğini (dosya/klasör sayısı ve isimleri) KESİN ve "
            "güvenilir şekilde döndürür. Bu klasörlerle ilgili 'kaç dosya var', "
            "'ne var' gibi bir soru geldiğinde run_terminal_command yerine "
            "HER ZAMAN bunu kullan - shell komutuyla kendin saymaya çalışma, "
            "yanlış sayabilirsin."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "folder": {
                    "type": "string",
                    "enum": _KNOWN_FOLDERS,
                    "description": "Hangi standart klasör",
                },
            },
            "required": ["folder"],
        },
    },
}

TERMINAL_TOOL_SCHEMA = [{
    "type": "function",
    "function": {
        "name": "run_terminal_command",
        "description": (
            ("Kullanıcının Windows bilgisayarında bir PowerShell komutu çalıştırır. "
             "Dosya/klasör bilgisi, sistem durumu, disk kullanımı, kurulum, "
             "yeni dosya/klasör oluşturma, dosyaya kod/metin yazma, BİR UYGULAMA/"
             "PROGRAM/JAR/EXE AÇMA-BAŞLATMA gibi işlemler için kullan.")
            if _IS_WINDOWS else
            ("Kullanıcının Linux masaüstünde bir bash komutu çalıştırır. "
             "Dosya/klasör bilgisi, sistem durumu, disk kullanımı, kurulum, "
             "yeni dosya/klasör oluşturma, dosyaya kod/metin yazma, BİR UYGULAMA/"
             "PROGRAM/JAR AÇMA-BAŞLATMA gibi işlemler için kullan.")
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Çalıştırılacak PowerShell komutu" if _IS_WINDOWS else "Çalıştırılacak bash komutu",
                },
            },
            "required": ["command"],
        },
    },
}]

ALL_TOOLS_SCHEMA = TERMINAL_TOOL_SCHEMA + [KNOWN_FOLDER_TOOL_SCHEMA, WHATSAPP_HISTORY_TOOL_SCHEMA, OWN_HISTORY_TOOL_SCHEMA]


WHISPER_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


def transcribe_audio(path: str) -> str:
    """Ses dosyasını Groq Whisper ile Türkçe metne çevirir."""
    if not TOOLS_API_KEY or not HAS_REQUESTS:
        return ""
    try:
        with open(path, "rb") as f:
            resp = requests.post(
                WHISPER_URL,
                headers={"Authorization": f"Bearer {TOOLS_API_KEY}"},
                files={"file": (os.path.basename(path), f, "audio/wav")},
                data={"model": "whisper-large-v3-turbo", "language": "tr"},
                timeout=30,
            )
        resp.raise_for_status()
        return (resp.json().get("text") or "").strip()
    except Exception as e:
        print(f"[pet] whisper hatası: {e}", file=sys.stderr)
        return ""


def _looks_like_fake_tool_call(text: str) -> bool:
    """Bazi modeller (ozellikle bazi ucretsiz/tool-calling'i tam desteklemeyen
    modeller) gercek tool_calls yerine fonksiyon cagrisini DUZ METIN olarak
    'taklit' edip yaziyor (orn. <function=run_terminal_command{...}>). Bunu
    tespit edip kullaniciya ASLA gostermemek icin kullanilir."""
    if not text:
        return False
    patterns = (
        r"<function", r"</function>", r"function_calls", r"tool_call",
        r"run[_ ]?terminal[_ ]?command\s*\(", r"list[_ ]?known[_ ]?folder\s*\(",
    )
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def _extract_fake_command(text: str):
    """_looks_like_fake_tool_call metninden gercek komutu kurtarmaya calisir
    (model bozuk/yari-JSON bir sey yazmis olsa bile). Bulamazsa None doner."""
    if not text:
        return None
    m = re.search(r'"command"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    if not m:
        return None
    return m.group(1).replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\").strip()


def ask_ai_with_tools(user_message: str, history=None):
    """Dönüş: (kullanıcıya gösterilecek metin, onay bekleyen komut ya da None).
    history: [{"role": "user"/"assistant", "content": str}, ...] - önceki
    tur(lar)ın kısa özeti, "evet"/"hayır" gibi bağlama muhtaç cevapların
    ne'ye cevap verdiğini modelin hatırlaması için.
    Model destek vermiyorsa ya da hata olursa (None, None) döner, çağıran
    taraf normal ask_ai'ye düşmeli."""
    if not TOOLS_API_KEY or not HAS_REQUESTS:
        return (None, None)

    system = SYSTEM_PROMPT + (
        "\n\nÖNEMLİ - GEÇMİŞ SORULARI: Kullanıcı birinden WhatsApp'ta ne "
        "konuştuklarını sorarsa ('Ensar'la ne konuştuk', 'Abim'e ne yazmışım' "
        "gibi) get_whatsapp_history aracını ÇAĞIR, 'WhatsApp'ı kontrol edemem' "
        "gibi bir şey YAZMA - bu bilgiye gerçekten erişimin var. Kullanıcı "
        "kendi Bubble'la geçmişte ne konuştuklarını sorarsa ('geçen hafta ne "
        "konuşmuştuk' gibi) get_own_chat_history aracını çağır.\n\n"
        "Gerekirse run_terminal_command aracını çağırıp komut çalıştırabilirsin "
        "(dosya arama, disk durumu, sistem bilgisi, kurulum, dosya/kod yazma vb. "
        "için). Sadece gerçekten gerektiğinde kullan.\n\n"
        "ÖNEMLİ - UYGULAMA AÇMA: Kullanıcı bir uygulama/program/jar/exe dosyasını "
        "'aç', 'çalıştır', 'başlat' derse, ASLA sadece nasıl açılacağını anlatma - "
        "run_terminal_command ile GERÇEKTEN çalıştır. Program pencere açıp arka "
        "planda çalışmaya devam edecekse (oyun, launcher, GUI uygulaması gibi) "
        "komutu MUTLAKA arka planda başlat, yoksa komut zaman aşımına uğrar: "
        + ("PowerShell'de Start-Process kullan (örn. Start-Process java -ArgumentList "
           "'-jar','C:\\yol\\uygulama.jar')."
           if _IS_WINDOWS else
           "bash'te komutun sonuna ' > /dev/null 2>&1 &' ekle (örn. "
           "\"java -jar '/tam/yol/uygulama.jar' > /dev/null 2>&1 &\").")
        + "\n\n"
        + (
            "ÖNEMLİ: Kullanıcının bilgisayarı Windows. run_terminal_command "
            "PowerShell komutu çalıştırır (cmd.exe DEĞİL) - PowerShell "
            "sözdizimi kullan (Get-ChildItem, Set-Content, Test-Path vb.), "
            "eski DOS komutları (dir, type) da çalışır ama PowerShell "
            "cmdlet'leri tercih et.\n"
            "Klasör isimleri Türkçe Windows'ta görünüşte Türkçe olsa da "
            "(Masaüstü, Belgeler, İndirilenler) gerçek yol genelde "
            "$env:USERPROFILE altında İngilizce isimle durur (Desktop, "
            "Documents, Downloads) - önce $env:USERPROFILE\\Desktop gibi "
            "dene, olmazsa "
            "(New-Object -ComObject Shell.Application).Namespace('shell:Desktop').Self.Path "
            "ile gerçek yolu bul.\n"
            "Kullanıcı senden bir kod/betik/dosya YAZMANI isterse, kodu "
            "sadece sohbette YAZMA - run_terminal_command ile Set-Content "
            "veya Out-File kullanarak GERÇEKTEN bir dosyaya kaydet, sonra "
            "kullanıcıya hangi dosyaya kaydettiğini kısaca söyle."
            if _IS_WINDOWS else
            "ÖNEMLİ: Kullanıcının bilgisayarı Linux, run_terminal_command "
            "bash komutu çalıştırır. Klasör isimleri Türkçe yerelleştirilmiş "
            "olabilir (İngilizce 'Desktop' değil 'Masaüstü', 'Downloads' "
            "değil 'İndirilenler', 'Documents' değil 'Belgeler', 'Pictures' "
            "değil 'Resimler', 'Music' değil 'Müzik', 'Videos' değil "
            "'Videolar'). Standart bir klasörün tam yolunu bulmak için önce "
            "`xdg-user-dir DESKTOP` (ya da DOWNLOAD/DOCUMENTS/PICTURES/"
            "MUSIC/VIDEOS) çalıştır, dönen sonucu kullan; asla İngilizce "
            "klasör adını varsayıp direkt onu kullanma.\n"
            "Kullanıcı senden bir kod/betik/dosya YAZMANI isterse, kodu "
            "sadece sohbette YAZMA - run_terminal_command ile GERÇEKTEN bir "
            "dosyaya kaydet (örn. heredoc ile `cat > dosya.py << 'EOF' ...`), "
            "sonra kullanıcıya hangi dosyaya kaydettiğini kısaca söyle."
        )
        + "\n\nÖNEMLİ - ONAY: Kullanıcı zaten net bir istekte bulunduysa "
        "(örn. 'X'i kapat', 'Y'yi aç', 'bunu sil'), kendi kendine ayrı bir "
        "onay sorusu SORMA (örn. '...yapayım mı?' diye YAZMA) - "
        "run_terminal_command'ı DOĞRUDAN çağır. Uygulama, gerçekten riskli "
        "(silme/format gibi) komutlarda kullanıcıya otomatik olarak onay "
        "soruyor zaten, bunu sen ayrıca yapma."
    )
    history_msgs = list(history or [])[-8:]  # son birkaç tur, baglami tazele
    messages = [
        {"role": "system", "content": system},
        *history_msgs,
        {"role": "user", "content": user_message},
    ]
    headers = {"Authorization": f"Bearer {TOOLS_API_KEY}"}
    _dbg(f"ask_ai_with_tools çağrıldı, mesaj: {user_message!r}")
    try:
        for step in range(6):  # birkaç adım + sahte-cagri kurtarma payi
            resp = requests.post(TOOLS_API_URL, headers=headers, timeout=30, json={
                "model": TOOLS_MODEL, "messages": messages, "max_tokens": 2000,
                "temperature": 0.2, "tools": ALL_TOOLS_SCHEMA, "tool_choice": "auto",
            })
            if resp.status_code != 200:
                print(f"[pet] tool-calling sağlayıcı hatası ({resp.status_code}): {resp.text}", file=sys.stderr)
                return (None, None)
            body = resp.json()
            if "choices" not in body:
                print(f"[pet] tool-calling beklenmeyen yanıt: {body}", file=sys.stderr)
                return (None, None)
            message = body["choices"][0]["message"]
            tool_calls = message.get("tool_calls")
            if not tool_calls:
                text = message.get("content") or ""
                if _looks_like_fake_tool_call(text):
                    fake_cmd = _extract_fake_command(text)
                    if fake_cmd:
                        # Model niyetini (hangi komutu calistirmak istedigini)
                        # bozuk metinden kurtarabildik - artik GERCEK akisla
                        # (onay gerekiyorsa buton gosteren yapiyla) devam et,
                        # tekrar tekrar denetip kullaniciyi bekletme.
                        _dbg(f"sahte metinden komut çıkarıldı: {fake_cmd!r}")
                        if _is_destructive(fake_cmd):
                            return (
                                f"Şunu çalıştırmak istiyorum ama silme/yıkıcı bir "
                                f"işlem olduğu için önce onayını istiyorum:\n\n"
                                f"{fake_cmd}\n\nOnaylıyorsan 'evet çalıştır' yaz, "
                                "yoksa vazgeçerim.",
                                fake_cmd,
                            )
                        output = _run_shell_command(fake_cmd)
                        _dbg(f"komut: {fake_cmd!r} -> çıktı: {output!r}")
                        try:
                            append_note(f"[terminal] {fake_cmd}\nÇıktı: {output[:500]}")
                        except Exception:
                            pass
                        messages.append({"role": "assistant", "content": f"(çalıştırıldı: {fake_cmd})"})
                        messages.append({
                            "role": "user",
                            "content": f"Komut sonucu: {output}\nBunu kullanıcıya 1-2 kısa cümleyle özetle.",
                        })
                        continue
                    if step < 5:
                        # Model gercek tool_calls yerine fonksiyon cagrisini DUZ
                        # METIN olarak "taklit" etti ve komutu da kurtaramadik -
                        # bunu kullaniciya ASLA gosterme, tekrar dene.
                        _dbg(f"model sahte/bozuk fonksiyon çağrısı yazdı (gösterilmiyor): {text!r}")
                        messages.append({"role": "assistant", "content": text})
                        messages.append({
                            "role": "user",
                            "content": (
                                "Bunu düz metin olarak yazma, gerçek tool/function "
                                "calling mekanizmasını kullanarak çağır."
                            ),
                        })
                        continue
                    # son sanstaydik, hala kurtaramadik - ham metni ASLA sizdirma
                    text = "Bunu bir türlü doğru çalıştıramadım, tekrar dener misin?"
                _dbg(f"model tool ÇAĞIRMADI, düz metin döndü: {text!r}")
                return (clean_ai_text(text), None) if text else (None, None)

            call = tool_calls[0]
            fn_name = call["function"]["name"]
            args = json.loads(call["function"]["arguments"])
            _dbg(f"model tool çağırdı: {fn_name}({args})")

            if fn_name == "list_known_folder":
                output = list_known_folder(args.get("folder", "desktop"))
                _dbg(f"list_known_folder çıktısı: {output!r}")
            elif fn_name == "get_whatsapp_history":
                output = get_whatsapp_history(
                    args.get("isim", ""),
                    args.get("adet", 30),
                    args.get("kelime", ""),
                )
                _dbg(f"get_whatsapp_history çıktısı: {output!r}")
            elif fn_name == "get_own_chat_history":
                output = get_own_chat_history(
                    args.get("gun_sayisi", 7),
                    args.get("kelime", ""),
                )
                _dbg(f"get_own_chat_history çıktısı: {output!r}")
            else:
                cmd = (args.get("command") or "").strip()
                if not cmd:
                    return ("Hangi komutu çalıştırmamı istediğini anlayamadım.", None)

                if _is_destructive(cmd):
                    return (
                        f"Şunu çalıştırmak istiyorum ama silme/yıkıcı bir işlem "
                        f"olduğu için önce onayını istiyorum:\n\n{cmd}\n\n"
                        "Onaylıyorsan 'evet çalıştır' yaz, yoksa vazgeçerim.",
                        cmd,
                    )

                output = _run_shell_command(cmd)
                _dbg(f"komut: {cmd!r} -> çıktı: {output!r}")
                try:
                    append_note(f"[terminal] {cmd}\nÇıktı: {output[:500]}")
                except Exception:
                    pass

            messages.append(message)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": output})
        # dongu limitine ulasildi, modelden son bir kez duz metin cevap iste
        resp_final = requests.post(TOOLS_API_URL, headers=headers, timeout=30, json={
            "model": TOOLS_MODEL, "messages": messages, "max_tokens": 2000, "temperature": 0.2,
        })
        resp_final.raise_for_status()
        final_text = resp_final.json()["choices"][0]["message"].get("content")
        final_text = final_text or ""
        if _looks_like_fake_tool_call(final_text):
            final_text = "Bunu bir türlü doğru çalıştıramadım, tekrar dener misin?"
        return (clean_ai_text(final_text) if final_text else None, None)
    except Exception as e:
        print(f"[pet] terminal tool hatası: {e}", file=sys.stderr)
        return (None, None)


def ask_ai(user_message: str, max_tokens: int = 800, *, api_url: str = None,
           api_key: str = None, model: str = None) -> str:
    """AI'ya soru sorar. api_url/api_key/model verilmezse varsayılan
    (AI_API_URL/AI_API_KEY/AI_MODEL) sağlayıcı kullanılır - bu sayede
    örneğin araştırma/özetleme adımını farklı bir sağlayıcıya (Groq gibi)
    yönlendirebiliriz, genel sohbet ise ana sağlayıcıda kalır."""
    api_url = api_url or AI_API_URL
    api_key = api_key or AI_API_KEY
    model = model or AI_MODEL
    if not api_key or not HAS_REQUESTS:
        return None
    try:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.9,
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        resp = requests.post(api_url, json=payload, headers=headers, timeout=30)
        if resp.status_code != 200:
            print(f"[pet] AI sağlayıcı hata detayı: {resp.text}", file=sys.stderr)
        resp.raise_for_status()
        data = resp.json()
        message = data["choices"][0]["message"]
        text = message.get("content") or message.get("reasoning")
        if not text:
            print(f"[pet] Model boş içerik döndürdü: {message}", file=sys.stderr)
            return None
        return clean_ai_text(text)
    except Exception as e:
        print(f"[pet] AI isteği başarısız: {e}", file=sys.stderr)
        return None


def _no_focus_flags(widget: QWidget):
    """Pencerenin klavye odağını çalmasını engeller (yazarken araya girmesin)."""
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)


CIRCUS_COLORS = [
    ("#ff6b6b", "#feca57"),  # kırmızı -> sarı
    ("#48dbfb", "#ff9ff3"),  # camgöbeği -> pembe
    ("#1dd1a1", "#feca57"),  # yeşil -> sarı
    ("#ff9ff3", "#54a0ff"),  # pembe -> mavi
]

TAIL_H = 16  # balonun kuyruğu için ayrılan alt boşluk


class SpeechBubble(QWidget):
    """Dijital sirk tarzı: renkli gradyan, kalın koyu çerçeve, kuyruklu balon."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        _no_focus_flags(self)

        self.label = QLabel(self)
        self.label.setWordWrap(True)
        font = QFont("Comic Sans MS", 11, QFont.Weight.Bold)
        if font.family() != "Comic Sans MS":
            font = QFont("Sans", 11, QFont.Weight.Bold)
        self.label.setFont(font)
        self.label.setStyleSheet("color: #2d2d2d; background: transparent;")
        self.label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.label.setFixedWidth(200)

        self._colors = CIRCUS_COLORS[0]
        self.hide()

    def show_message(self, text: str, anchor_pos: QPoint):
        self._colors = random.choice(CIRCUS_COLORS)
        self.label.setText(text)
        # Uzun metinler (özetler gibi) için balonu biraz daha geniş yap
        self.label.setFixedWidth(320 if len(text) > 200 else 200)
        self.label.adjustSize()

        pad = 14
        w = self.label.width() + pad * 2
        h = self.label.height() + pad * 2 + TAIL_H
        self.resize(w, h)
        self.label.move(pad, pad)

        self.move(anchor_pos.x() - w // 2 + PET_SIZE // 2,
                  anchor_pos.y() - h - 12)
        self.show()
        self.raise_()
        self.update()

        # Okuma süresi metin uzunluğuna göre ayarlanıyor (kısa: 7sn, uzun: ~25sn)
        duration_ms = min(25_000, max(7_000, len(text) * 60))
        QTimer.singleShot(duration_ms, self.hide)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        body_rect = QRectF(3, 3, self.width() - 6, self.height() - TAIL_H - 6)

        gradient = QLinearGradient(body_rect.topLeft(), body_rect.bottomRight())
        gradient.setColorAt(0, QColor(self._colors[0]))
        gradient.setColorAt(1, QColor(self._colors[1]))

        painter.setBrush(QBrush(gradient))
        painter.setPen(QPen(QColor("#2d2d2d"), 4))
        painter.drawRoundedRect(body_rect, 18, 18)

        # kuyruk (pet'e doğru uzanan üçgen)
        tail_cx = body_rect.left() + body_rect.width() * 0.3
        tail = QPolygonF([
            QPointF(tail_cx - 10, body_rect.bottom() - 2),
            QPointF(tail_cx + 14, body_rect.bottom() - 2),
            QPointF(tail_cx, self.height() - 4),
        ])
        painter.setBrush(QColor(self._colors[1]))
        painter.setPen(QPen(QColor("#2d2d2d"), 4))
        painter.drawPolygon(tail)


class ReplyBox(QLineEdit):
    """Tıklayınca açılan, kullanıcının pete cevap yazabildiği kutu."""
    def __init__(self, on_submit):
        super().__init__()
        self.on_submit = on_submit
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFont(QFont("Sans", 10))
        self.setStyleSheet(
            "background-color: rgba(255, 255, 255, 240);"
            "color: black; border-radius: 8px; padding: 6px;"
        )
        self.setFixedWidth(220)
        self.setPlaceholderText("Bir şey yaz, Enter'a bas...")
        self.returnPressed.connect(self._submit)
        self.hide()
        # Bu kutu bilerek odak alıyor çünkü kullanıcı yazmak için açıyor.
        # Enter'a basınca veya odağı kaybedince kapanır.

    def open_at(self, pos: QPoint):
        self.move(pos.x() - self.width() // 2 + PET_SIZE // 2, pos.y() + PET_SIZE + 8)
        self.clear()
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _submit(self):
        text = self.text().strip()
        self.hide()
        if text:
            self.on_submit(text)

    def focusOutEvent(self, event):
        self.hide()
        super().focusOutEvent(event)


def _draw_hat(painter: QPainter, rect: QRectF):
    w, h = rect.width(), rect.height()
    apex = QPointF(rect.left() + w * 0.5, rect.top() - h * 0.32)
    base_left = QPointF(rect.left() + w * 0.28, rect.top() + h * 0.05)
    base_right = QPointF(rect.left() + w * 0.72, rect.top() + h * 0.05)

    hat_path = QPainterPath()
    hat_path.moveTo(base_left)
    hat_path.lineTo(apex)
    hat_path.lineTo(base_right)
    hat_path.closeSubpath()

    hat_grad = QLinearGradient(base_left, apex)
    hat_grad.setColorAt(0, QColor(255, 100, 140))
    hat_grad.setColorAt(1, QColor(120, 90, 255))
    painter.setPen(QPen(QColor(40, 40, 40, 200), 2))
    painter.setBrush(QBrush(hat_grad))
    painter.drawPath(hat_path)

    band_rect = QRectF(base_left.x(), rect.top() + h * 0.01, base_right.x() - base_left.x(), h * 0.06)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 220))
    painter.drawRect(band_rect)

    painter.setBrush(QColor(255, 235, 120))
    painter.drawEllipse(QRectF(apex.x() - 6, apex.y() - 6, 12, 12))


def _draw_glasses(painter: QPainter, rect: QRectF):
    eye_y = rect.top() + rect.height() * 0.27
    lens_r = rect.width() * 0.15
    left_cx = rect.left() + rect.width() * 0.14 + lens_r * 0.65
    right_cx = rect.right() - rect.width() * 0.14 - lens_r * 0.65
    cy = eye_y + lens_r * 0.55

    painter.setPen(QPen(QColor(30, 30, 30, 230), 3))
    painter.setBrush(QColor(255, 255, 255, 50))
    painter.drawEllipse(QPointF(left_cx, cy), lens_r, lens_r)
    painter.drawEllipse(QPointF(right_cx, cy), lens_r, lens_r)
    painter.drawLine(QPointF(left_cx + lens_r, cy), QPointF(right_cx - lens_r, cy))


def _draw_bowtie(painter: QPainter, rect: QRectF):
    cx = rect.center().x()
    cy = rect.top() + rect.height() * 0.88
    w, h = rect.width() * 0.2, rect.height() * 0.11

    left_wing = QPolygonF([QPointF(cx - w, cy - h), QPointF(cx - w, cy + h), QPointF(cx, cy)])
    right_wing = QPolygonF([QPointF(cx + w, cy - h), QPointF(cx + w, cy + h), QPointF(cx, cy)])
    painter.setPen(QPen(QColor(40, 40, 40, 200), 1.5))
    painter.setBrush(QColor(220, 40, 90))
    painter.drawPolygon(left_wing)
    painter.drawPolygon(right_wing)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 210, 80))
    painter.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))


def _draw_headphones(painter: QPainter, rect: QRectF):
    w, h = rect.width(), rect.height()
    cup_r = w * 0.13
    left_cx = rect.left() + w * 0.06 + cup_r
    right_cx = rect.right() - w * 0.06 - cup_r
    cy = rect.top() + h * 0.30

    # ---- üstten geçen bant ----
    band_rect = QRectF(left_cx - cup_r * 0.2, rect.top() - h * 0.22,
                        (right_cx - left_cx) + cup_r * 0.4, h * 0.62)
    painter.setPen(QPen(QColor(35, 35, 40, 235), 6, cap=Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(band_rect, 0 * 16, 180 * 16)

    # ---- kulaklıkların gövdesi (iki yanda) ----
    for cx in (left_cx, right_cx):
        cup_rect = QRectF(cx - cup_r * 0.62, cy - cup_r * 0.95, cup_r * 1.24, cup_r * 1.9)
        painter.setPen(QPen(QColor(25, 25, 30, 240), 2))
        painter.setBrush(QColor(55, 55, 65, 235))
        painter.drawRoundedRect(cup_rect, cup_r * 0.5, cup_r * 0.5)

        inner = QRectF(cup_rect.center().x() - cup_r * 0.32, cup_rect.center().y() - cup_r * 0.5,
                        cup_r * 0.64, cup_r)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(120, 190, 255, 200))
        painter.drawEllipse(inner)


def _draw_monocle(painter: QPainter, rect: QRectF):
    w, h = rect.width(), rect.height()
    lens_r = w * 0.16
    cx = rect.right() - w * 0.14 - lens_r * 0.65
    cy = rect.top() + h * 0.27 + lens_r * 0.55

    # ---- tek gözde duran yuvarlak cam, altın çerçeveli ----
    painter.setPen(QPen(QColor(230, 190, 60, 235), 3))
    painter.setBrush(QColor(255, 255, 255, 40))
    painter.drawEllipse(QPointF(cx, cy), lens_r, lens_r)

    # ---- kısa sap ----
    painter.setPen(QPen(QColor(230, 190, 60, 235), 2.5))
    painter.drawLine(QPointF(cx + lens_r * 0.7, cy + lens_r * 0.7),
                      QPointF(cx + lens_r * 1.15, cy + lens_r * 1.15))

    # ---- yana sarkan ince zincir ----
    chain = QPainterPath()
    start = QPointF(cx + lens_r * 1.15, cy + lens_r * 1.15)
    chain.moveTo(start)
    chain.cubicTo(
        QPointF(start.x() + w * 0.08, start.y() + h * 0.08),
        QPointF(start.x() - w * 0.02, start.y() + h * 0.16),
        QPointF(start.x() + w * 0.05, start.y() + h * 0.22),
    )
    painter.setPen(QPen(QColor(230, 190, 60, 210), 2, Qt.PenStyle.DashLine))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(chain)


def _draw_round_suit(painter: QPainter, rect: QRectF):
    w, h = rect.width(), rect.height()

    # küreden taşmasın diye kendi kırpma alanını ayarlıyor
    clip_path = QPainterPath()
    clip_path.addEllipse(rect)
    painter.save()
    painter.setClipPath(clip_path)

    jacket_top = rect.top() + h * 0.60
    jacket_rect = QRectF(rect.left(), jacket_top, w, rect.bottom() - jacket_top)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(28, 28, 34, 235))
    painter.drawRect(jacket_rect)

    cx = rect.center().x()
    v_top = jacket_top
    v_bottom = jacket_top + h * 0.17

    shirt = QPolygonF([
        QPointF(cx - w * 0.11, v_top), QPointF(cx, v_bottom), QPointF(cx + w * 0.11, v_top),
    ])
    painter.setBrush(QColor(248, 248, 250, 240))
    painter.drawPolygon(shirt)

    lapel_left = QPolygonF([
        QPointF(cx - w * 0.11, v_top), QPointF(cx - w * 0.27, v_top + h * 0.02), QPointF(cx - w * 0.02, v_bottom),
    ])
    lapel_right = QPolygonF([
        QPointF(cx + w * 0.11, v_top), QPointF(cx + w * 0.27, v_top + h * 0.02), QPointF(cx + w * 0.02, v_bottom),
    ])
    painter.setPen(QPen(QColor(12, 12, 15, 255), 1.4))
    painter.setBrush(QColor(20, 20, 25, 240))
    painter.drawPolygon(lapel_left)
    painter.drawPolygon(lapel_right)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 215, 0, 220))
    for frac in (0.30, 0.44):
        painter.drawEllipse(QPointF(cx, jacket_top + h * frac), 3, 3)

    painter.restore()


ACCESSORY_CATALOG = {
    "Takım Elbise": _draw_round_suit,
    "Papyon": _draw_bowtie,
    "Gözlük": _draw_glasses,
    "Monokl": _draw_monocle,
    "Kulaklık": _draw_headphones,
    "Şapka": _draw_hat,
}


def draw_bubble_face(painter: QPainter, rect: QRectF, *, blink=False, talking=False,
                      moving=False, facing_right=True, accessories=()):
    """Bubble'ın tüm görünümünü çizer. Hem canlı pencere hem de aksesuar
    önizlemesi bu fonksiyonu kullanır, ikisi de aynı görünsün diye."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # ---- yarı saydam, parlak küre gövde ----
    body_grad = QRadialGradient(
        rect.center() - QPointF(rect.width() * 0.15, rect.height() * 0.2),
        rect.width(),
    )
    body_grad.setColorAt(0.0, QColor(255, 255, 255, 225))
    body_grad.setColorAt(0.45, QColor(225, 218, 232, 175))
    body_grad.setColorAt(1.0, QColor(190, 182, 205, 130))
    painter.setBrush(QBrush(body_grad))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(rect)

    # küreyle sınırlı kırpma alanı (ağız/dokular taşmasın)
    clip_path = QPainterPath()
    clip_path.addEllipse(rect)
    painter.setClipPath(clip_path)

    mouth_top = rect.top() + rect.height() * 0.55
    mouth_rect = QRectF(rect.left(), mouth_top, rect.width(), rect.bottom() - mouth_top)

    if talking:
        # ---- konuşurken: timsah ağzı gibi üst-alt birbirine geçen dişler ----
        painter.setBrush(QColor(60, 70, 90, 220))
        painter.drawRect(mouth_rect)

        tooth_count = 6
        tooth_w = mouth_rect.width() / tooth_count
        tooth_h = mouth_rect.height() * 0.55

        upper_teeth = QPainterPath()
        for i in range(tooth_count):
            x0 = mouth_rect.left() + i * tooth_w
            upper_teeth.moveTo(x0, mouth_top)
            upper_teeth.lineTo(x0 + tooth_w, mouth_top)
            upper_teeth.lineTo(x0 + tooth_w / 2, mouth_top + tooth_h)
            upper_teeth.closeSubpath()

        lower_teeth = QPainterPath()
        for i in range(tooth_count + 1):
            x0 = mouth_rect.left() + (i - 0.5) * tooth_w
            lower_teeth.moveTo(x0, mouth_rect.bottom())
            lower_teeth.lineTo(x0 + tooth_w, mouth_rect.bottom())
            lower_teeth.lineTo(x0 + tooth_w / 2, mouth_rect.bottom() - tooth_h)
            lower_teeth.closeSubpath()

        painter.setBrush(QColor(248, 248, 252, 240))
        painter.drawPath(upper_teeth)
        painter.drawPath(lower_teeth)
    else:
        # ---- dinlenirken: kapalı, gölgeli/dokulu alt yarı ----
        shade_grad = QLinearGradient(mouth_rect.topLeft(), mouth_rect.bottomLeft())
        shade_grad.setColorAt(0, QColor(150, 150, 165, 180))
        shade_grad.setColorAt(1, QColor(195, 195, 205, 140))
        painter.setBrush(QBrush(shade_grad))
        painter.drawRect(mouth_rect)

        painter.setPen(QPen(QColor(255, 255, 255, 55), 1.3))
        stripe_count = 6
        for i in range(stripe_count):
            x = mouth_rect.left() + (i / stripe_count) * mouth_rect.width()
            painter.drawLine(
                QPointF(x, mouth_rect.top()), QPointF(x + 8, mouth_rect.bottom())
            )
        painter.setPen(Qt.PenStyle.NoPen)

    painter.setClipping(False)

    # ---- gözler: dururken ikisi eşit boy ve kenarlarda, ----
    # ---- uçarken (hareket halindeyken) yandan görünüp tek göz gösterir ----
    shrink = 0.22 if blink else 1.0
    eye_w, eye_h = 15, max(2, int(19 * shrink))

    left_x = rect.left() + rect.width() * 0.14
    right_x = rect.right() - rect.width() * 0.14 - eye_w
    eye_y = rect.top() + rect.height() * 0.27

    painter.setBrush(QColor(15, 15, 20, 240))
    if moving:
        eye_x = right_x if facing_right else left_x
        painter.drawEllipse(QRectF(eye_x, eye_y, eye_w, eye_h))
        if not blink:
            painter.setBrush(QColor(255, 255, 255, 210))
            painter.drawEllipse(QRectF(
                eye_x + eye_w * 0.22, eye_y + eye_h * 0.14, eye_w * 0.32, eye_h * 0.26
            ))
    else:
        painter.drawEllipse(QRectF(left_x, eye_y, eye_w, eye_h))
        painter.drawEllipse(QRectF(right_x, eye_y, eye_w, eye_h))

        if not blink:
            painter.setBrush(QColor(255, 255, 255, 210))
            painter.drawEllipse(QRectF(
                left_x + eye_w * 0.22, eye_y + eye_h * 0.14, eye_w * 0.32, eye_h * 0.26
            ))
            painter.drawEllipse(QRectF(
                right_x + eye_w * 0.22, eye_y + eye_h * 0.14, eye_w * 0.32, eye_h * 0.26
            ))

    # ---- sedefli/gökkuşağı parıltılı dış çerçeve ----
    rim_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    rim_grad.setColorAt(0.0, QColor(255, 150, 210, 210))
    rim_grad.setColorAt(0.33, QColor(150, 210, 255, 210))
    rim_grad.setColorAt(0.66, QColor(190, 150, 255, 210))
    rim_grad.setColorAt(1.0, QColor(255, 220, 150, 210))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QBrush(rim_grad), 2.6))
    painter.drawEllipse(rect)

    # ---- üstte camsı parlaklık (highlight) ----
    painter.setPen(Qt.PenStyle.NoPen)
    hl_grad = QRadialGradient(
        rect.topLeft() + QPointF(rect.width() * 0.32, rect.height() * 0.22),
        rect.width() * 0.22,
    )
    hl_grad.setColorAt(0, QColor(255, 255, 255, 185))
    hl_grad.setColorAt(1, QColor(255, 255, 255, 0))
    painter.setBrush(QBrush(hl_grad))
    painter.drawEllipse(QRectF(
        rect.left() + rect.width() * 0.12, rect.top() + rect.height() * 0.08,
        rect.width() * 0.4, rect.height() * 0.28,
    ))

    # ---- aksesuarlar (varsa) ----
    # accessories bir set olduğu için sırası rastgele olabilir; bu yüzden
    # katalog sırasına göre çiziyoruz (takım elbise en altta, şapka en üstte).
    for name, draw_fn in ACCESSORY_CATALOG.items():
        if name in accessories:
            draw_fn(painter, rect)


def _draw_custom_accessories(painter: QPainter, window_rect: QRectF, active_accessories: set):
    for name in active_accessories:
        img = CUSTOM_ACCESSORY_IMAGES.get(name)
        if img is not None:
            painter.drawImage(window_rect, img)


class AccessoryPreview(QWidget):
    """Aksesuar penceresindeki sabit Bubble önizlemesi."""

    def __init__(self, pet_window):
        super().__init__()
        self.pet_window = pet_window
        self.setFixedSize(PET_SIZE + 40, PET_SIZE + 40 + HAT_HEADROOM)

    def paintEvent(self, event):
        painter = QPainter(self)
        margin = 20 + 3
        rect = QRectF(margin, margin + HAT_HEADROOM, PET_SIZE - 6, PET_SIZE - 6)
        draw_bubble_face(
            painter, rect,
            blink=False, talking=False, moving=False, facing_right=True,
            accessories=self.pet_window.active_accessories,
        )
        window_rect = QRectF(20, 20, PET_SIZE, PET_SIZE + HAT_HEADROOM)
        _draw_custom_accessories(painter, window_rect, self.pet_window.active_accessories)


CUSTOM_ACCESSORY_DIR = os.path.join(BUBBLE_DIR, "kiyafetler")
CUSTOM_ACCESSORY_IMAGES = {}


def _load_custom_accessories():
    CUSTOM_ACCESSORY_IMAGES.clear()
    if not os.path.isdir(CUSTOM_ACCESSORY_DIR):
        return
    for fname in os.listdir(CUSTOM_ACCESSORY_DIR):
        if fname.lower().endswith(".png"):
            name = os.path.splitext(fname)[0]
            img = QImage(os.path.join(CUSTOM_ACCESSORY_DIR, fname))
            if not img.isNull():
                CUSTOM_ACCESSORY_IMAGES[name] = img


class AccessoryDrawWindow(QWidget):
    """Kullanıcının kendi kıyafetini/aksesuarını çizip kaydedebildiği
    pencere. Burada gerçek Bubble yok (henüz var olmayan bir şey
    çiziliyor), o yüzden büyütülmüş bir tuval kullanıyoruz."""

    CANVAS_SIZE = 240

    def __init__(self, on_saved):
        super().__init__()
        self.on_saved = on_saved
        self.setWindowTitle("Yeni Kıyafet Çiz")
        self.current_color = QColor("#4da3ff")
        self.brush_radius = 6
        self.erasing = False
        self._drawing = False
        self._overlay = None
        self._layer = QImage(PET_SIZE, PET_SIZE + HAT_HEADROOM, QImage.Format.Format_ARGB32)
        self._layer.fill(Qt.GlobalColor.transparent)

        from PyQt6.QtWidgets import (
            QVBoxLayout, QHBoxLayout, QPushButton, QGridLayout,
            QSlider, QLineEdit as _QLineEdit,
        )

        layout = QVBoxLayout(self)

        hint = QLabel("Bubble'ın üzerine kıyafetini/aksesuarını çiz:")
        layout.addWidget(hint)

        self.canvas = QLabel()
        self.canvas.setFixedSize(self.CANVAS_SIZE, int(self.CANVAS_SIZE * (PET_SIZE + HAT_HEADROOM) / PET_SIZE))
        self.canvas.setStyleSheet(
            "background: repeating-conic-gradient(#e8e8e8 0% 25%, #ffffff 0% 50%) 0 0/16px 16px;"
            "border-radius: 8px;"
        )
        self.canvas.mousePressEvent = self._canvas_press
        self.canvas.mouseMoveEvent = self._canvas_move
        self.canvas.mouseReleaseEvent = self._canvas_release
        canvas_row = QHBoxLayout()
        canvas_row.addStretch()
        canvas_row.addWidget(self.canvas)
        canvas_row.addStretch()
        layout.addLayout(canvas_row)

        palette_widget = QWidget()
        palette_grid = QGridLayout(palette_widget)
        palette_grid.setSpacing(4)
        for i, hexcol in enumerate(PAINT_PALETTE):
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hexcol}; border-radius: 12px; border: 1px solid #ccc; }}"
                f"QPushButton:hover {{ border: 2px solid #4da3ff; }}"
            )
            btn.clicked.connect(lambda _, c=hexcol: self._set_color(QColor(c)))
            palette_grid.addWidget(btn, i // 8, i % 8)
        layout.addWidget(palette_widget)

        color_row = QHBoxLayout()
        full_color_btn = QPushButton("🎨 Ton/Hex Seç")
        full_color_btn.clicked.connect(self._open_full_color_dialog)
        pick_btn = QPushButton("👁 Ekrandan Al")
        pick_btn.clicked.connect(self._start_eyedropper)
        color_row.addWidget(full_color_btn)
        color_row.addWidget(pick_btn)
        layout.addLayout(color_row)

        tools_row = QHBoxLayout()
        self.brush_slider = QSlider(Qt.Orientation.Horizontal)
        self.brush_slider.setRange(2, 16)
        self.brush_slider.setValue(self.brush_radius)
        self.brush_slider.valueChanged.connect(self._set_brush_size)
        tools_row.addWidget(QLabel("Fırça"))
        tools_row.addWidget(self.brush_slider, stretch=1)
        layout.addLayout(tools_row)

        eraser_row = QHBoxLayout()
        self.eraser_btn = QPushButton("🧹 Silgi")
        self.eraser_btn.setCheckable(True)
        self.eraser_btn.clicked.connect(self._toggle_eraser)
        clear_btn = QPushButton("Temizle")
        clear_btn.clicked.connect(self._clear)
        eraser_row.addWidget(self.eraser_btn)
        eraser_row.addWidget(clear_btn)
        layout.addLayout(eraser_row)

        save_row = QHBoxLayout()
        self.name_input = _QLineEdit()
        self.name_input.setPlaceholderText("Kıyafetin adı (örn: Kırmızı Şapka)")
        save_btn = QPushButton("Kaydet")
        save_btn.setStyleSheet(
            "QPushButton { background: #4da3ff; color: white; border-radius: 8px; padding: 6px 14px; font-weight: bold; }"
        )
        save_btn.clicked.connect(self._save)
        save_row.addWidget(self.name_input, stretch=1)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)

        self._refresh_canvas()

    def _set_color(self, color: QColor):
        self.current_color = color
        self.erasing = False
        self.eraser_btn.setChecked(False)

    def _set_brush_size(self, value):
        self.brush_radius = value

    def _toggle_eraser(self):
        self.erasing = self.eraser_btn.isChecked()

    def _open_full_color_dialog(self):
        from PyQt6.QtWidgets import QColorDialog
        color = QColorDialog.getColor(self.current_color, self, "Renk Seç")
        if color.isValid():
            self._set_color(color)

    def _start_eyedropper(self):
        self.hide()
        self._overlay = ColorPickerOverlay(self._on_color_picked)
        self._overlay.showFullScreen()

    def _on_color_picked(self, color: QColor):
        self._set_color(color)
        self.show()
        self.raise_()

    def _clear(self):
        self._layer.fill(Qt.GlobalColor.transparent)
        self._refresh_canvas()

    def _canvas_to_layer_pos(self, pos):
        scale = PET_SIZE / self.canvas.width()
        return QPointF(pos.x() * scale, pos.y() * scale)

    def _paint_at(self, pos):
        layer_pos = self._canvas_to_layer_pos(pos)
        p = QPainter(self._layer)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if self.erasing:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            p.setBrush(QColor(0, 0, 0, 255))
        else:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setBrush(self.current_color)
        r = self.brush_radius * (PET_SIZE / self.canvas.width())
        p.drawEllipse(layer_pos, r, r)
        p.end()
        self._refresh_canvas()

    def _canvas_press(self, event):
        self._drawing = True
        self._paint_at(event.position())

    def _canvas_move(self, event):
        if self._drawing:
            self._paint_at(event.position())

    def _canvas_release(self, event):
        self._drawing = False

    def _refresh_canvas(self):
        pix = QPixmap(self.canvas.width(), self.canvas.height())
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = self.canvas.width() / PET_SIZE
        painter.scale(scale, scale)
        margin = 6
        bubble_rect = QRectF(margin, margin + HAT_HEADROOM,
                              PET_SIZE - margin * 2, PET_SIZE - margin * 2)
        draw_bubble_face(painter, bubble_rect, blink=False, talking=False,
                          moving=False, facing_right=True)
        painter.resetTransform()
        painter.drawImage(QRectF(0, 0, pix.width(), pix.height()), self._layer)
        painter.end()
        self.canvas.setPixmap(pix)

    def _save(self):
        name = self.name_input.text().strip()
        if not name:
            self.name_input.setPlaceholderText("Önce bir isim yazmalısın!")
            return
        os.makedirs(CUSTOM_ACCESSORY_DIR, exist_ok=True)
        path = os.path.join(CUSTOM_ACCESSORY_DIR, f"{name}.png")
        self._layer.save(path, "PNG")
        CUSTOM_ACCESSORY_IMAGES[name] = QImage(self._layer)
        self.on_saved(name)
        self.close()


class AccessoryWindow(QWidget):
    """Kıyafet/aksesuar seçme penceresi. Üç çizgili menüyle açılıp kapanan
    yan bölüm (Standart / Kendi Kıyafetlerim) içerir, büyütülebilir."""

    def __init__(self, pet_window):
        super().__init__()
        self.pet_window = pet_window
        self.setWindowTitle("Bubble - Kıyafetler")
        self.resize(520, 480)
        self.setMinimumSize(380, 360)

        from PyQt6.QtWidgets import (
            QVBoxLayout, QHBoxLayout, QCheckBox, QLabel as _QLabel, QPushButton,
            QListWidget, QStackedWidget, QSplitter, QWidget as _QWidget, QMessageBox,
        )
        self._QMessageBox = QMessageBox

        outer = QVBoxLayout(self)

        top_bar = QHBoxLayout()
        self.menu_btn = QPushButton("☰")
        self.menu_btn.setFixedSize(30, 30)
        self.menu_btn.setStyleSheet(
            "QPushButton { background: #eee; border-radius: 6px; font-weight: bold; }"
            "QPushButton:hover { background: #ddd; }"
        )
        self.menu_btn.clicked.connect(self._toggle_sidebar)
        top_bar.addWidget(self.menu_btn)
        title = _QLabel("Kıyafetler")
        title.setFont(QFont("Sans", 12, QFont.Weight.Bold))
        top_bar.addWidget(title)
        top_bar.addStretch()
        outer.addLayout(top_bar)

        self.preview = AccessoryPreview(pet_window)
        outer.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignHCenter)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(splitter, stretch=1)

        self.nav_list = QListWidget()
        self.nav_list.addItem("Standart Aksesuarlar")
        self.nav_list.addItem("Kendi Kıyafetlerim")
        self.nav_list.setFixedWidth(170)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        splitter.addWidget(self.nav_list)

        self.pages = QStackedWidget()
        splitter.addWidget(self.pages)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        self._checkboxes = {}

        # --- sayfa 1: standart aksesuarlar ---
        page1 = _QWidget()
        page1_layout = QVBoxLayout(page1)
        for name in ACCESSORY_CATALOG:
            cb = QCheckBox(name)
            cb.setChecked(name in pet_window.active_accessories)
            cb.stateChanged.connect(lambda state, n=name: self._toggle(n, state))
            page1_layout.addWidget(cb)
            self._checkboxes[name] = cb
        page1_layout.addStretch()
        self.pages.addWidget(page1)

        # --- sayfa 2: kendi çizdiğim kıyafetler ---
        page2 = _QWidget()
        page2_outer = QVBoxLayout(page2)
        self._custom_list_layout = QVBoxLayout()
        page2_outer.addLayout(self._custom_list_layout)
        self._custom_rows = {}

        _load_custom_accessories()
        for name in CUSTOM_ACCESSORY_IMAGES:
            self._add_custom_row(name)

        draw_btn = QPushButton("+ Kıyafet Çiz")
        draw_btn.setStyleSheet(
            "QPushButton { background: #4da3ff; color: white; border-radius: 8px; padding: 8px; font-weight: bold; }"
            "QPushButton:hover { background: #3a8ee0; }"
        )
        draw_btn.clicked.connect(self._open_draw_window)
        page2_outer.addWidget(draw_btn)
        page2_outer.addStretch()
        self.pages.addWidget(page2)

        note = _QLabel("Daha fazla aksesuar yakında eklenecek.")
        note.setStyleSheet("color: gray; font-size: 11px;")
        outer.addWidget(note)

        self.nav_list.setCurrentRow(0)

    def _toggle_sidebar(self):
        self.nav_list.setVisible(not self.nav_list.isVisible())

    def _on_nav_changed(self, index: int):
        if index >= 0:
            self.pages.setCurrentIndex(index)

    def _add_custom_row(self, name: str):
        from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QWidget as _QWidget
        row = _QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        cb = QCheckBox(name)
        cb.setChecked(name in self.pet_window.active_accessories)
        cb.stateChanged.connect(lambda state, n=name: self._toggle(n, state))
        del_btn = QPushButton("🗑")
        del_btn.setFixedSize(26, 26)
        del_btn.setStyleSheet(
            "QPushButton { background: #ffecec; border-radius: 6px; }"
            "QPushButton:hover { background: #ffc9c9; }"
        )
        del_btn.clicked.connect(lambda _, n=name: self._delete_custom(n))
        row_layout.addWidget(cb, stretch=1)
        row_layout.addWidget(del_btn)
        self._custom_list_layout.addWidget(row)
        self._checkboxes[name] = cb
        self._custom_rows[name] = row

    def _open_draw_window(self):
        self._draw_window = AccessoryDrawWindow(on_saved=self._on_custom_saved)
        self._draw_window.show()

    def _on_custom_saved(self, name: str):
        if name not in self._checkboxes:
            self._add_custom_row(name)
        self.pet_window.active_accessories.add(name)
        self._checkboxes[name].setChecked(True)
        self.nav_list.setCurrentRow(1)
        self.preview.update()
        self.pet_window.update()

    def _delete_custom(self, name: str):
        reply = self._QMessageBox.question(
            self, "Kıyafeti Sil", f"\"{name}\" kıyafetini silmek istiyor musun?",
            self._QMessageBox.StandardButton.Yes | self._QMessageBox.StandardButton.No,
        )
        if reply != self._QMessageBox.StandardButton.Yes:
            return
        path = os.path.join(CUSTOM_ACCESSORY_DIR, f"{name}.png")
        if os.path.exists(path):
            os.remove(path)
        CUSTOM_ACCESSORY_IMAGES.pop(name, None)
        self.pet_window.active_accessories.discard(name)
        self._checkboxes.pop(name, None)
        row = self._custom_rows.pop(name, None)
        if row is not None:
            row.setParent(None)
            row.deleteLater()
        self.preview.update()
        self.pet_window.update()

    def _toggle(self, name: str, state: int):
        if state:
            self.pet_window.active_accessories.add(name)
        else:
            self.pet_window.active_accessories.discard(name)
        self.preview.update()
        self.pet_window.update()


from PyQt6.QtCore import QObject, QThread, pyqtSignal

BUBBLE_DEBUG = os.environ.get("BUBBLE_DEBUG") == "1"


def _dbg(msg):
    if BUBBLE_DEBUG:
        print(f"[bubble-debug] {msg}", file=sys.stderr)


class _AsyncWorker(QObject):
    """AI/ağ çağrılarını arka planda çalıştırıp ana thread'i (ve
    animasyonları) dondurmamak için kullanılır."""
    finished = pyqtSignal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            result = self.fn()
        except Exception as e:
            result = f"Bir hata oldu: {e}"
        self.finished.emit(result or "")


class RemoteChatSession:
    """Ağ sunucusuna (bubble_server.py) bağlanan her ayrı cihaz için hafif
    bir sohbet durumu (kısa geçmiş + onay bekleyen komut). Masaüstündeki
    PetWindow kendi _chat_history/_pending_terminal_cmd'sini ayrı tutar,
    bu SADECE uzak (telefon/tablet) istemciler içindir."""
    def __init__(self):
        self.chat_history = load_recent_history_for_context()
        self.pending_cmd = None


def _session_remember(session: "RemoteChatSession", user_text: str, reply: str):
    session.chat_history = (session.chat_history + [
        {"role": "user", "content": user_text},
        {"role": "assistant", "content": reply},
    ])[-8:]
    bubble_gecmis_kaydet(user_text, reply, kaynak="uzak")


def _build_prompt_with_context(user_text: str) -> str:
    """Vault/not context'i VE geçmiş sohbetlerden alakalı anıları (varsa)
    tek bir arka plan bloğunda birleştirip prompt'a ekler. İkisi de yerel/
    ucuz işlemler (vault_qa embedding cache'li, own-history saf kelime
    kesişimi) - ek bir AI çağrısı gerektirmediği için hız kaybı yok."""
    parcalar = []
    if HAS_VAULT_QA:
        try:
            vault_context = get_context_for_query(user_text, top_k=2)
            if vault_context:
                parcalar.append(vault_context)
        except Exception as e:
            print(f"[pet] vault_qa hatası: {e}", file=sys.stderr)

    try:
        own_context = get_relevant_own_history_context(user_text, top_k=2)
        if own_context:
            parcalar.append("Geçmiş sohbetlerimizden ilgili anılar:\n" + own_context)
    except Exception as e:
        print(f"[pet] own-history context hatası: {e}", file=sys.stderr)

    if not parcalar:
        return user_text

    context = "\n\n".join(parcalar)
    return (
        "(Aşağısı SADECE senin arka plan bilgin, kullanıcıya gösterme ve "
        "tekrar yazma, sadece cevabını bilgilendirmek için kullan:)\n"
        f"{context}\n\n"
        "(Şimdi kullanıcının mesajına yukarıdaki bilgiyi kopyalamadan, "
        "SADECE 1-2 kısa cümleyle, kendi cümlelerinle cevap ver:)\n"
        f"Kullanıcı: {user_text}"
    )


def generate_reply_for_session(user_text: str, session: "RemoteChatSession") -> str:
    """PetWindow._generate_reply ile birebir aynı mantık, ama Qt widget'larına
    bağlı olmayan tekrar-kullanılabilir çekirdek. Ağ sunucusu (ve istenirse
    ileride masaüstü de) buradan geçer, mantık iki yerde ayrı ayrı bakım
    gerektirmesin diye tek yerde tutuluyor."""
    for handler in (handle_server_command, handle_file_command, handle_web_command, handle_research_command):
        reply = handler(user_text)
        if reply is not None:
            _session_remember(session, user_text, reply)
            return reply

    if session.pending_cmd:
        cmd = session.pending_cmd
        session.pending_cmd = None
        if re.match(r"^(evet|onayl)", user_text.strip(), re.IGNORECASE):
            output = _run_shell_command(cmd)
            try:
                append_note(f"[terminal] {cmd}\nÇıktı: {output[:500]}")
            except Exception:
                pass
            reply = f"Çalıştırdım:\n\n{output}"[:1500]
        else:
            reply = "Tamam, o komutu çalıştırmadım."
        _session_remember(session, user_text, reply)
        return reply

    prompt = _build_prompt_with_context(user_text)
    if pending_cmd:
        session.pending_cmd = pending_cmd
    if text:
        reply = _sanitize_reply(text)
        _session_remember(session, user_text, reply)
        return reply

    reply = _sanitize_reply(ask_ai(prompt) or "Şu an düşüncelerimi toparlayamadım, tekrar dener misin?")
    _session_remember(session, user_text, reply)
    return reply


class ChatWindow(QWidget):
    """Bubble ile tam ekranlı sohbet arayüzü. Üstte Bubble'ın oturduğu
    minder, altında mesaj geçmişi ve yazı kutusu var."""

    CUSHION_H = 46
    WIDTH = 340
    HEIGHT = 460

    def __init__(self, on_send):
        super().__init__()
        self.on_send = on_send
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._drag_offset = None

        from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QScrollArea, QPushButton

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # panel: yuvarlak köşeli, arka planlı ana gövde
        panel = QWidget()
        panel.setStyleSheet(
            "background-color: rgba(255,255,255,245); border-radius: 16px;"
        )
        outer.addWidget(panel)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)

        # minder: Bubble'ın oturacağı üst şerit (sürüklenebilir alan)
        self.cushion = QWidget()
        self.cushion.setFixedHeight(self.CUSHION_H)
        self.cushion.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
            "stop:0 #ffb86b, stop:1 #ff9f4d);"
            "border-top-left-radius: 16px; border-top-right-radius: 16px;"
        )
        panel_layout.addWidget(self.cushion)

        close_btn = QPushButton("×", panel)
        close_btn.setFixedSize(24, 24)
        close_btn.move(self.WIDTH - 32, 8)
        close_btn.setStyleSheet(
            "QPushButton { background: rgba(0,0,0,60); color: white; "
            "border-radius: 12px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(0,0,0,110); }"
        )
        close_btn.clicked.connect(self.hide)

        # mesaj listesi
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("border: none; background: transparent;")
        self.messages_container = QWidget()
        self.messages_container.setStyleSheet("background: transparent;")
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.addStretch()
        self.scroll.setWidget(self.messages_container)
        panel_layout.addWidget(self.scroll, stretch=1)

        # yazı kutusu
        input_row = QWidget()
        input_row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(input_row)
        row_layout.setContentsMargins(10, 8, 10, 10)
        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Bubble'a yaz...")
        self.input_box.setStyleSheet(
            "background: #f0f0f0; border-radius: 10px; padding: 8px; font-size: 13px;"
        )
        self.input_box.returnPressed.connect(self._submit)
        send_btn = QPushButton("Gönder")
        send_btn.setStyleSheet(
            "QPushButton { background: #4da3ff; color: white; border-radius: 10px; "
            "padding: 8px 14px; font-weight: bold; }"
            "QPushButton:hover { background: #3a8ee0; }"
        )
        send_btn.clicked.connect(self._submit)
        row_layout.addWidget(self.input_box, stretch=1)
        row_layout.addWidget(send_btn)
        panel_layout.addWidget(input_row)

        self.hide()

    def _submit(self):
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.on_send(text)

    def add_message(self, text: str, from_user: bool):
        from PyQt6.QtWidgets import QHBoxLayout as _QHBoxLayout, QLabel as _QLabel
        row = _QHBoxLayout()
        label = _QLabel(text)
        label.setWordWrap(True)
        label.setMaximumWidth(220)
        if from_user:
            label.setStyleSheet(
                "background-color: #4da3ff; color: white; border-radius: 10px; padding: 8px;"
            )
            row.addStretch()
            row.addWidget(label)
        else:
            label.setStyleSheet(
                "background-color: #f0f0f0; color: black; border-radius: 10px; padding: 8px;"
            )
            row.addWidget(label)
            row.addStretch()
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container.setLayout(row)
        # addStretch en sonda kalsın diye onun bir önüne ekliyoruz
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, container)

        def _scroll_down():
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
        QTimer.singleShot(30, _scroll_down)

    def add_confirm_buttons(self):
        """Bekleyen (silme/yıkıcı) bir terminal komutu onayı için mesajın
        altına gerçek Evet/Hayır butonu ekler. Tıklanınca normal 'evet'/
        'hayır' mesajı gönderilmiş gibi davranır, sonra kendini gizler."""
        from PyQt6.QtWidgets import QHBoxLayout as _QHBoxLayout, QPushButton as _QPushButton

        row = _QHBoxLayout()
        row.addStretch()
        yes_btn = _QPushButton("✅ Evet")
        no_btn = _QPushButton("❌ Hayır")
        for btn, color in ((yes_btn, "#4da3ff"), (no_btn, "#e0e0e0")):
            btn.setStyleSheet(
                f"QPushButton {{ background: {color}; border-radius: 8px; padding: 6px 12px; "
                f"font-weight: bold; {'color: white;' if color != '#e0e0e0' else ''} }}"
            )
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container.setLayout(row)
        row.addWidget(yes_btn)
        row.addWidget(no_btn)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, container)

        def _click(text):
            container.setParent(None)
            container.deleteLater()
            self.on_send(text)

        yes_btn.clicked.connect(lambda: _click("evet"))
        no_btn.clicked.connect(lambda: _click("hayır"))

        def _scroll_down():
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
        QTimer.singleShot(30, _scroll_down)

    # ---- minderden sürükleme ----
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= self.CUSHION_H:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._drag_offset = None


class ColorPickerOverlay(QWidget):
    """Tam ekran şeffaf katman: ekrandaki herhangi bir yere tıklayınca
    o pikselin rengini alır (basit 'eyedropper')."""

    def __init__(self, on_pick):
        super().__init__()
        self.on_pick = on_pick
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        screen = QApplication.primaryScreen()
        self._pixmap = screen.grabWindow(0)
        geo = screen.geometry()
        self.setGeometry(geo)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._pixmap)

    def mousePressEvent(self, event: QMouseEvent):
        pos = event.position().toPoint()
        img = self._pixmap.toImage()
        color = img.pixelColor(pos)
        self.on_pick(color)
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()


PAINT_PALETTE = [
    "#ffffff", "#c0c0c0", "#6b6b6b", "#1a1a1a",
    "#ff6b6b", "#ffa94d", "#ffd93d", "#a3e635",
    "#4ade80", "#2dd4bf", "#38bdf8", "#818cf8",
    "#c084fc", "#f472b6", "#8b5e34", "#e5d4b0",
]


class PaintWindow(QWidget):
    """Bubble'ın üstünü fırçayla boyayabildiğimiz panel. Çizim, burada ayrı
    bir tuvalde değil, doğrudan gerçek (masaüstündeki) Bubble'ın üzerinde
    yapılır - bu pencere sadece araçları (renk/fırça/silgi) barındırır."""

    CUSHION_H = 46
    WIDTH = 300
    HEIGHT = 300

    def __init__(self, on_clear, on_close=None):
        super().__init__()
        self.on_clear = on_clear
        self.on_close = on_close
        self.current_color = QColor("#ff6b6b")
        self.brush_radius = 7
        self.erasing = False
        self._overlay = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._drag_offset = None

        from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QPushButton, QGridLayout, QSlider

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        panel = QWidget()
        panel.setStyleSheet("background-color: rgba(255,255,255,245); border-radius: 16px;")
        outer.addWidget(panel)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(8)

        self.cushion = QWidget()
        self.cushion.setFixedHeight(self.CUSHION_H)
        self.cushion.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
            "stop:0 #ffb86b, stop:1 #ff9f4d);"
            "border-top-left-radius: 16px; border-top-right-radius: 16px;"
        )
        panel_layout.addWidget(self.cushion)

        hint = QLabel("Bubble'ın üzerine doğrudan çizebilirsin 🎨")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #666; font-size: 11px; padding: 0 12px;")
        panel_layout.addWidget(hint)

        close_btn = QPushButton("×", panel)
        close_btn.setFixedSize(24, 24)
        close_btn.move(self.WIDTH - 32, 8)
        close_btn.setStyleSheet(
            "QPushButton { background: rgba(0,0,0,60); color: white; border-radius: 12px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(0,0,0,110); }"
        )
        close_btn.clicked.connect(self._request_close)

        # --- ton/hex seç (asıl renk menüsü) + ekrandan al ---
        color_row = QHBoxLayout()
        color_row.setContentsMargins(12, 0, 12, 0)
        full_color_btn = QPushButton("🎨 Ton/Hex Seç")
        full_color_btn.clicked.connect(self._open_full_color_dialog)
        pick_btn = QPushButton("👁 Ekrandan Al")
        pick_btn.clicked.connect(self._start_eyedropper)
        color_row.addWidget(full_color_btn)
        color_row.addWidget(pick_btn)
        panel_layout.addLayout(color_row)

        # --- fırça boyutu ---
        tools_row = QHBoxLayout()
        tools_row.setContentsMargins(12, 0, 12, 0)
        self.brush_slider = QSlider(Qt.Orientation.Horizontal)
        self.brush_slider.setRange(2, 16)
        self.brush_slider.setValue(self.brush_radius)
        self.brush_slider.valueChanged.connect(self._set_brush_size)
        tools_row.addWidget(QLabel("Fırça"))
        tools_row.addWidget(self.brush_slider, stretch=1)
        panel_layout.addLayout(tools_row)

        # --- silgi + temizle ---
        buttons_row = QHBoxLayout()
        buttons_row.setContentsMargins(12, 0, 12, 12)
        self.eraser_btn = QPushButton("🧹 Silgi")
        self.eraser_btn.setCheckable(True)
        self.eraser_btn.clicked.connect(self._toggle_eraser)
        clear_btn = QPushButton("Hepsini Temizle")
        clear_btn.clicked.connect(self.on_clear)
        buttons_row.addWidget(self.eraser_btn)
        buttons_row.addWidget(clear_btn)
        panel_layout.addLayout(buttons_row)

        self._style_buttons(full_color_btn, pick_btn, clear_btn)
        self.hide()

    def _style_buttons(self, *buttons):
        for b in buttons:
            b.setStyleSheet(
                "QPushButton { background: #eee; border-radius: 8px; padding: 6px; }"
                "QPushButton:hover { background: #ddd; }"
            )

    def _set_color(self, color: QColor):
        self.current_color = color
        self.erasing = False
        self.eraser_btn.setChecked(False)

    def _set_brush_size(self, value):
        self.brush_radius = value

    def _toggle_eraser(self):
        self.erasing = self.eraser_btn.isChecked()

    def _request_close(self):
        # Panel kapatılınca boyama işi tamamen bitsin (Bubble üzerindeki
        # çizim öyle kalır); on_close verilmemişse eskisi gibi sadece gizle.
        if self.on_close is not None:
            self.on_close()
        else:
            self.hide()

    def _open_full_color_dialog(self):
        from PyQt6.QtWidgets import QColorDialog
        color = QColorDialog.getColor(self.current_color, self, "Renk Seç (Ton, Doygunluk, Hex kodu)")
        if color.isValid():
            self._set_color(color)

    def _start_eyedropper(self):
        self.hide()
        self._overlay = ColorPickerOverlay(self._on_color_picked)
        self._overlay.showFullScreen()

    def _on_color_picked(self, color: QColor):
        self._set_color(color)
        self.show()
        self.raise_()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= self.CUSHION_H:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._drag_offset = None


class PetWindow(QWidget):
    accessories_changed_signal = pyqtSignal()  # web sunucusu (ayrı thread) icin - thread-safe

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        _no_focus_flags(self)
        # Pencere, küreden (PET_SIZE) HAT_HEADROOM kadar daha uzun açılıyor;
        # küre her zaman pencerenin ALT kısmında çiziliyor, üstteki boşluk
        # şapkanın taşan sivri ucu için ayrılmış oluyor.
        self.resize(PET_SIZE, PET_SIZE + HAT_HEADROOM)

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.width() - PET_SIZE - 60,
                   screen.height() - PET_SIZE - HAT_HEADROOM - 80)

        self.bubble = SpeechBubble()
        self.reply_box = ReplyBox(on_submit=self._handle_user_reply)
        self._drag_offset = None
        self._dragged = False
        self._blink = False
        self._talking = False
        self._moving = False
        self._facing_right = True
        self.active_accessories = set()
        self.accessories_changed_signal.connect(self._on_accessories_changed_from_web)
        self.accessory_window = None
        self.chat_window = ChatWindow(on_send=self._handle_chat_message)
        self._pending_terminal_cmd = None
        self._chat_history = load_recent_history_for_context()  # [{"role": "user"/"assistant", "content": str}, ...]
        self._paint_layer = QImage(PET_SIZE, PET_SIZE + HAT_HEADROOM, QImage.Format.Format_ARGB32)
        self._paint_layer.fill(Qt.GlobalColor.transparent)
        self._paint_mode = False
        self._painting = False
        self.paint_window = PaintWindow(on_clear=self._clear_paint, on_close=self.close_paint)
        self._recording_proc = None
        self._voice_tmp_path = os.path.join(BUBBLE_DIR, "_ses_kayit.wav")
        self._setup_global_hotkey()
        self.glide_timer = QTimer(self)
        self.glide_timer.timeout.connect(self._glide_step)
        self._glide_target = None
        self._glide_callback = None

        self.bounce_timer = QTimer(self)
        self.bounce_timer.timeout.connect(self._toggle_blink)
        self.bounce_timer.start(2500)

        # Pencereyi periyodik olarak öne getir (bazı KDE/Wayland kurulumlarında
        # always-on-top zamanla bozulabiliyor, bu bir güvence)
        self.raise_timer = QTimer(self)
        self.raise_timer.timeout.connect(self._keep_on_top)
        self.raise_timer.start(4000)

        self.talk_timer = QTimer(self)
        self.talk_timer.setSingleShot(True)
        self.talk_timer.timeout.connect(self._idle_talk)
        self._schedule_next_idle_talk()

        # Ekranda uçarak rastgele dolaşma
        self.wander_timer = QTimer(self)
        self.wander_timer.setSingleShot(True)
        self.wander_timer.timeout.connect(self._start_wander)
        self._schedule_next_wander()

        self.wander_step_timer = QTimer(self)
        self.wander_step_timer.timeout.connect(self._wander_step)
        self._wander_target = self.pos()

        self._setup_tray()
        self.show()

    # ---- sistem tepsisi ----
    def _setup_tray(self):
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        _icon_painter = QPainter(pixmap)
        draw_bubble_face(
            _icon_painter, QRectF(2, 2, 28, 28),
            blink=False, talking=False, moving=False, facing_right=True,
        )
        _icon_painter.end()
        self.tray = QSystemTrayIcon(QIcon(pixmap))
        self.tray.setToolTip("Bubble")

        menu = QMenu()
        talk_action = QAction("Konuş", self)
        talk_action.triggered.connect(self._toggle_chat)
        clothes_action = QAction("Kıyafetler", self)
        clothes_action.triggered.connect(self._open_accessory_window)
        paint_action = QAction("Boya", self)
        paint_action.triggered.connect(self._toggle_paint)

        self.update_action = QAction("Otomatik Güncelleme", self)
        self.update_action.setCheckable(True)
        self.update_action.setChecked(_auto_update_enabled())
        self.update_action.toggled.connect(_set_auto_update)

        check_now_action = QAction("Şimdi Güncelleme Kontrol Et", self)
        check_now_action.triggered.connect(self._check_update_now)

        self.server_action = QAction("Ağ Sunucusu (telefon/tablet erişimi)", self)
        self.server_action.setCheckable(True)
        self.server_action.toggled.connect(self._toggle_network_server)
        show_address_action = QAction("Sunucu Adresini Göster", self)
        show_address_action.triggered.connect(self._show_server_info)

        quit_action = QAction("Çıkış", self)
        quit_action.triggered.connect(QApplication.instance().quit)

        menu.addAction(talk_action)
        menu.addAction(clothes_action)
        menu.addAction(paint_action)
        menu.addSeparator()
        menu.addAction(self.update_action)
        menu.addAction(check_now_action)
        menu.addSeparator()
        menu.addAction(self.server_action)
        menu.addAction(show_address_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.show()

        # 6 saatte bir sessizce güncelleme kontrolü
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self._check_update_silent)
        self._update_timer.start(6 * 60 * 60 * 1000)
        QTimer.singleShot(15000, self._check_update_silent)  # açılıştan 15sn sonra bir kere

    def _check_update_silent(self):
        if not _auto_update_enabled():
            return
        try:
            if check_for_update():
                restart_app()
        except Exception as exc:
            print(f"[update] kontrol basarisiz: {exc}", file=sys.stderr)

    def _check_update_now(self):
        try:
            if check_for_update():
                restart_app()
            else:
                self.tray.showMessage("Bubble", "Zaten güncel.", QSystemTrayIcon.MessageIcon.Information, 3000)
        except Exception as exc:
            self.tray.showMessage("Bubble", f"Güncelleme kontrolü başarısız: {exc}", QSystemTrayIcon.MessageIcon.Warning, 4000)

    def _render_avatar_png(self):
        """Web sayfasında gösterilecek Bubble görselini (ana thread'de,
        Qt guvenligi icin) uretir - suanki kiyafet/aksesuarlariyla birlikte."""
        try:
            os.makedirs(os.path.dirname(bubble_server.AVATAR_PATH), exist_ok=True)
            pix = QPixmap(160, 160)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            rect = QRectF(6, 6, 148, 148)
            draw_bubble_face(painter, rect, blink=False, talking=False, moving=False,
                              facing_right=True, accessories=self.active_accessories)
            _draw_custom_accessories(painter, QRectF(0, 0, 160, 160), self.active_accessories)
            painter.end()
            pix.save(bubble_server.AVATAR_PATH, "PNG")
        except Exception as exc:
            print(f"[server] avatar üretilemedi: {exc}", file=sys.stderr)

    def _toggle_accessory_from_web(self, name: str):
        """bubble_server.py'den (ayri Flask thread'inden) cagrilir. Set
        islemi GIL altinda guvenli, ama UI guncellemesi (repaint) MUTLAKA
        ana thread'de olmali - QTimer.singleShot ayri thread'den GUVENLI
        DEGIL (o thread'de Qt event loop yok), bu yuzden Qt sinyali
        kullaniyoruz: sinyal farkli thread'den emit edilince Qt otomatik
        olarak kuyruklu (queued) baglantiya gecer, callback ana thread'de
        calisir."""
        if name in self.active_accessories:
            self.active_accessories.discard(name)
        else:
            self.active_accessories.add(name)
        self.accessories_changed_signal.emit()

    def _on_accessories_changed_from_web(self):
        self._render_avatar_png()
        self.update()
        if self.accessory_window is not None:
            self.accessory_window.preview.update()
            for name, cb in self.accessory_window._checkboxes.items():
                cb.blockSignals(True)
                cb.setChecked(name in self.active_accessories)
                cb.blockSignals(False)

    def _list_accessories_for_web(self):
        """Web sunucusunun /api/accessories icin kullandigi liste - hem
        standart hem kendi cizilen (custom) aksesuarlar."""
        items = [{"name": n, "active": n in self.active_accessories, "custom": False}
                  for n in ACCESSORY_CATALOG]
        _load_custom_accessories()
        items += [{"name": n, "active": n in self.active_accessories, "custom": True}
                   for n in CUSTOM_ACCESSORY_IMAGES]
        return items

    def _toggle_network_server(self, enabled: bool):
        if not HAS_BUBBLE_SERVER:
            self.tray.showMessage(
                "Bubble",
                "Ağ sunucusu için Flask kurulu değil. Terminalde: pip install flask qrcode[pil]",
                QSystemTrayIcon.MessageIcon.Warning, 6000,
            )
            self.server_action.setChecked(False)
            return
        if not enabled:
            self.tray.showMessage(
                "Bubble",
                "Sunucu bir sonraki açılışta devre dışı kalacak. Şu an için "
                "tamamen kapatmak için Bubble'ı yeniden başlat.",
                QSystemTrayIcon.MessageIcon.Information, 5000,
            )
            return
        self._render_avatar_png()
        try:
            info = bubble_server.start_server(
                reply_fn=generate_reply_for_session, session_cls=RemoteChatSession,
                accessory_list_fn=self._list_accessories_for_web,
                accessory_toggle_fn=self._toggle_accessory_from_web,
            )
        except Exception as exc:
            self.tray.showMessage("Bubble", f"Sunucu başlatılamadı: {exc}",
                                   QSystemTrayIcon.MessageIcon.Warning, 5000)
            self.server_action.setChecked(False)
            return
        self._show_server_info(info)

    def _show_server_info(self, info=None):
        if not HAS_BUBBLE_SERVER:
            return
        if info is None:
            info = bubble_server.get_server_info()
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel as _QLabel

        dlg = QDialog(self)
        dlg.setWindowTitle("Bubble Ağ Sunucusu")
        layout = QVBoxLayout(dlg)
        layout.addWidget(_QLabel(
            f"<b>Adres:</b> {info['url']}<br><b>PIN:</b> {info['pin']}<br><br>"
            "Aynı Wi-Fi'deki telefon/tablet tarayıcısından bu adrese girip "
            "PIN'i yazması yeterli."
        ))
        qr_bytes = bubble_server.make_qr_png_bytes(info["url"])
        if qr_bytes:
            qr_label = _QLabel()
            qr_pix = QPixmap()
            qr_pix.loadFromData(qr_bytes)
            qr_label.setPixmap(qr_pix.scaled(200, 200, Qt.AspectRatioMode.KeepAspectRatio))
            layout.addWidget(qr_label, alignment=Qt.AlignmentFlag.AlignHCenter)
        else:
            layout.addWidget(_QLabel("(QR kod için: pip install qrcode[pil])"))
        dlg.exec()

    def _open_accessory_window(self):
        if self.accessory_window is None:
            self.accessory_window = AccessoryWindow(self)
        self.accessory_window.show()
        self.accessory_window.raise_()
        self.accessory_window.activateWindow()

    # ---- görünüm ----
    def _toggle_blink(self):
        self._blink = not self._blink
        self.update()

    def _run_async(self, fn, on_done):
        thread = QThread(self)
        worker = _AsyncWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def _finish(result):
            on_done(result)
            thread.quit()
            thread.wait()
            self._bg_threads.discard((thread, worker))

        worker.finished.connect(_finish)
        if not hasattr(self, "_bg_threads"):
            self._bg_threads = set()
        self._bg_threads.add((thread, worker))
        thread.start()

    def _keep_on_top(self):
        if self.chat_window.isVisible():
            self.chat_window.raise_()
        self.raise_()

    # ---- sohbet arayüzü ----
    def _glide_to(self, target: QPoint, on_arrive=None):
        self._glide_target = target
        self._glide_callback = on_arrive
        dx = target.x() - self.x()
        if abs(dx) > 4:
            self._facing_right = dx >= 0
        self._moving = True
        self.update()
        self.glide_timer.start(16)

    def _glide_step(self):
        target = self._glide_target
        cur = self.pos()
        dx = target.x() - cur.x()
        dy = target.y() - cur.y()
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 3:
            self.move(target)
            self.glide_timer.stop()
            self._moving = False
            self.update()
            if self._glide_callback:
                self._glide_callback()
            return
        step = max(2.0, dist * 0.08)
        step = min(step, dist)
        self.move(QPoint(
            int(round(cur.x() + dx / dist * step)),
            int(round(cur.y() + dy / dist * step)),
        ))

    def open_chat(self):
        _dbg("open_chat çağrıldı")
        if self.paint_window.isVisible():
            self.close_paint()
        if self.wander_step_timer.isActive():
            self.wander_step_timer.stop()
        self.wander_timer.stop()

        screen = QApplication.primaryScreen().availableGeometry()
        chat_x = screen.width() - ChatWindow.WIDTH - 40
        chat_y = screen.height() - ChatWindow.HEIGHT - 40
        self.chat_window.move(chat_x, chat_y)
        self.chat_window.show()
        self.chat_window.raise_()
        self.chat_window.activateWindow()

        cushion_center_x = chat_x + ChatWindow.WIDTH // 2
        cushion_top_y = chat_y + 4
        target = QPoint(cushion_center_x - PET_SIZE // 2, cushion_top_y - HAT_HEADROOM)
        _dbg(f"pet hedefe kayıyor: {target.x()},{target.y()} (şu an: {self.x()},{self.y()})")
        self._glide_to(target)

    def close_chat(self):
        self.chat_window.hide()
        self._schedule_next_wander()

    def _toggle_chat(self):
        if self.chat_window.isVisible():
            self.close_chat()
        else:
            self.open_chat()

    def _clear_paint(self):
        self._paint_layer.fill(Qt.GlobalColor.transparent)
        self.update()

    def _paint_at(self, posf):
        p = QPainter(self._paint_layer)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if self.paint_window.erasing:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            p.setBrush(QColor(0, 0, 0, 255))
        else:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setBrush(self.paint_window.current_color)
        p.drawEllipse(posf, self.paint_window.brush_radius, self.paint_window.brush_radius)
        p.end()
        self.update()

    def open_paint(self):
        if self.paint_window.isVisible():
            return
        if self.chat_window.isVisible():
            self.close_chat()
        if self.wander_step_timer.isActive():
            self.wander_step_timer.stop()
        self.wander_timer.stop()

        screen = QApplication.primaryScreen().availableGeometry()
        win_x = screen.width() - PaintWindow.WIDTH - 40
        win_y = screen.height() - PaintWindow.HEIGHT - 40
        self.paint_window.move(win_x, win_y)
        self.paint_window.show()
        self.paint_window.raise_()

        cushion_center_x = win_x + PaintWindow.WIDTH // 2
        cushion_top_y = win_y + 4
        target = QPoint(cushion_center_x - PET_SIZE // 2, cushion_top_y - HAT_HEADROOM)
        self._glide_to(target, on_arrive=lambda: setattr(self, "_paint_mode", True))

    def close_paint(self):
        self.paint_window.hide()
        self._paint_mode = False
        self._painting = False
        self._schedule_next_wander()

    def _toggle_paint(self):
        if self.paint_window.isVisible():
            self.close_paint()
        else:
            self.open_paint()

    def _handle_chat_message(self, user_text: str):
        self.chat_window.add_message(user_text, from_user=True)

        def on_done(reply):
            self.chat_window.add_message(reply, from_user=False)
            self._talk_mouth(reply)
            if getattr(self, "_pending_terminal_cmd", None):
                self.chat_window.add_confirm_buttons()

        self._run_async(lambda: self._generate_reply(user_text), on_done)

    # ---- Alt+Space ile sesli komut ----
    def _setup_global_hotkey(self):
        """KDE'nin genel kısayol sistemi Alt+Space'e basıldığında
        `pkill -USR1 -f masaustu_pet.py` çalıştıracak şekilde ayarlanmalı
        (bkz. kur talimatı). Biz sadece SIGUSR1'i dinliyoruz."""
        if not hasattr(signal, "SIGUSR1"):
            print("[pet] bu işletim sisteminde (Windows) Alt+Space sesli komut desteklenmiyor.", file=sys.stderr)
            return
        try:
            signal.signal(signal.SIGUSR1, lambda *a: QTimer.singleShot(0, self._toggle_voice_capture))
        except Exception as e:
            print(f"[pet] sinyal kurulamadı: {e}", file=sys.stderr)
        # Qt'nin C++ event loop'u Python sinyallerini geciktirebiliyor;
        # düzenli aralıklarla Python bytecode'una dönmesini sağlıyoruz.
        self._signal_pump_timer = QTimer(self)
        self._signal_pump_timer.timeout.connect(lambda: None)
        self._signal_pump_timer.start(200)

    def _toggle_voice_capture(self):
        if self._recording_proc:
            self._stop_voice_capture()
        else:
            self._start_voice_capture()

    def _start_voice_capture(self):
        try:
            self._recording_proc = subprocess.Popen(
                ["arecord", "-f", "cd", "-t", "wav", self._voice_tmp_path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            self.bubble.show_message(f"Mikrofon başlatılamadı: {e}", self._ball_pos())
            self._recording_proc = None
            return
        self.bubble.show_message("Dinliyorum... (durdurmak için tekrar Alt+Space)", self._ball_pos())

    def _stop_voice_capture(self):
        proc = self._recording_proc
        self._recording_proc = None
        if not proc:
            return
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()

        path = self._voice_tmp_path

        def on_done(text):
            if not text:
                self.bubble.show_message("Bir şey duyamadım 🙉", self._ball_pos())
                return
            if self.chat_window.isVisible():
                self._handle_chat_message(text)
            else:
                self._handle_user_reply(text)

        self._run_async(lambda: transcribe_audio(path), on_done)

    # ---- uçarak dolaşma ----
    def _schedule_next_wander(self):
        delay = random.randint(15_000, 45_000)
        self.wander_timer.start(delay)

    def _start_wander(self):
        screen = QApplication.primaryScreen().availableGeometry()
        margin = 20
        max_x = max(margin, screen.width() - PET_SIZE - margin)
        max_y = max(margin, screen.height() - PET_SIZE - HAT_HEADROOM - margin)
        self._wander_target = QPoint(random.randint(margin, max_x), random.randint(margin, max_y))
        _dbg(f"_start_wander tetiklendi, hedef: {self._wander_target.x()},{self._wander_target.y()}")

        dx = self._wander_target.x() - self.x()
        if abs(dx) > 4:  # yatayda ciddi bir hareket yoksa yön değiştirme
            self._facing_right = dx >= 0

        self._moving = True
        self.update()

        if self.wander_step_timer.isActive():
            self.wander_step_timer.stop()
        self.wander_step_timer.start(16)  # ~60 fps adımlarla hareket

    def _wander_step(self):
        target = self._wander_target
        cur = self.pos()
        dx = target.x() - cur.x()
        dy = target.y() - cur.y()
        dist = (dx * dx + dy * dy) ** 0.5

        if dist < 3:
            self.move(target)
            self.wander_step_timer.stop()
            self._end_wander()
            return

        # sabit hız yerine mesafeyle orantılı adım -> yavaşlayarak varan,
        # havada süzülen bir his verir
        step = max(1.5, dist * 0.06)
        step = min(step, dist)
        self.move(QPoint(
            int(round(cur.x() + dx / dist * step)),
            int(round(cur.y() + dy / dist * step)),
        ))

    def _end_wander(self):
        self._moving = False
        self.update()
        self._schedule_next_wander()

    def paintEvent(self, event):
        painter = QPainter(self)
        margin = 6
        # Küre, pencerenin ALT kısmına (HAT_HEADROOM kadar aşağı kaydırılmış)
        # çiziliyor; üstte kalan boşluğa şapka taşabiliyor.
        rect = QRectF(margin, margin + HAT_HEADROOM,
                       PET_SIZE - margin * 2, PET_SIZE - margin * 2)
        draw_bubble_face(
            painter, rect,
            blink=self._blink, talking=self._talking,
            moving=self._moving, facing_right=self._facing_right,
            accessories=self.active_accessories,
        )

        if not self._paint_layer.isNull():
            painter.save()
            clip_path = QPainterPath()
            clip_path.addEllipse(rect)
            painter.setClipPath(clip_path)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(QRectF(0, 0, self.width(), self.height()), self._paint_layer)
            painter.restore()

        _draw_custom_accessories(
            painter, QRectF(0, 0, self.width(), self.height()), self.active_accessories
        )

    def _ball_pos(self) -> QPoint:
        """Pencerenin değil, içindeki görünür kürenin sol-üst köşesini döner.
        Konuşma balonu ve cevap kutusu, üstteki şapka boşluğuna göre değil
        küreye göre konumlanmalı."""
        return self.pos() + QPoint(0, HAT_HEADROOM)

    # ---- fare etkileşimi ----
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._paint_mode:
                self._painting = True
                self._paint_at(event.position())
                return
            if self.wander_step_timer.isActive():
                self.wander_step_timer.stop()
                self._moving = False
                self.update()
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self._dragged = False

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._paint_mode:
            if self._painting:
                self._paint_at(event.position())
            return
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._dragged = True

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._paint_mode:
            self._painting = False
            return
        if event.button() == Qt.MouseButton.LeftButton:
            was_drag = self._dragged
            self._drag_offset = None
            self._dragged = False
            if not was_drag:
                self.reply_box.open_at(self._ball_pos())

    # ---- konuşma mantığı ----
    def _schedule_next_idle_talk(self):
        delay = random.randint(IDLE_MIN_MS, IDLE_MAX_MS)
        self.talk_timer.start(delay)

    def _idle_talk(self):
        self._speak(user_triggered=False)
        self._schedule_next_idle_talk()

    def _set_talking(self, active: bool):
        self._talking = active
        self.update()

    def _speak(self, user_triggered: bool):
        prompt = (
            "Kullanıcı sana tıkladı, kısa ve sevimli bir şey söyle veya soru sor."
            if user_triggered
            else "Kendiliğinden, kısa ve sevimli bir yorum yap ya da soru sor."
        )

        def on_done(text):
            text = text or pick_canned_line()
            self.bubble.show_message(text, self._ball_pos())
            self._talk_mouth(text)

        self._run_async(lambda: ask_ai(prompt), on_done)

    def _generate_reply(self, user_text: str) -> str:
        for handler in (handle_server_command, handle_file_command, handle_web_command, handle_research_command):
            reply = handler(user_text)
            if reply is not None:
                return reply

        # Onay bekleyen (silme/yıkıcı) bir terminal komutu varsa önce ona bak
        if getattr(self, "_pending_terminal_cmd", None):
            cmd = self._pending_terminal_cmd
            self._pending_terminal_cmd = None
            if re.match(r"^(evet|onayl)", user_text.strip(), re.IGNORECASE):
                output = _run_shell_command(cmd)
                try:
                    append_note(f"[terminal] {cmd}\nÇıktı: {output[:500]}")
                except Exception:
                    pass
                reply = f"Çalıştırdım:\n\n{output}"[:1500]
            else:
                reply = "Tamam, o komutu çalıştırmadım."
            self._remember_turn(user_text, reply)
            return reply

        # Genel sohbette, Obsidian vault + bubble notlarından VE geçmiş
        # sohbetlerimizden ilgili parçaları bulup prompt'a ekliyoruz (AI
        # kotasını sadece bu arama için harcamıyor - vault_qa embedding
        # çağrısı hariç, geçmiş-sohbet araması tamamen yerel/ücretsiz).
        prompt = _build_prompt_with_context(user_text)

        text, pending_cmd = ask_ai_with_tools(prompt, history=self._chat_history)
        if pending_cmd:
            self._pending_terminal_cmd = pending_cmd
        if text:
            reply = _sanitize_reply(text)
            self._remember_turn(user_text, reply)
            return reply

        # tool-calling desteklenmiyor/başarısız oldu -> eski düz yönteme düş
        reply = _sanitize_reply(ask_ai(prompt) or "Şu an düşüncelerimi toparlayamadım, tekrar dener misin?")
        self._remember_turn(user_text, reply)
        return reply

    def _remember_turn(self, user_text: str, reply: str):
        """Kısa sohbet hafızası - 'evet'/'hayır' gibi bağlama muhtaç
        cevapların önceki mesaja atıfta bulunabilmesi için son birkaç turu
        saklar (RAG/context metniyle şişmesin diye ham kullanıcı metnini
        tutuyoruz, enjekte edilmiş prompt'u değil)."""
        self._chat_history.append({"role": "user", "content": user_text})
        self._chat_history.append({"role": "assistant", "content": reply})
        self._chat_history = self._chat_history[-8:]
        bubble_gecmis_kaydet(user_text, reply, kaynak="masaustu")

    def _handle_user_reply(self, user_text: str):
        def on_done(text):
            self.bubble.show_message(text, self._ball_pos())
            self._talk_mouth(text)

        self._run_async(lambda: self._generate_reply(user_text), on_done)

    def _talk_mouth(self, text: str):
        duration_ms = min(20_000, max(3_000, len(text) * 50))
        self._set_talking(True)
        QTimer.singleShot(duration_ms, lambda: self._set_talking(False))


ENV_PATH = os.path.expanduser("~/.config/masaustu-pet.env")


class SetupWizard(QWidget):
    """İlk açılışta (env dosyası yoksa/boşsa) API key'lerini kullanıcıdan
    isteyip ~/.config/masaustu-pet.env dosyasını otomatik oluşturan pencere."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bubble - İlk Kurulum")
        self.resize(480, 420)
        self.accepted = False

        from PyQt6.QtWidgets import QVBoxLayout, QLabel as _QLabel, QLineEdit, QPushButton, QFrame

        layout = QVBoxLayout(self)
        title = _QLabel("Bubble'a Hoş Geldin! 🎈")
        title.setFont(QFont("Sans", 14, QFont.Weight.Bold))
        layout.addWidget(title)
        info = _QLabel(
            "Bubble konuşabilmesi için bir yapay zeka servisine ihtiyaç duyuyor.\n"
            "Aşağıdakilerden en az birini doldurman yeterli (OpenRouter ücretsiz\n"
            "ve önerilir). Hiçbirini doldurmadan da devam edebilirsin, o zaman\n"
            "Bubble sadece hazır cümlelerle konuşur."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #555;")
        layout.addWidget(info)

        def _add_field(label_text, link_text, link_url, placeholder):
            box = QFrame()
            box.setStyleSheet("QFrame { background: #f5f5f5; border-radius: 8px; padding: 8px; }")
            v = QVBoxLayout(box)
            lbl = _QLabel(f"<b>{label_text}</b>")
            v.addWidget(lbl)
            link = _QLabel(f'<a href="{link_url}">{link_text}</a>')
            link.setOpenExternalLinks(True)
            v.addWidget(link)
            field = QLineEdit()
            field.setPlaceholderText(placeholder)
            field.setEchoMode(QLineEdit.EchoMode.Password)
            v.addWidget(field)
            layout.addWidget(box)
            return field

        self.openrouter_field = _add_field(
            "1) OpenRouter Key (ücretsiz, önerilir)",
            "Key almak için tıkla: openrouter.ai/keys",
            "https://openrouter.ai/keys",
            "sk-or-... (opsiyonel)",
        )
        self.deepseek_field = _add_field(
            "2) DeepSeek Key (opsiyonel, ücretsiz değil ama sınırsız)",
            "Key almak için tıkla: platform.deepseek.com/api_keys",
            "https://platform.deepseek.com/api_keys",
            "opsiyonel",
        )
        self.groq_field = _add_field(
            "3) Groq Key (opsiyonel, \"araştır\" komutu için)",
            "Key almak için tıkla: console.groq.com/keys",
            "https://console.groq.com/keys",
            "opsiyonel",
        )

        obsidian_info = _QLabel(
            "Obsidian notlarına erişmesini istersen doldur (istemiyorsan boş bırak):"
        )
        obsidian_info.setWordWrap(True)
        obsidian_info.setStyleSheet("color: #555; margin-top: 6px;")
        layout.addWidget(obsidian_info)

        def _add_plain_field(label_text, link_text, link_url, placeholder, password=False):
            box = QFrame()
            box.setStyleSheet("QFrame { background: #f5f5f5; border-radius: 8px; padding: 8px; }")
            v = QVBoxLayout(box)
            lbl = _QLabel(f"<b>{label_text}</b>")
            v.addWidget(lbl)
            if link_text:
                link = _QLabel(f'<a href="{link_url}">{link_text}</a>')
                link.setOpenExternalLinks(True)
                v.addWidget(link)
            field = QLineEdit()
            field.setPlaceholderText(placeholder)
            if password:
                field.setEchoMode(QLineEdit.EchoMode.Password)
            v.addWidget(field)
            layout.addWidget(box)
            return field

        self.vault_field = _add_plain_field(
            "4) Obsidian Vault Klasörü (opsiyonel)",
            "", "",
            r"örn: C:\Users\Sen\Belgeler\ObsidianVault",
        )
        self.gemini_field = _add_plain_field(
            "5) Gemini Key (opsiyonel, notlarda akıllı arama için)",
            "Key almak için tıkla: aistudio.google.com/apikey",
            "https://aistudio.google.com/apikey",
            "opsiyonel (yoksa basit kelime araması kullanılır)",
            password=True,
        )

        save_btn = QPushButton("Kaydet ve Bubble'ı Başlat")
        save_btn.setStyleSheet(
            "QPushButton { background: #4da3ff; color: white; border-radius: 8px; padding: 10px; font-weight: bold; }"
            "QPushButton:hover { background: #3a8ee0; }"
        )
        save_btn.clicked.connect(self._save)
        layout.addWidget(save_btn)

        skip_btn = QPushButton("Şimdilik atla (hazır cümlelerle devam et)")
        skip_btn.setStyleSheet("QPushButton { background: transparent; color: #888; }")
        skip_btn.clicked.connect(self._skip)
        layout.addWidget(skip_btn)

    def _save(self):
        os.makedirs(os.path.dirname(ENV_PATH), exist_ok=True)

        # mevcut .env'de zaten yazan satırları (örn. installer'ın koyduğu
        # BUBBLE_UPDATE_* değerlerini) SİLMEDEN koruyoruz, sadece kendi
        # alanlarımızı ekliyoruz/güncelliyoruz.
        existing = {}
        if os.path.exists(ENV_PATH):
            with open(ENV_PATH, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, _, v = line.partition("=")
                        existing[k.strip()] = v.strip()

        openrouter = self.openrouter_field.text().strip()
        deepseek = self.deepseek_field.text().strip()
        groq = self.groq_field.text().strip()
        vault = self.vault_field.text().strip()
        gemini = self.gemini_field.text().strip()

        if openrouter:
            existing["OPENROUTER_API_KEY"] = openrouter
        if deepseek:
            existing["AI_API_URL"] = "https://api.deepseek.com/chat/completions"
            existing["AI_API_KEY"] = deepseek
            existing["AI_MODEL"] = "deepseek-v4-flash"
        if groq:
            existing["RESEARCH_API_URL"] = "https://api.groq.com/openai/v1/chat/completions"
            existing["RESEARCH_API_KEY"] = groq
            existing["RESEARCH_MODEL"] = "llama-3.3-70b-versatile"
        if vault:
            existing["OBSIDIAN_VAULT_PATH"] = vault
        if gemini:
            existing["GEMINI_API_KEY"] = gemini

        with open(ENV_PATH, "w", encoding="utf-8") as f:
            for k, v in existing.items():
                f.write(f"{k}={v}\n")
        self.accepted = True
        self.close()

    def _skip(self):
        # Bir daha sorulmasın diye bir işaret satırı bırakıyoruz (mevcut
        # satırları, örn. installer'ın BUBBLE_UPDATE_* değerlerini, silmeden).
        os.makedirs(os.path.dirname(ENV_PATH), exist_ok=True)
        existing = ""
        if os.path.exists(ENV_PATH):
            with open(ENV_PATH, "r", encoding="utf-8") as f:
                existing = f.read()
        if "BUBBLE_SETUP_SKIPPED" not in existing:
            with open(ENV_PATH, "a", encoding="utf-8") as f:
                f.write("\nBUBBLE_SETUP_SKIPPED=1\n")
        self.accepted = True
        self.close()


def _needs_setup_wizard() -> bool:
    """Installer artik .env'i onceden (sadece BUBBLE_UPDATE_* satirlariyla)
    olusturabiliyor, o yuzden sadece dosyanin var olup olmadigina degil,
    icinde en az bir AI key'i olup olmadigina bakiyoruz."""
    if not os.path.exists(ENV_PATH):
        return True
    ai_keys = ("OPENROUTER_API_KEY", "AI_API_KEY", "RESEARCH_API_KEY")
    skip_marker = "BUBBLE_SETUP_SKIPPED"
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        content = f.read()
    if skip_marker in content:
        return False
    return not any(f"{k}=" in content and content.split(f"{k}=", 1)[1].split("\n", 1)[0].strip()
                   for k in ai_keys)


def main():
    _ensure_workspace()
    app = QApplication(sys.argv)

    if _needs_setup_wizard():
        app.setQuitOnLastWindowClosed(True)
        wizard = SetupWizard()
        wizard.show()
        app.exec()
        _load_env_file()
        _load_ai_config()

    app.setQuitOnLastWindowClosed(False)  # tray'den kapatana kadar açık kalsın

    if not AI_API_KEY:
        print(
            "[pet] AI_API_KEY / OPENROUTER_API_KEY ayarlanmamış, hazır cümlelerle çalışılacak.\n"
            "      export OPENROUTER_API_KEY=... ile API key ekleyebilirsin.",
            file=sys.stderr,
        )
    pet = PetWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

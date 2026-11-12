"""
vault_qa.py
Bubble (masaustu-pet) icin birlesik not arama modulu.

Iki kaynagi birlikte indeksler:
  1) Obsidian vault (~/Belgeler/Obsidian Notes/Notlar) - tum .md dosyalari
  2) Bubble'in kendi notlar.txt dosyasi (~/bubble-klasoru/notlar.txt)

Kullanim (masaustu_pet.py icinde):
    from vault_qa import get_context_for_query

    context = get_context_for_query(user_text)
    augmented = f"{context}\n\nKullanici: {user_text}" if context else user_text
    text = ask_ai(augmented)

Gemini API key'i once os.environ'dan (masaustu_pet.py zaten .env'i yukluyor),
o yoksa ~/.config/masaustu-pet.env dosyasindan okur.
"""

import os
import re
import json
import time
from pathlib import Path

import requests

# ---- AYARLAR ----------------------------------------------------------
# ONEMLI: masaustu_pet.py'deki append_note() de AYNI OBSIDIAN_VAULT_PATH
# degiskenini kullanir - notlar orayla yazilir, burasi oradan OKUR. Ikisi
# farkli yollara bakarsa (eskiden oldugu gibi sabit/hardcoded bir yol),
# not kaydedilir ama Bubble onu bir daha asla "goremez".
OBSIDIAN_VAULT = Path(
    os.environ.get("OBSIDIAN_VAULT_PATH", "").strip()
    or str(Path.home() / "bubble-klasoru" / "Obsidian Notlarım")
)
BUBBLE_NOTES_FILE = Path(os.path.expanduser("~/bubble-klasoru/notlar.txt"))

CACHE_DIR = Path.home() / ".cache" / "masaustu-pet"
CACHE_FILE = CACHE_DIR / "vault_index.json"
ENV_FILE = Path.home() / ".config" / "masaustu-pet.env"

EMBED_MODEL = "gemini-embedding-001"  # text-embedding-004, 14 Ocak 2026'da kaldırıldı
EMBED_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBED_MODEL}:embedContent"
EMBED_DIMS = 768  # 768/1536/3072 - 768 hız+depolama icin yeterli kalitede

CHUNK_MIN_CHARS = 200
CHUNK_MAX_CHARS = 1500
TOP_K_DEFAULT = 5
IGNORE_DIRS = {".obsidian", ".trash", ".git"}
EMBED_RATE_DELAY = 0.3  # her embedding cagrisi arasi bekleme (rate limit icin)


# ---- API KEY ------------------------------------------------------------
def _load_gemini_key():
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("GEMINI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


# ---- Kaynaklardan dokuman toplama --------------------------------------
_COPILOT_NOISE_MARKERS = ("copilot-conversation", "copilot-command-", "modelKey:")


def _is_copilot_noise(text: str) -> bool:
    """Copilot pluginin kendi ürettiği sohbet gecmisi / komut şablonu
    notlarını (gerçek not değil) eler."""
    head = text[:400]
    return any(marker in head for marker in _COPILOT_NOISE_MARKERS)


def _iter_documents():
    """(belge_id, baslik, tam_metin, mtime) uretir."""
    # 1) Obsidian vault - her .md dosyasi ayri belge
    if OBSIDIAN_VAULT.exists():
        for root, dirs, files in os.walk(OBSIDIAN_VAULT):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".")]
            for fname in files:
                if fname.endswith(".md"):
                    path = Path(root) / fname
                    try:
                        text = path.read_text(encoding="utf-8")
                    except Exception:
                        continue
                    if _is_copilot_noise(text):
                        continue
                    yield (f"obsidian::{path}", path.stem, text, path.stat().st_mtime)

    # 2) Bubble'in kendi notlar.txt dosyasi - tek belge olarak
    if BUBBLE_NOTES_FILE.exists():
        try:
            text = BUBBLE_NOTES_FILE.read_text(encoding="utf-8")
            yield ("bubble::notlar.txt", "Bubble Notlarım", text, BUBBLE_NOTES_FILE.stat().st_mtime)
        except Exception:
            pass


def _chunk_text(text):
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paras:
        return []
    chunks = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) < CHUNK_MAX_CHARS:
            buf = (buf + "\n\n" + p).strip()
        else:
            if len(buf) >= CHUNK_MIN_CHARS or not chunks:
                chunks.append(buf)
            else:
                chunks[-1] = (chunks[-1] + "\n\n" + buf).strip()
            buf = p
    if buf:
        chunks.append(buf)
    return chunks


def _embed(text, api_key, task_type="RETRIEVAL_DOCUMENT"):
    try:
        resp = requests.post(
            f"{EMBED_URL}?key={api_key}",
            json={
                "model": f"models/{EMBED_MODEL}",
                "content": {"parts": [{"text": text[:8000]}]},
                "taskType": task_type,
                "outputDimensionality": EMBED_DIMS,
            },
            timeout=20,
        )
        resp.raise_for_status()
        return resp.json()["embedding"]["values"]
    except Exception as e:
        print(f"[vault_qa] embedding hatasi: {e}")
        return None


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _load_cache():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(cache):
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


# ---- Indeksleme ---------------------------------------------------------
def build_index(force=False, verbose=True):
    api_key = _load_gemini_key()
    cache = {} if force else _load_cache()
    updated = 0
    seen_ids = set()

    for doc_id, title, text, mtime in _iter_documents():
        seen_ids.add(doc_id)
        cached_entry = cache.get(doc_id)
        needs_embed_retry = (
            api_key and cached_entry
            and cached_entry["chunks"]
            and all(c.get("embedding") is None for c in cached_entry["chunks"])
        )
        if not force and cached_entry and cached_entry.get("mtime") == mtime and not needs_embed_retry:
            continue

        chunks = _chunk_text(text)
        entry = {"mtime": mtime, "title": title, "chunks": []}
        for ch in chunks:
            vec = _embed(ch, api_key) if api_key else None
            entry["chunks"].append({"text": ch, "embedding": vec})
            if api_key:
                time.sleep(EMBED_RATE_DELAY)

        cache[doc_id] = entry
        updated += 1
        if verbose:
            print(f"[vault_qa] indekslendi: {title} ({len(chunks)} parça)")

    # silinmis/kaynaktan kalkmis belgeleri cache'ten temizle
    for stale_id in [k for k in cache if k not in seen_ids]:
        del cache[stale_id]
        updated += 1

    if updated:
        _save_cache(cache)
    if verbose:
        print(f"[vault_qa] {updated} belge güncellendi, {len(cache)} belge indekste.")
    return cache


# ---- Arama ----------------------------------------------------------------
_STOPWORDS = {
    "bir", "bu", "şu", "o", "ve", "ile", "de", "da", "mi", "mı", "mu", "mü",
    "ben", "sen", "biz", "siz", "onlar", "için", "gibi", "ne", "ki", "ama",
    "çok", "daha", "en", "var", "yok", "diye", "kadar", "sana", "beni",
    "seni", "bana", "senin", "benim", "olan", "olarak", "şey", "nasıl",
}


def _keyword_search(query, cache, top_k):
    q_words = {w for w in re.findall(r"\w+", query.lower()) if w not in _STOPWORDS and len(w) > 2}
    if not q_words:
        return []
    scored = []
    for entry in cache.values():
        for ch in entry["chunks"]:
            text_words = set(re.findall(r"\w+", ch["text"].lower()))
            overlap = len(q_words & text_words)
            # en az 2 anlamli kelime VE sorgunun yarisindan fazlasi eslessin -
            # tek kelime rastlantisal eslesmesi (orn. sadece "özellik") artik
            # alakasiz notlari tetiklemesin.
            if overlap >= 2 and overlap >= len(q_words) * 0.5:
                scored.append((overlap, entry["title"], ch["text"]))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]


def _semantic_search(query, cache, top_k, api_key):
    """None: embedding cagrisi basarisiz oldu (fallback denenebilir).
    []: cagri basarili ama indekste embedding'li hic parca yok."""
    q_vec = _embed(query, api_key, task_type="RETRIEVAL_QUERY")
    if not q_vec:
        return None
    scored = []
    for entry in cache.values():
        for ch in entry["chunks"]:
            if not ch.get("embedding"):
                continue
            sim = _cosine(q_vec, ch["embedding"])
            scored.append((sim, entry["title"], ch["text"]))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]


def get_context_for_query(query, top_k=TOP_K_DEFAULT, auto_index=True):
    """AI'ya gonderilecek prompt'a eklenebilecek, ilgili not parcalarini
    iceren hazir bir metin (string) doner. Alakali bir sey yoksa "" doner."""
    if auto_index:
        build_index(verbose=False)

    cache = _load_cache()
    if not cache:
        return ""

    api_key = _load_gemini_key()
    used_semantic = False
    results = None
    if api_key:
        results = _semantic_search(query, cache, top_k, api_key)
        if results is not None:
            used_semantic = True
            # semantik arama gercekten calisti - dusuk alakali sonuclari ele.
            # Bos donerse (hicbir sey 0.6 uzerinde degilse) BUNU KABUL ET,
            # gevsek keyword aramasina DUSME (aksi halde alakasiz notlar
            # sizar - önceki hata tam buydu).
            results = [r for r in results if r[0] > 0.6]

    if not used_semantic:
        # embedding hic denenemedi (key yok / cagri patladi) - son care
        # olarak siki anahtar-kelime aramasi dene.
        results = _keyword_search(query, cache, top_k)

    if not results:
        return ""

    parts = ["[İlgili notlarım]"]
    for _, title, text in results:
        snippet = text[:500]
        parts.append(f"### {title}\n{snippet}")
    return "\n\n".join(parts)


if __name__ == "__main__":
    import sys
    print("İndeksleniyor...")
    build_index()
    if len(sys.argv) > 1:
        q = " ".join(sys.argv[1:])
        print("\n--- SONUÇ ---\n")
        print(get_context_for_query(q, auto_index=False))

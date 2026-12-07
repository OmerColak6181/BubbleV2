"""
arayuz/sosyal_gorsel.py

Paylaşım görseli üretici (4a/4b): çok sayfalı (kaydırmalı) paylaşım. Her sayfa rastgele iki stilden biri:
beyaz tahta kartı ya da büyük Bubble'lı renkli poster. Tamamen çevrimdışı, Pillow ile çizer;
Bubble maskotu (turuncu jöle gövde + iki eğik kapsül göz) sağ altta durur.
Çıktı: <bubble>/sosyal/resimler/<id>/1.jpg, 2.jpg ...  (1080x1350, JPEG, Instagram 4:5)
(sayfa bilgisi olmayan eski taslaklar tek kart: resimler/<id>.jpg)

Font: <bubble>/sosyal/fontlar/Caveat.ttf (el yazısı, OFL lisanslı). Yoksa DejaVu'ya düşer.
Gereken: pip install pillow
"""

import html
import io
import json
import math
import os
import random
import re
import shutil
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

BOYUT = (1080, 1350)
KOK = Path(__file__).resolve().parent.parent / "sosyal"
FONT_YOLLARI = [
    KOK / "fontlar" / "Caveat.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
]
RESIM_DIZINI = KOK / "resimler"

MUREKKEP = [(24, 38, 84), (196, 48, 48), (22, 118, 70), (34, 92, 190)]   # lacivert, kırmızı, yeşil, mavi
ETIKETLER = {
    "tarih": ("TARİHTEN", (196, 48, 48)),
    "bilgi": ("BİLGİ", (34, 92, 190)),
    "guncel_olay": ("GÜNDEM", (34, 92, 190)),
    "guncelleme": ("YENİ", (22, 118, 70)),
    "yetenek": ("YETENEK", (22, 118, 70)),
    "resim_oylamasi": ("PUANLA", (196, 48, 48)),
    "diger": ("BUBBLE", (24, 38, 84)),
}


def _font(boyut: int):
    for yol in FONT_YOLLARI:
        if yol.is_file():
            try:
                f = ImageFont.truetype(str(yol), boyut)
                try:
                    f.set_variation_by_axes([700])   # Caveat değişken font: kalın
                except Exception:
                    pass
                return f
            except Exception:
                continue
    return ImageFont.load_default()


def _sar(cizim, metin: str, font, maks_gen: int) -> list:
    satirlar, simdiki = [], ""
    for kelime in metin.split():
        deneme = (simdiki + " " + kelime).strip()
        if cizim.textlength(deneme, font=font) <= maks_gen or not simdiki:
            simdiki = deneme
        else:
            satirlar.append(simdiki)
            simdiki = kelime
    if simdiki:
        satirlar.append(simdiki)
    return satirlar


def _maddeler(g: dict) -> list:
    """LLM 'tahta' maddelerini verdiyse onları, yoksa yazıdan kısa cümleler çıkarır."""
    m = [str(x).strip() for x in (g.get("tahta") or []) if str(x).strip()]
    if m:
        return m[:5]
    cumleler = re.split(r"(?<=[.!?])\s+", g.get("metin", ""))
    return [" ".join(c.split()[:8]).rstrip(".,;:") for c in cumleler if len(c.split()) >= 3][:4]


MASKOT_PNG = KOK / "bubble.png"        # bubble_static.svg'den üretilmiş gerçek Bubble (şeffaf PNG)


def _bubble(boy: int) -> Image.Image:
    """Gerçek Bubble PNG'si (sosyal/bubble.png). Dosya yoksa eski çizime düşer."""
    if MASKOT_PNG.is_file():
        try:
            return Image.open(MASKOT_PNG).convert("RGBA").resize((boy, boy), Image.LANCZOS)
        except Exception:
            pass
    return _bubble_cizim(boy)


def _bubble_cizim(boy: int) -> Image.Image:
    """Yedek: turuncu jöle gövde + iki eğik kapsül göz (RGBA, şeffaf)."""
    s = 4
    n = boy * s
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # gölge
    d.ellipse([n * 0.10, n * 0.86, n * 0.90, n * 0.98], fill=(0, 0, 0, 40))
    # gövde: dıştan içe açılan turuncu (ışık sol üstte)
    cx, cy, r = n * 0.5, n * 0.47, n * 0.43
    adim = 36
    for i in range(adim):
        t = i / (adim - 1)
        yar = r * (1 - t * 0.78)
        ox, oy = -t * r * 0.22, -t * r * 0.26
        renk = (int(236 + 19 * t), int(104 + 82 * t), int(24 + 40 * t), 255)
        d.ellipse([cx + ox - yar, cy + oy - yar, cx + ox + yar, cy + oy + yar], fill=renk)
    # gözler: eğik kapsüller
    for yon, ex in ((-1, 0.37), (1, 0.63)):
        kw, kh = int(n * 0.085), int(n * 0.2)
        kap = Image.new("RGBA", (kw, kh), (0, 0, 0, 0))
        ImageDraw.Draw(kap).rounded_rectangle([0, 0, kw - 1, kh - 1], radius=kw // 2, fill=(42, 24, 18, 255))
        kap = kap.rotate(yon * -14, expand=True, resample=Image.BICUBIC)
        img.alpha_composite(kap, (int(n * ex - kap.width / 2), int(n * 0.40 - kap.height / 2)))
    return img.resize((boy, boy), Image.LANCZOS)


def _sayfa_no_yaz(d, sn, st, renk) -> None:
    if sn and st and st > 1:
        f = _font(50)
        yazi = f"{sn}/{st}"
        d.text((BOYUT[0] - 80 - d.textlength(yazi, font=f), 77), yazi, font=f, fill=renk)


def kart_olustur(g: dict, hedef: Path = None) -> Path:
    gen, yuk = BOYUT
    rnd = random.Random(g.get("id", "bubble"))
    img = Image.new("RGB", BOYUT, (205, 208, 212))          # alüminyum çerçeve
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([28, 28, gen - 28, yuk - 150], radius=26, fill=(250, 250, 246), outline=(160, 164, 170), width=6)
    # tahtada silik iz çizgileri
    for _ in range(14):
        x, y = rnd.randint(60, gen - 260), rnd.randint(60, yuk - 220)
        d.line([x, y, x + rnd.randint(80, 240), y + rnd.randint(-12, 12)], fill=(240, 240, 235), width=rnd.randint(8, 18))
    # kalem rafı
    d.rounded_rectangle([60, yuk - 140, gen - 60, yuk - 70], radius=18, fill=(176, 180, 186))
    for i, renk in enumerate(MUREKKEP):
        x = 140 + i * 150
        d.rounded_rectangle([x, yuk - 124, x + 110, yuk - 98], radius=12, fill=renk)
        d.rounded_rectangle([x + 84, yuk - 124, x + 110, yuk - 98], radius=12, fill=(235, 235, 235))

    # etiket (çok sayfalı paylaşımda yalnız 1. sayfada) + sağ üstte sayfa numarası
    sn, st = g.get("sayfa_no"), g.get("sayfa_toplam")
    if not sn or sn == 1:
        ad, renk = ETIKETLER.get(g.get("tur", "diger"), ETIKETLER["diger"])
        f_e = _font(46)
        w = d.textlength(ad, font=f_e)
        d.rounded_rectangle([80, 80, 80 + w + 50, 150], radius=35, outline=renk, width=6)
        d.text((105, 77), ad, font=f_e, fill=renk)
    _sayfa_no_yaz(d, sn, st, MUREKKEP[0])

    # başlık (sığana kadar küçülür)
    baslik = (g.get("baslik") or g.get("konu") or "Bubble").strip()
    mx = gen - 180
    foto = g.get("foto")                     # varsa başlığın altına BÜYÜK fotoğraf konur
    for bs in ((84, 74, 66, 58) if foto else (104, 92, 80, 70, 62)):
        f_b = _font(bs)
        satirlar = _sar(d, baslik, f_b, mx)
        if len(satirlar) <= 2:
            break
    y = 190
    for s in satirlar:
        d.text((90, y), s, font=f_b, fill=MUREKKEP[0])
        y += int(bs * 1.0)
    # dalgalı alt çizgi
    y += 10
    pts = [(90 + x, y + 9 * math.sin(x / 26.0)) for x in range(0, gen - 300, 6)]
    d.line(pts, fill=MUREKKEP[1], width=7)
    y += 60

    if foto:
        try:
            fh = 320
            f_im = _foto_ac(foto, (gen - 180, fh))
            maske = Image.new("L", f_im.size, 0)
            ImageDraw.Draw(maske).rounded_rectangle([0, 0, f_im.width - 1, f_im.height - 1], radius=22, fill=255)
            d.rounded_rectangle([82, y - 8, gen - 82, y + fh + 8], radius=26, fill=(255, 255, 255), outline=(160, 164, 170), width=3)
            img.paste(f_im, (90, y), maske)
            y += fh + 36
        except Exception:
            pass

    # maddeler
    maddeler = _maddeler(g)
    f_m = _font(56)
    alan_alt = yuk - (290 if foto else 350)
    for i, m in enumerate(maddeler):
        satirlar = _sar(d, m, f_m, gen - 300)
        gerekli = len(satirlar) * 58 + 22
        if y + gerekli > alan_alt:
            break
        renk = MUREKKEP[(i + 1) % len(MUREKKEP)]
        d.ellipse([96, y + 18, 122, y + 44], fill=renk)
        for s in satirlar:
            d.text((150, y), s, font=f_m, fill=MUREKKEP[0] if i % 2 == 0 else renk)
            y += 58
        y += 22

    # maskot + imza
    if foto:                                  # fotoğraflı sayfada küçük Bubble: yazıyla çakışmasın
        mas = _bubble(190)
        img.paste(mas, (gen - 250, yuk - 340), mas)
    else:
        mas = _bubble(220)
        img.paste(mas, (gen - 300, yuk - 370), mas)
    d.text((100, yuk - 250), "— Bubble", font=_font(60), fill=MUREKKEP[0])

    RESIM_DIZINI.mkdir(parents=True, exist_ok=True)
    hedef = Path(hedef) if hedef else RESIM_DIZINI / f"{g.get('id', 'taslak')}.jpg"
    img.save(hedef, "JPEG", quality=92)
    return hedef


POSTER_RENKLERI = [
    ((24, 52, 120), (70, 134, 224)),    # mavi
    ((16, 92, 80), (72, 184, 142)),     # yeşil-turkuaz
    ((86, 40, 120), (176, 106, 206)),   # mor
    ((150, 48, 60), (244, 136, 92)),    # kızıl-turuncu
]


def poster_olustur(g: dict, hedef: Path = None) -> Path:
    """Renkli geçişli arka plan, üstte büyük başlık, beyaz yazı panelleri, altta BÜYÜK Bubble."""
    gen, yuk = BOYUT
    rnd = random.Random(str(g.get("id", "bubble")) + "p")
    ust, alt = rnd.choice(POSTER_RENKLERI)
    img = Image.new("RGB", BOYUT, ust)
    d = ImageDraw.Draw(img)
    for y in range(yuk):
        t = y / (yuk - 1)
        d.line([(0, y), (gen, y)], fill=tuple(int(ust[i] + (alt[i] - ust[i]) * t) for i in range(3)))

    kat = Image.new("RGBA", BOYUT, (0, 0, 0, 0))     # yumuşak daireler + yazı panelleri
    kd = ImageDraw.Draw(kat)
    for _ in range(9):
        r = rnd.randint(70, 210)
        x, y = rnd.randint(-40, gen), rnd.randint(-40, yuk)
        kd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(18, 40)))

    baslik = (g.get("baslik") or g.get("konu") or "Bubble").strip()
    mx = gen - 180
    for bs in (104, 92, 80, 70, 62):
        f_b = _font(bs)
        bsatir = _sar(d, baslik, f_b, mx)
        if len(bsatir) <= 2:
            break
    y = 190
    bas_y = y
    y += len(bsatir) * int(bs * 1.0) + 40

    f_m = _font(52)
    alan_alt = yuk - 400
    paneller = []
    for m in _maddeler(g):
        satirlar = _sar(d, m, f_m, gen - 160 - 90)
        h = len(satirlar) * 56 + 40
        if y + h > alan_alt:
            break
        paneller.append((y, h, satirlar))
        kd.rounded_rectangle([80, y, gen - 80, y + h], radius=30, fill=(255, 255, 255, 236))
        y += h + 24

    img = Image.alpha_composite(img.convert("RGBA"), kat).convert("RGB")
    d = ImageDraw.Draw(img)
    sn, st = g.get("sayfa_no"), g.get("sayfa_toplam")
    if not sn or sn == 1:
        ad, _ = ETIKETLER.get(g.get("tur", "diger"), ETIKETLER["diger"])
        f_e = _font(46)
        w = d.textlength(ad, font=f_e)
        d.rounded_rectangle([80, 80, 80 + w + 50, 150], radius=35, outline=(255, 255, 255), width=6)
        d.text((105, 77), ad, font=f_e, fill=(255, 255, 255))
    _sayfa_no_yaz(d, sn, st, (255, 255, 255))
    yy = bas_y
    for s_ in bsatir:
        d.text((90, yy), s_, font=f_b, fill=(255, 255, 255))
        yy += int(bs * 1.0)
    for i, (py, ph, satirlar) in enumerate(paneller):
        d.ellipse([112, py + 30, 140, py + 58], fill=alt if i % 2 == 0 else ust)
        ty = py + 22
        for s_ in satirlar:
            d.text((160, ty), s_, font=f_m, fill=MUREKKEP[0])
            ty += 56

    mas = _bubble(400)
    img.paste(mas, (gen - 470, yuk - 420), mas)
    d.text((100, yuk - 190), "— Bubble", font=_font(64), fill=(255, 255, 255))

    RESIM_DIZINI.mkdir(parents=True, exist_ok=True)
    hedef = Path(hedef) if hedef else RESIM_DIZINI / f"{g.get('id', 'taslak')}.jpg"
    img.save(hedef, "JPEG", quality=92)
    return hedef


KULLANICI_AJANI = "BubbleDesktopAssistant/1.0 (kisisel masaustu asistani; Wikimedia Commons API)"
# yalnız serbest lisanslar: kamu malı, CC0, CC BY, CC BY-SA (NC/ND yok)
IZINLI_LISANS = re.compile(r"^(public domain|pd[- ]|cc0|cc by(-sa)?( \d|$))", re.I)


def _getir(url: str, zaman: int = 12) -> bytes:
    istek = urllib.request.Request(url, headers={"User-Agent": KULLANICI_AJANI})
    with urllib.request.urlopen(istek, timeout=zaman) as r:
        return r.read()


_DURAK = {"the", "of", "and", "in", "a", "an", "on", "for", "with", "to", "view", "photo", "picture", "image", "old", "new"}


def _kok(k: str) -> str:
    return k[:5] if len(k) > 5 else k


def _alakali_mi(arama: str, baslik: str) -> bool:
    """Dosya adı aramanın anahtar kelimelerinden en az birini (kök eşleşmesiyle) içermeli; yoksa dinozor çıkar."""
    kel = [_kok(k) for k in re.findall(r"[a-z]{3,}", arama.lower()) if k not in _DURAK]
    if not kel:
        return True
    b = re.sub(r"[^a-z]+", " ", baslik.lower())
    return any(k in b for k in kel)


def foto_bul(arama: str, hedef: Path, rnd: random.Random, haric=()):
    """Wikimedia Commons'tan serbest lisanslı, büyük bir fotoğraf indirir. (dosya yolu, kaynak satırı, dosya başlığı) döner.
    'haric': bu başlıklar seçilmez (resmi yenilerken aynısı gelmesin).
    Uygun resim yoksa ValueError, ağ sorunuysa başka hata fırlatır."""
    hedef = Path(hedef)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    sorgu = urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{arama} filetype:bitmap", "gsrlimit": 20, "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1400,
        "iiextmetadatafilter": "LicenseShortName|Artist",
    })
    veri = json.loads(_getir("https://commons.wikimedia.org/w/api.php?" + sorgu).decode("utf-8"))
    sayfalar = sorted(((veri.get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 999))
    adaylar = []
    for p in sayfalar:
        bilgi = (p.get("imageinfo") or [{}])[0]
        meta = bilgi.get("extmetadata") or {}
        lisans = str((meta.get("LicenseShortName") or {}).get("value", "")).strip()
        if bilgi.get("mime") not in ("image/jpeg", "image/png") or not IZINLI_LISANS.search(lisans):
            continue
        if not _alakali_mi(arama, str(p.get("title", ""))) or str(p.get("title", "")) in haric:
            continue
        if bilgi.get("width", 0) < 1000 or bilgi.get("height", 0) < 700 or not bilgi.get("thumburl"):
            continue
        adaylar.append((bilgi, lisans, meta, str(p.get("title", ""))))
    if not adaylar:
        raise ValueError("uygun telifsiz resim bulunamadı")
    bilgi, lisans, meta, baslik = rnd.choice(adaylar[:5])
    Image.open(io.BytesIO(_getir(bilgi["thumburl"], 30))).convert("RGB").save(hedef, "JPEG", quality=90)
    sanatci = re.sub(r"<[^>]+>", "", html.unescape(str((meta.get("Artist") or {}).get("value", "")))).strip()[:60]
    return hedef, f"Resim: {sanatci or 'bilinmiyor'}, {lisans}, Wikimedia Commons", baslik


def foto_bul_yedekli(arama: str, hedef: Path, rnd: random.Random, ek: str = "", haric=()):
    """Önce tam ifade, olmazsa son iki kelime, olmazsa sayfa/paylaşım konusu. Hiçbiri tutmazsa ValueError."""
    kel = arama.split()
    denemeler = [arama]
    if len(kel) > 2:
        denemeler.append(" ".join(kel[-2:]))
    if ek and ek.lower() not in [d.lower() for d in denemeler]:
        denemeler.append(ek)
    for d in denemeler:
        try:
            return foto_bul(d, hedef, rnd, haric)
        except ValueError:
            continue
    raise ValueError("uygun telifsiz resim bulunamadı")


def _foto_ac(yol, boyut):
    return ImageOps.fit(ImageOps.exif_transpose(Image.open(yol)).convert("RGB"), boyut, Image.LANCZOS)


def _golgeli(d, xy, yazi, font, renk=(255, 255, 255)):
    d.text((xy[0] + 3, xy[1] + 3), yazi, font=font, fill=(0, 0, 0))
    d.text(xy, yazi, font=font, fill=renk)


def foto_olustur(g: dict, hedef: Path = None) -> Path:
    """Tam sayfa fotoğraf (1080x1350), altta koyu geçiş üzerine başlık + en fazla 2 madde, köşede küçük Bubble."""
    gen, yuk = BOYUT
    img = _foto_ac(g["foto"], BOYUT).convert("RGBA")
    kat = Image.new("RGBA", BOYUT, (0, 0, 0, 0))
    kd = ImageDraw.Draw(kat)
    bas = yuk - 950
    for y in range(bas, yuk):
        kd.line([(0, y), (gen, y)], fill=(8, 12, 28, int(225 * ((y - bas) / (yuk - bas)) ** 1.3)))
    for y in range(260):
        kd.line([(0, y), (gen, y)], fill=(8, 12, 28, int(130 * (1 - y / 260))))
    img = Image.alpha_composite(img, kat).convert("RGB")
    d = ImageDraw.Draw(img)
    sn, st = g.get("sayfa_no"), g.get("sayfa_toplam")
    if not sn or sn == 1:
        ad, _ = ETIKETLER.get(g.get("tur", "diger"), ETIKETLER["diger"])
        f_e = _font(46)
        w = d.textlength(ad, font=f_e)
        d.rounded_rectangle([80, 80, 80 + w + 50, 150], radius=35, outline=(255, 255, 255), width=6)
        _golgeli(d, (105, 77), ad, f_e)
    _sayfa_no_yaz(d, sn, st, (255, 255, 255))

    baslik = (g.get("baslik") or g.get("konu") or "Bubble").strip()
    mx = gen - 180
    for bs in (104, 92, 80, 70):
        f_b = _font(bs)
        bsatir = _sar(d, baslik, f_b, mx)
        if len(bsatir) <= 2:
            break
    f_m = _font(48)
    maddeler = [_sar(d, m, f_m, mx - 50) for m in _maddeler(g)[:3]]

    def yukseklik(ms):
        return len(bsatir) * bs + 24 + sum(len(x) * 52 + 14 for x in ms)

    while maddeler and yukseklik(maddeler) > 640:
        maddeler.pop()
    y = yuk - 270 - yukseklik(maddeler)
    for s_ in bsatir:
        _golgeli(d, (90, y), s_, f_b)
        y += bs
    y += 24
    for ms in maddeler:
        d.ellipse([92, y + 16, 116, y + 40], fill=(255, 190, 80))
        for s_ in ms:
            _golgeli(d, (140, y), s_, f_m)
            y += 52
        y += 14
    mas = _bubble(210)
    img.paste(mas, (gen - 260, yuk - 250), mas)

    RESIM_DIZINI.mkdir(parents=True, exist_ok=True)
    hedef = Path(hedef) if hedef else RESIM_DIZINI / f"{g.get('id', 'taslak')}.jpg"
    img.save(hedef, "JPEG", quality=92)
    return hedef


def sayfalari_olustur(g: dict, kaynaklar: list = None) -> list:
    """Paylaşımın bütün sayfalarını çizer. Sayfanın 'resim' arama ifadesi varsa Wikimedia Commons'tan serbest lisanslı
    büyük fotoğraf indirir (kaynak satırı 'kaynaklar' listesine eklenir) ve sayfa fotoğraflı stillerden birini alır
    (tam sayfa fotoğraf / tahtada büyük fotoğraf); yoksa beyaz tahta ya da poster. Stil rastgele, aynı stil üst üste
    en fazla 2 kez. BUBBLE_SOSYAL_FOTO=0 fotoğrafı kapatır. Sayfa bilgisi yoksa eski tek kart. Dosya yollarını döner."""
    sayfalar = [x for x in (g.get("sayfalar") or []) if x.get("baslik") or x.get("maddeler")]
    if not sayfalar:
        return [kart_olustur(g)]
    gid = str(g.get("id", "taslak"))
    dizin = RESIM_DIZINI / gid
    dizin.mkdir(parents=True, exist_ok=True)
    for eski in dizin.glob("*.jpg"):      # yenilemede artakalan eski sayfaları temizle
        eski.unlink()
    shutil.rmtree(dizin / "kaynak", ignore_errors=True)
    rnd = random.Random()                  # her çizimde farklı karışım
    foto_acik = os.environ.get("BUBBLE_SOSYAL_FOTO", "1") != "0"
    stiller, yollar, n = [], [], len(sayfalar)
    for i, sy in enumerate(sayfalar, 1):
        foto = None
        if foto_acik and (sy.get("resim") or sy.get("baslik")):
            try:
                foto, kredi, _ = foto_bul_yedekli(sy.get("resim") or sy.get("baslik", ""), dizin / "kaynak" / f"{i}.jpg", rnd, g.get("konu", ""))
                if kaynaklar is not None:
                    kaynaklar.append(kredi)
            except ValueError:
                foto = None                # bu aramada uygun resim yok, sayfa fotoğrafsız çizilir
            except Exception:
                foto, foto_acik = None, False   # ağ sorunu: kalan sayfalarda deneme
        secenek = ("foto", "tahtafoto") if foto else ("tahta", "poster")
        stil = rnd.choice(secenek)
        if len(stiller) >= 2 and stiller[-1] == stiller[-2] == stil:
            stil = secenek[1] if stil == secenek[0] else secenek[0]
        stiller.append(stil)
        sg = {"id": f"{gid}-{i}", "tur": g.get("tur", "diger"),
              "baslik": sy.get("baslik") or g.get("baslik") or "Bubble",
              "tahta": sy.get("maddeler") or [], "sayfa_no": i, "sayfa_toplam": n, "foto": foto}
        hedef = dizin / f"{i}.jpg"
        {"tahta": kart_olustur, "tahtafoto": kart_olustur, "poster": poster_olustur, "foto": foto_olustur}[stil](sg, hedef)
        yollar.append(hedef)
    return yollar


def tek_sayfa_olustur(g: dict, sy: dict, i: int, n: int, dizin, rnd=None, onceki=(), foto_ara: bool = True,
                      yenile: bool = False) -> Path:
    """Tek sayfayı çizer (beraber yapma önizlemesi için). 'sy' sayfa sözlüğüdür ve yerinde güncellenir:
    foto, foto_baslik, kredi, stil. kullanici_foto doluysa o kullanılır; foto_ara=False ise mevcut foto korunur
    (yazı düzenlemesinde resim yeniden aranmasın); yenile=True aynı resim gelmesin. Çıktı: <dizin>/<i>.jpg"""
    rnd = rnd or random.Random()
    dizin = Path(dizin)
    dizin.mkdir(parents=True, exist_ok=True)
    foto = None
    kul = sy.get("kullanici_foto")
    eski_baslik = sy.get("foto_baslik", "")
    if kul and Path(kul).is_file():
        foto, sy["kredi"], sy["foto_baslik"] = kul, "", "kullanici"
    elif foto_ara:
        sy["kredi"], sy["foto_baslik"] = "", ""
        if os.environ.get("BUBBLE_SOSYAL_FOTO", "1") != "0" and (sy.get("resim") or sy.get("baslik")):
            haric = {eski_baslik} if yenile and eski_baslik else set()
            try:
                foto, sy["kredi"], sy["foto_baslik"] = foto_bul_yedekli(
                    sy.get("resim") or sy.get("baslik", ""), dizin / "kaynak" / f"{i}.jpg", rnd, g.get("konu", ""), haric)
            except ValueError:
                foto = None
            except Exception:
                foto = None
    elif sy.get("foto") and Path(sy["foto"]).is_file():
        foto = sy["foto"]
    sy["foto"] = str(foto) if foto else ""
    secenek = ("foto", "tahtafoto") if foto else ("tahta", "poster")
    stil = rnd.choice(secenek)
    onceki = list(onceki)
    if len(onceki) >= 2 and onceki[-1] == onceki[-2] == stil:
        stil = secenek[1] if stil == secenek[0] else secenek[0]
    sy["stil"] = stil
    sg = {"id": f"{g.get('id', 'taslak')}-{i}", "tur": g.get("tur", "diger"),
          "baslik": sy.get("baslik") or g.get("baslik") or "Bubble",
          "tahta": sy.get("maddeler") or [], "sayfa_no": i, "sayfa_toplam": n, "foto": foto}
    hedef = dizin / f"{i}.jpg"
    {"tahta": kart_olustur, "tahtafoto": kart_olustur, "poster": poster_olustur, "foto": foto_olustur}[stil](sg, hedef)
    return hedef

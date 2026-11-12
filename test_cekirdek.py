"""
test_cekirdek.py

Amaç: NVIDIA planlayıcı henüz bağlanmadan, çekirdeğin (Registry + Executor +
Baglam) ve GERÇEK yeteneklerin (dosya, arastirma) senin makinende doğru
çalıştığını doğrulamak.

LLM'e gitmiyoruz - planı burada sen menüden seçiyorsun, ama arkasında
çalışan kod tamamen gerçek: workspace okuma/yazma, Obsidian'a not düşme,
web araştırma vs. hepsi gerçek.

Çalıştırma (proje kökünde, "bubble" klasörünün içinde):
    python3 test_cekirdek.py
"""

import logging
import os

from cekirdek.baglam import BaglamYoneticisi
from cekirdek.yetenek_kayit import YetenekKayit
from cekirdek.planlayici import Planlayici
from cekirdek.niyet_analiz import NiyetAnalizci
from cekirdek.yurutucu import Yurutucu
from cekirdek.llm_istemcisi import NvidiaLLMIstemcisi

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("test_cekirdek")

ENV_PATH = os.path.expanduser("~/.config/masaustu-pet.env")


def env_dosyasini_yukle():
    if not os.path.exists(ENV_PATH):
        logger.warning(".env dosyası bulunamadı: %s (arastirma/planlayıcı AI adımları çalışmayabilir)", ENV_PATH)
        return
    yuklenen = 0
    with open(ENV_PATH, encoding="utf-8") as f:
        for satir in f:
            satir = satir.strip()
            if satir and not satir.startswith("#") and "=" in satir:
                anahtar, _, deger = satir.partition("=")
                os.environ[anahtar.strip()] = deger.strip()
                yuklenen += 1
    logger.info("%s içinden %d ortam değişkeni yüklendi", ENV_PATH, yuklenen)


def cekirdegi_kur():
    yetenek_kayit = YetenekKayit(yetenekler_klasoru="yetenekler")
    yetenek_kayit.tara_ve_yukle()
    yetenek_kayit.otomatik_baslatlari_calistir()

    baglam = BaglamYoneticisi()
    planlayici = Planlayici(llm_istemcisi=NvidiaLLMIstemcisi())
    niyet_analizci = NiyetAnalizci(yetenek_kayit, planlayici)
    yurutucu = Yurutucu(yetenek_kayit, baglam)

    return yetenek_kayit, niyet_analizci, yurutucu, baglam


def katalogu_yazdir(yetenek_kayit):
    print("\n=== YÜKLENEN YETENEKLER ===")
    for isim, kayit in yetenek_kayit.kayitli.items():
        durum = "aktif" if kayit["durum"] == "aktif" and kayit["ornek"].aktif_mi() else "PASİF"
        print(f"\n[{isim}] ({durum})")
        for aksiyon in kayit["manifest"]["aksiyonlar"]:
            params = ", ".join(aksiyon["parametreler"].keys()) or "-"
            riskli = " ⚠️ RİSKLİ (onay ister)" if aksiyon.get("riskli") else ""
            print(f"  - {aksiyon['ad']}({params}){riskli}")

    print("\n=== FAST-PATH TABLOSU (LLM'e gitmeden çalışır) ===")
    for kalip, hedef in yetenek_kayit.hizli_tablo.items():
        print(f"  '{kalip}' -> {hedef['yetenek']}.{hedef['aksiyon']}")


def tek_adim_calistir(yurutucu, yetenek, aksiyon, param):
    plan = [{"adim_id": 1, "yetenek": yetenek, "aksiyon": aksiyon, "param": param, "riskli": False}]
    sonuc = yurutucu.plani_calistir(plan)
    print("\n--- SONUÇ ---")
    print(sonuc)


def interaktif_menu(yetenek_kayit, niyet_analizci, yurutucu, baglam):
    ORNEKLER = {
        "1": ("dosya", "listele", {}),
        "2": ("dosya", "oku", None),       # None -> kullanıcıdan dosya adı istenir
        "3": ("dosya", "yaz", None),       # None -> kullanıcıdan dosya adı + içerik istenir
        "4": ("dosya", "not_ekle", None),  # None -> kullanıcıdan metin istenir
        "5": ("dosya", "vault_ara", None), # None -> kullanıcıdan sorgu istenir
        "6": ("dosya", "vault_yenile", {}),
        "7": ("arastirma", "arastir", None),
        "8": ("arastirma", "ozetle", None),
        "9": ("dosya", "sil", None),       # riskli - onay akışını test eder
        "10": ("sistem", "kabuk_komutu", None),   # dinamik riskli - içeriğe göre
        "11": ("sistem", "klasor_listele", None),
    }

    while True:
        print("\n" + "=" * 50)
        print("1) dosya.listele        2) dosya.oku <dosya>")
        print("3) dosya.yaz            4) dosya.not_ekle <metin>")
        print("5) dosya.vault_ara      6) dosya.vault_yenile")
        print("7) arastirma.arastir    8) arastirma.ozetle <url>")
        print("9) dosya.sil <dosya>  (riskli - onay soracak)")
        print("10) sistem.kabuk_komutu <komut>  (yıkıcıysa onay soracak)")
        print("11) sistem.klasor_listele <desktop/downloads/documents/pictures/music/videos>")
        print("s) SERBEST METİN - gerçek NVIDIA planlayıcıya doğal dille bir şey söyle")
        print("k) yetenek kataloğunu göster   q) çıkış")
        secim = input("\nSeçim: ").strip().lower()

        if secim == "q":
            break
        if secim == "k":
            katalogu_yazdir(yetenek_kayit)
            continue
        if secim == "s":
            mesaj = input("Bubble'a ne söylemek istersin: ").strip()
            baglam.mesaj_ekle("kullanici", mesaj)
            print("\n[Planlayıcıya gönderiliyor, birkaç saniye sürebilir...]")
            plan = niyet_analizci.plan_olustur(mesaj, baglam.son_mesajlar())
            if not plan:
                print("Plan üretilemedi (LLM hatası ya da geçersiz JSON döndürdü - yukarıdaki loga bak).")
                continue
            print(f"\nÜRETİLEN PLAN: {plan}")
            sonuc = yurutucu.plani_calistir(plan)
            baglam.mesaj_ekle("asistan", str(sonuc))
            print(f"\n--- SONUÇ ---\n{sonuc}")
            continue
        if secim not in ORNEKLER:
            print("Geçersiz seçim.")
            continue

        yetenek, aksiyon, sabit_param = ORNEKLER[secim]

        if sabit_param is not None:
            param = sabit_param
        elif aksiyon == "oku":
            param = {"dosya": input("Dosya adı: ").strip()}
        elif aksiyon == "yaz":
            param = {"dosya": input("Dosya adı: ").strip(), "icerik": input("İçerik: ")}
        elif aksiyon == "not_ekle":
            param = {"icerik": input("Not metni: ")}
        elif aksiyon == "vault_ara":
            param = {"sorgu": input("Arama sorgusu: ").strip()}
        elif aksiyon == "arastir":
            param = {"konu": input("Araştırılacak konu: ").strip()}
        elif aksiyon == "ozetle":
            param = {"url": input("Özetlenecek URL: ").strip()}
        elif aksiyon == "sil":
            param = {"dosya": input("Silinecek dosya adı: ").strip()}
        elif aksiyon == "kabuk_komutu":
            param = {"komut": input("Çalıştırılacak komut: ").strip()}
        elif aksiyon == "klasor_listele":
            param = {"klasor": input("Klasör (desktop/downloads/documents/pictures/music/videos): ").strip()}
        else:
            param = {}

        if secim in ("9", "10"):
            print("\n[NOT] Bu adım riskli olabilir. gui yeteneği henüz bağlı olmadığı için")
            print("      riskli çıkarsa onay isteği otomatik reddedilecek (güvenlik doğru çalışıyor demektir).")

        tek_adim_calistir(yurutucu, yetenek, aksiyon, param)


if __name__ == "__main__":
    print("Bubble çekirdeği kuruluyor...\n")
    env_dosyasini_yukle()
    yetenek_kayit, niyet_analizci, yurutucu, baglam = cekirdegi_kur()

    if not yetenek_kayit.kayitli:
        print("HİÇBİR YETENEK YÜKLENEMEDİ. 'yetenekler/' klasörünün doğru yerde")
        print("olduğundan ve script'i proje kökünden çalıştırdığından emin ol.")
    else:
        katalogu_yazdir(yetenek_kayit)
        interaktif_menu(yetenek_kayit, niyet_analizci, yurutucu, baglam)

    print("\nÇıkılıyor.")

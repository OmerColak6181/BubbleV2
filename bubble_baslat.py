"""
bubble_baslat.py

Bubble'ın GUI giriş noktası. Küçük Bubble ekranda sabit durur; Ctrl+Space
ile sesli komut dinlenir (bkz. arayuz/sesli_komut.py, tepsi menüsünden
"Komut Ekle…"); Alt+Space
ile ayrı bir process olarak bubble_hologram.py (pygame, tam ekran, 3D
holografik arayüz) başlatılır/öne getirilir. Küçük Bubble'a tıklamak
artık hologramı AÇMIYOR - sadece kendi maskot reaksiyonunu (pop/giggle/
poke, bkz. arayuz/kucuk_bubble.py) oynatıyor.

Ayrıca whatsapp-bubble/index.js'nin kendine gönderilen mesajları
yönlendirdiği /api/chat endpoint'i burada, gerçek çekirdeğe bağlı
olarak çalışır (bkz. arayuz/whatsapp_koprusu.py) - kendine WhatsApp'tan
yazdığın her mesaj artık gerçek Bubble'a gidiyor, cevap da WhatsApp'tan
geri geliyor.

Hem hologram hem WhatsApp köprüsü PaylasimliYurutucu adlı TEK bir
paylaşılan worker slotunu kullanıyor - ikisi aynı anda çalışıp
paylaşımlı BaglamYoneticisi'ni bozamaz (bkz. arayuz/paylasimli_yurutucu.py).

Çalıştırma (proje kökünde, "bubble" klasörünün içinde):
    python3 bubble_baslat.py
"""

import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

# Wayland'da pencereyi koddan taşımak (move) çalışmaz, fareyle sürükleme ve
# klonların gezinmesi bozulur. XWayland (xcb) ile çalışır. Gerekirse:
#   sudo apt install libxcb-cursor0
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
os.chdir(Path(__file__).resolve().parent)

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication
QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QBrush, QAction
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu

from cekirdek import ayarlar
from cekirdek.baglam import BaglamYoneticisi
from cekirdek.hafiza import Hafiza
from cekirdek.yetenek_kayit import YetenekKayit
from cekirdek.planlayici import Planlayici
from cekirdek.niyet_analiz import NiyetAnalizci
from cekirdek.yurutucu import Yurutucu
from cekirdek.llm_istemcisi import NvidiaLLMIstemcisi

from arayuz.kucuk_bubble import KucukBubble
from arayuz.kisayol import GlobalKisayolDinleyici
from arayuz import el_sallama
from arayuz.paylasimli_yurutucu import PaylasimliYurutucu
from arayuz.hologram_sunucu import HologramSunucu
from arayuz.whatsapp_koprusu import SohbetKoprusu, sunucuyu_baslat as whatsapp_sunucusunu_baslat
from guvenlik.izleyici import YuzIzleyici
from arayuz.ekran_gozlemci import EkranGozlemci
from arayuz.mail_izleyici import MailIzleyici
from arayuz.not_yoneticisi import NotYoneticisi
from arayuz.postit import PostItYoneticisi
from arayuz.mail_notu import MailNotCikarici
from arayuz.arka_plan import ArkaPlanYoneticisi
from arayuz.sesli_komut import SesliKomut
from arayuz.yazi_ses import YaziSes
from arayuz.sohbet_penceresi import SohbetPenceresi, MiniSohbet
from arayuz.maskot_etkilesim import MaskotEtkilesim
from arayuz import tema as tema_modulu
from cekirdek.ses import Ses

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bubble_baslat")

ENV_PATH = os.path.expanduser("~/.config/masaustu-pet.env")
HOLOGRAM_DOSYASI = str(Path(__file__).resolve().parent / "bubble_hologram.py")
WHATSAPP_KOPRU_PORTU = int(os.environ.get("WHATSAPP_KOPRU_PORTU", "8768"))


def env_dosyasini_yukle() -> None:
    if not os.path.exists(ENV_PATH):
        logger.warning(".env dosyası bulunamadı: %s", ENV_PATH)
        return
    with open(ENV_PATH, encoding="utf-8") as f:
        for satir in f:
            satir = satir.strip()
            if satir and not satir.startswith("#") and "=" in satir:
                anahtar, _, deger = satir.partition("=")
                os.environ[anahtar.strip()] = deger.strip()


def cekirdegi_kur():
    yetenek_kayit = YetenekKayit(yetenekler_klasoru="yetenekler")
    yetenek_kayit.tara_ve_yukle()
    yetenek_kayit.otomatik_baslatlari_calistir()

    baglam = BaglamYoneticisi()
    planlayici = Planlayici(llm_istemcisi=NvidiaLLMIstemcisi())
    niyet_analizci = NiyetAnalizci(yetenek_kayit, planlayici)
    yurutucu = Yurutucu(yetenek_kayit, baglam)

    return yetenek_kayit, niyet_analizci, yurutucu, baglam


class SesKoprusu(QObject):
    """Ses iş parçacığından gelen 'konuşuyor' bilgisini Qt ana iş parçacığına taşır."""
    durum = pyqtSignal(bool)


SES_KAPALI_DOSYASI = Path(os.path.expanduser("~/.config/bubble-ses-kapali"))


class HologramBaslatici:
    def __init__(self, dosya_yolu: str):
        self.dosya_yolu = dosya_yolu
        self._surec = None

    def ac(self) -> None:
        if self._surec is not None and self._surec.poll() is None:
            return
        self._surec = subprocess.Popen([sys.executable, self.dosya_yolu])


def _tepsi_ikonu_olustur() -> QIcon:
    """Gerçek bir ikon dosyası yoksa basit, mor tonlu bir Bubble ikonu çizer.
    Elinde eski monolitin ikon dosyası (.png/.svg) varsa onu
    arayuz/tepsi_ikonu.png olarak koy - burası önce onu arar."""
    ozel_yol = Path(__file__).resolve().parent / "arayuz" / "tepsi_ikonu.png"
    if ozel_yol.exists():
        return QIcon(str(ozel_yol))

    boyut = 64
    piksel = QPixmap(boyut, boyut)
    piksel.fill(Qt.GlobalColor.transparent)
    ressam = QPainter(piksel)
    ressam.setRenderHint(QPainter.RenderHint.Antialiasing)
    ressam.setBrush(QBrush(QColor("#9333ea")))
    ressam.setPen(Qt.PenStyle.NoPen)
    ressam.drawEllipse(4, 4, boyut - 8, boyut - 8)
    ressam.setBrush(QBrush(QColor(255, 255, 255, 235)))
    ressam.drawEllipse(int(boyut * 0.30), int(boyut * 0.26), int(boyut * 0.16), int(boyut * 0.16))
    ressam.drawEllipse(int(boyut * 0.56), int(boyut * 0.26), int(boyut * 0.16), int(boyut * 0.16))
    ressam.end()
    return QIcon(piksel)


def _yeniden_baslat() -> None:
    logger.info("Bubble yeniden başlatılıyor...")
    python = sys.executable
    os.execv(python, [python] + sys.argv)


def tepsi_ikonunu_kur(app: QApplication, kucuk: KucukBubble, hologram: "HologramBaslatici",
                       yuz_izleyici: YuzIzleyici, sesli: SesliKomut) -> QSystemTrayIcon:
    tepsi = QSystemTrayIcon(_tepsi_ikonu_olustur(), app)
    tepsi.setToolTip("Bubble")

    menu = QMenu()

    ac_eylemi = QAction("Aç", menu)
    ac_eylemi.triggered.connect(lambda: (kucuk.show(), kucuk.raise_(), kucuk.activateWindow()))
    menu.addAction(ac_eylemi)

    menu.addSeparator()

    komut_ekle_eylemi = QAction("Komut Ekle…", menu)
    komut_ekle_eylemi.triggered.connect(sesli.komut_ekle_penceresi)
    menu.addAction(komut_ekle_eylemi)

    komutlar_eylemi = QAction("Komutlar…", menu)
    komutlar_eylemi.triggered.connect(sesli.yonetici_penceresi)
    menu.addAction(komutlar_eylemi)

    menu.addSeparator()

    surekli_eylemi = QAction('Sürekli Dinle ("Bubble" de)', menu)
    surekli_eylemi.setCheckable(True)
    surekli_eylemi.setChecked(sesli.surekli_aktif_mi())

    def _surekli_toggle(acik: bool) -> None:
        gercek = sesli.surekli_ayarla(acik)
        if gercek != acik:  # örn. "Bubble" kaydı yapılmadıysa açılamaz
            surekli_eylemi.blockSignals(True)
            surekli_eylemi.setChecked(gercek)
            surekli_eylemi.blockSignals(False)

    surekli_eylemi.toggled.connect(_surekli_toggle)
    menu.addAction(surekli_eylemi)

    uyandirma_eylemi = QAction('"Bubble" Kelimesini Kaydet…', menu)
    uyandirma_eylemi.triggered.connect(sesli.uyandirma_penceresi)
    menu.addAction(uyandirma_eylemi)

    menu.addSeparator()

    izleme_eylemi = QAction("", menu)
    yuz_etkin = yuz_izleyici.etkin_mi()

    def _izleme_etiketini_guncelle() -> None:
        izleme_eylemi.setText(
            "Yüz İzlemeyi Kapat" if yuz_izleyici.izleme_aktif_mi() else "Yüz İzlemeyi Aç"
        )

    def _izleme_toggle() -> None:
        if yuz_izleyici.izleme_aktif_mi():
            # Kapatmadan önce bizim protokol/kod kilit ekranından onay iste.
            yuz_izleyici.izlemeyi_kapat_onayla(basarili_cb=_izleme_etiketini_guncelle)
        else:
            yuz_izleyici.izlemeyi_ac()
            _izleme_etiketini_guncelle()

    _izleme_etiketini_guncelle()
    izleme_eylemi.triggered.connect(_izleme_toggle)
    if yuz_etkin:  # yüz kilidi kapalıysa menüde hiç görünmesin
        menu.addAction(izleme_eylemi)
        menu.addSeparator()

    yeniden_baslat_eylemi = QAction("Yeniden Başlat", menu)
    yeniden_baslat_eylemi.triggered.connect(_yeniden_baslat)
    menu.addAction(yeniden_baslat_eylemi)

    menu.addSeparator()

    kapat_eylemi = QAction("Kapat", menu)
    kapat_eylemi.triggered.connect(app.quit)
    menu.addAction(kapat_eylemi)

    tepsi.setContextMenu(menu)

    def _tiklandi(neden):
        if neden == QSystemTrayIcon.ActivationReason.Trigger:
            if kucuk.isVisible():
                kucuk.hide()
            else:
                kucuk.show()
                kucuk.raise_()
                kucuk.activateWindow()

    tepsi.activated.connect(_tiklandi)
    tepsi.show()
    return tepsi


def main() -> None:
    print("Bubble çekirdeği kuruluyor...\n")
    env_dosyasini_yukle()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # Yeni kullanıcı: ad / API anahtarı sorulur (kişisel veri koda gömülü değil).
    if ayarlar.ilk_kurulum_gerekli():
        from arayuz import ilk_kurulum
        if not ilk_kurulum.calistir():
            return

    yetenek_kayit, niyet_analizci, yurutucu, baglam = cekirdegi_kur()

    if not yetenek_kayit.kayitli:
        print("HİÇBİR YETENEK YÜKLENEMEDİ. 'yetenekler/' klasörünün doğru yerde")
        print("olduğundan ve script'i proje kökünden çalıştırdığından emin ol.")
        return

    gui_yetenegi = yetenek_kayit.yetenegi_getir("gui")
    if gui_yetenegi is None:
        logger.error(
            "yetenekler/gui/yetenek.py bulunamadı ya da yüklenemedi - "
            "riskli adımlar için onay isteği otomatik reddedilecek."
        )

    kucuk = KucukBubble()

    # Kalıcı hafıza: konuşma günlüğü + anılar. Sohbet ve hafıza yetenekleri buna bağlanır.
    hafiza = Hafiza()
    paylasimli = PaylasimliYurutucu(niyet_analizci, yurutucu, baglam, hafiza=hafiza)
    for yetenek_adi in ("sohbet", "hafiza"):
        hafizali = yetenek_kayit.yetenegi_getir(yetenek_adi)
        if hafizali is not None and hasattr(hafizali, "hafiza_baglan"):
            hafizali.hafiza_baglan(hafiza)

    sunucu = HologramSunucu(paylasimli, kucuk_bubble=kucuk)
    if gui_yetenegi is not None:
        gui_yetenegi.koprusu_baglan(sunucu.onay_koprusu)

    yorumlayici_yetenegi = yetenek_kayit.yetenegi_getir("yorumlayici")
    if yorumlayici_yetenegi is not None:
        # Silme / çok dosya taşıma onayları da aynı köprüden (hologram) sorulur.
        yorumlayici_yetenegi.koprusu_baglan(sunucu.onay_koprusu)

    whatsapp_koprusu = SohbetKoprusu(paylasimli, kucuk_bubble=kucuk)
    whatsapp_sunucusunu_baslat(whatsapp_koprusu, port=WHATSAPP_KOPRU_PORTU)
    print(f"WhatsApp köprüsü hazır: http://127.0.0.1:{WHATSAPP_KOPRU_PORTU}/api/chat")
    print(f"  (index.js'deki BUBBLE_CHAT_URL'i bu adrese çevirmen lazım - aşağıya bak)\n")

    yuz_izleyici = YuzIzleyici()
    guvenlik_yetenegi = yetenek_kayit.yetenegi_getir("guvenlik")
    if guvenlik_yetenegi is not None:
        guvenlik_yetenegi.izleyici_baglan(yuz_izleyici)

    # Ekran gözlemi şimdilik KAPALI (çalışmıyor, NVIDIA modeli kullanımdan kalktı).
    # Açmak için ~/.config/masaustu-pet.env içine BUBBLE_GOZLEM=1 yaz.
    if os.environ.get("BUBBLE_GOZLEM", "0") == "1":
        gozlemci = EkranGozlemci(sunucu)
        gozlem_yetenegi = yetenek_kayit.yetenegi_getir("gozlem")
        if gozlem_yetenegi is not None:
            gozlem_yetenegi.gozlemci_baglan(gozlemci)

    notlar = NotYoneticisi(sunucu, kucuk_bubble=kucuk)
    notlar_yetenegi = yetenek_kayit.yetenegi_getir("notlar")
    if notlar_yetenegi is not None:
        notlar_yetenegi.yonetici_baglan(notlar)

    # Instagram paylaşım kuyruğu: sadece sahibe açık (BUBBLE_SOSYAL=1 yoksa hiç bağlanmaz)
    sosyal_oturum = None
    if os.environ.get("BUBBLE_SOSYAL", "0") == "1":
        sosyal_yetenegi = yetenek_kayit.yetenegi_getir("sosyal")
        if sosyal_yetenegi is not None:
            from arayuz.sosyal_yonetici import SosyalYonetici
            from arayuz.sosyal_oturum import SosyalOturum
            sosyal_yonetici = SosyalYonetici()
            sosyal_yetenegi.yonetici_baglan(sosyal_yonetici)
            # "beraber yapma" modu: sohbetten gelen mesajları paylaşım oturumu açıkken kendisi cevaplar
            sosyal_oturum = SosyalOturum(sosyal_yonetici)
            paylasimli.mod_kancalari.append(sosyal_oturum.kanca)

    # Sorun çözücü: hata resmi/sorun -> aşamalı araştırma (arka planda, sohbetten "bu hatayı çözelim" ile)
    from arayuz.sorun_yonetici import SorunYonetici
    sorun_yonetici = SorunYonetici(yetenek_kayit.yetenegi_getir("arastirma"))
    paylasimli.mod_kancalari.append(sorun_yonetici.kanca)

    postit = PostItYoneticisi()
    ders_yetenegi = yetenek_kayit.yetenegi_getir("ders_notlari")
    if ders_yetenegi is not None:
        ders_yetenegi.postit_baglan(postit)

    mail_izleyici = MailIzleyici(sunucu)
    mail_izleyici.not_kancasi_baglan(MailNotCikarici(notlar, postit, hologram=sunucu))
    mail_yetenegi = yetenek_kayit.yetenegi_getir("mail")
    if mail_yetenegi is not None:
        mail_yetenegi.izleyici_baglan(mail_izleyici)
    if yuz_izleyici.etkin_mi() and not yuz_izleyici.kayitli_mi():
        print("Yüz kilidi aktif ama henüz yüzün kaydedilmemiş - sohbette")
        print("'yüzümü kaydet' yazarak kaydedebilirsin.\n")

    # İlk kurulumdan sonra yüzü otomatik kaydet (başarısız olursa bir sonraki açılışta tekrar dener).
    if (yuz_izleyici.etkin_mi() and ayarlar.oku("yuz_kaydi_bekliyor")
            and not yuz_izleyici.kayitli_mi()):
        def _ilk_yuz_kaydi() -> None:
            print("Yüzünü kaydediyorum, kameraya bak...")
            try:
                sonuc = yuz_izleyici.yuzumu_kaydet()
            except Exception as hata:
                sonuc = {"basarili": False, "hata": str(hata)}
            if sonuc.get("basarili"):
                ayarlar.yaz(yuz_kaydi_bekliyor=False)
                print("Yüzün kaydedildi.")
            else:
                print(f"Yüz kaydı olmadı ({sonuc.get('hata', '?')}). Sohbette 'yüzümü kaydet' yaz.")

        from PyQt6.QtCore import QTimer
        QTimer.singleShot(3000, lambda: threading.Thread(target=_ilk_yuz_kaydi, daemon=True).start())

    hologram = HologramBaslatici(HOLOGRAM_DOSYASI)
    kucuk.show()

    # --- TEST: güncellemenin geldiğini doğrulamak için tek seferlik duyuru ---
    if not ayarlar.oku("premium_duyuru_goruldu"):
        from PyQt6.QtCore import QTimer as _QT
        from PyQt6.QtWidgets import QMessageBox as _MB

        def _premium_duyuru() -> None:
            kutu = _MB()
            kutu.setWindowTitle("Bubble Premium")
            kutu.setText("🎉 Tebrikler!\n\nÖmür boyu Bubble Premium kazandınız.")
            kutu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            kutu.finished.connect(lambda *_: ayarlar.yaz(premium_duyuru_goruldu=True))
            app._premium_kutu = kutu  # referansı tut (silinmesin)
            kutu.show()

        _QT.singleShot(3000, _premium_duyuru)

    sesli = SesliKomut(kucuk_bubble=kucuk)

    # Yeni: Claude tarzı sohbet penceresi (+ tema/pet rengi ayarları)
    sohbet = SohbetPenceresi(paylasimli)

    # Yeni: konuşmayı yazıya çevirip normal mesaj gibi işler (Super+Space).
    surekli = getattr(sesli, "_surekli", None)  # eski sürekli dinleyici mikrofonu bıraksın
    yazi_ses = YaziSes(
        paylasimli, kucuk_bubble=kucuk,
        engel_var_mi=lambda: bool(getattr(sesli, "_dinliyor", False) or getattr(sesli, "_dialog_acik", False)),
        kayit_oncesi=(lambda: (surekli.duraklat(), surekli.akis_kapali_bekle(0.5))) if surekli else None,
        kayit_sonrasi=(lambda: surekli.devam()) if surekli else None,
    )

    tepsi = tepsi_ikonunu_kur(app, kucuk, hologram, yuz_izleyici, sesli)
    sesli.tepsi_baglan(tepsi)
    yazi_ses.tepsi_baglan(tepsi)
    if sosyal_oturum is not None:
        sosyal_oturum.tepsi_baglan(tepsi)
    sorun_yonetici.tepsi_baglan(tepsi)
    sorun_yonetici.acilista_kontrol()
    sohbet.ses_baglan(yazi_ses)

    # Tepsi menüsünün en başına "Sohbeti Aç"
    tepsi_menusu = tepsi.contextMenu()
    sohbet_eylemi = QAction("Sohbeti Aç", tepsi_menusu)
    sohbet_eylemi.triggered.connect(lambda: sohbet.goster())
    tepsi_menusu.insertAction(tepsi_menusu.actions()[0], sohbet_eylemi)

    # Sesli cevap (edge-tts): konuşurken maskotun ağzı oynar, tepsiden açılıp kapanır.
    ses_koprusu = SesKoprusu()
    ses_koprusu.durum.connect(kucuk.set_konusuyor)
    ses = Ses(konusuyor_degisti=ses_koprusu.durum.emit)
    ses.aktif = not SES_KAPALI_DOSYASI.exists()
    app.aboutToQuit.connect(ses.sustur)
    paylasimli.ses = ses  # hologram, WhatsApp ve sohbet penceresi cevapları buradan sesli okunur
    yuz_izleyici.ses_baglan(ses)  # yüz kilidi sorularını Bubble sesli sorar

    ses_eylemi = QAction("Sesli Cevap", tepsi_menusu)
    ses_eylemi.setCheckable(True)
    ses_eylemi.setChecked(ses.aktif)

    def _ses_toggle(acik: bool) -> None:
        ses.aktif = acik
        if acik:
            SES_KAPALI_DOSYASI.unlink(missing_ok=True)
        else:
            ses.sustur()
            SES_KAPALI_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
            SES_KAPALI_DOSYASI.touch()

    ses_eylemi.toggled.connect(_ses_toggle)
    tepsi_menusu.insertAction(tepsi_menusu.actions()[1], ses_eylemi)

    ses_dene_eylemi = QAction("Sesi Dene", tepsi_menusu)
    ses_dene_eylemi.triggered.connect(lambda: ses.konus("Merhaba, ben Bubble. Beni duyabiliyor musun?"))
    tepsi_menusu.insertAction(tepsi_menusu.actions()[2], ses_dene_eylemi)

    def _gorevler_goster() -> None:
        d = paylasimli.durum()
        metin = (f"Çalışıyor: {d['calisan_mesaj'][:80]}  |  Sırada: {d['bekleyen']}"
                 if d["calisiyor"] else "Şu an çalışan görev yok.")
        tepsi.showMessage("Bubble", metin, QSystemTrayIcon.MessageIcon.Information, 4000)

    # Pet sağ tık menüsü + tema: pet rengi sohbet penceresindeki seçime uyar
    kucuk.menu_baglan(
        sohbet_ac=lambda: sohbet.goster(),
        hologram_ac=hologram.ac,
        mikrofon=yazi_ses.dinlemeyi_baslat,
        gorevler=_gorevler_goster,
        ayarlar_ac=lambda: sohbet.goster(True),
        maskot_ayarlari=lambda: sohbet.goster("maskot"),
    )

    # Küçük Bubble'ın gözleri + tekerlek: sol göz tek tık = mini sohbet, çift tık = büyük sohbet,
    # sağ göz = ayarlardaki komut, üstünde tekerlek = ses/parlaklık (bkz. arayuz/maskot_etkilesim.py)
    maskot_etkilesim = MaskotEtkilesim(
        kucuk, sohbet, lambda: MiniSohbet(paylasimli, yazi_ses, ana=sohbet))
    sohbet.tema_degisti.connect(lambda: kucuk.renk_uygula(tema_modulu.pet_rengi()))
    kucuk.renk_uygula(tema_modulu.pet_rengi())
    notlar.tepsi_baglan(tepsi)

    arka_plan = ArkaPlanYoneticisi(yetenek_kayit, tepsi)
    arka_plan.kaydet("mail_izleme", "Mail izleme (periyodik tarama)",
                     ac=mail_izleyici.ana_ac, kapat=mail_izleyici.ana_kapat)
    arka_plan.kaydet("mail_notu", "Maillerden otomatik not çıkar")
    arka_plan.menuye_ekle(tepsi_menusu)

    kisayol = GlobalKisayolDinleyici()
    kisayol.tetiklendi.connect(hologram.ac)
    kisayol.ses_tetiklendi.connect(sesli.dinlemeyi_baslat)
    kisayol.yazi_tetiklendi.connect(yazi_ses.dinlemeyi_baslat)
    el_sallama.kur(kucuk, kisayol)
    kisayol.baslat()

    print("Bubble hazır. Alt+Space ile hologramı aç, Windows+Space ile konuş (yazıya çevrilir), "
          "Ctrl+Space ile eski kayıtlı sesli komutları kullan.\n")

    try:
        sys.exit(app.exec())
    finally:
        kisayol.durdur()


if __name__ == "__main__":
    main()

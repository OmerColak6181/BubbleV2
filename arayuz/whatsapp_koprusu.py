"""
arayuz/whatsapp_koprusu.py

whatsapp-bubble/index.js, kendine gönderdiğin mesajları eskiden
bubble_server.py'nin /api/chat'ine POST ediyordu ({message} ->
{reply}). Bu köprü AYNI sözleşmeyi (POST /api/chat) YENİ çekirdeğe
bağlıyor - index.js'nin kod mantığına dokunmadan, sadece
BUBBLE_CHAT_URL'in işaret ettiği portu bu köprünün dinlediği porta
(varsayılan 8768) çevirmen yeterli (hologram zaten 8765'i kullanıyor,
aynı porta iki farklı protokol koyamayız).

index.js ayrı bir Node process, kendi thread modeliyle (Node'un event
loop'u) çalışıyor - burada onun isteğini karşılayan taraf da Python'ın
kendi http.server'ı, KENDİ ayrı thread'inde. Ama gerçek işi (niyet_analiz
-> yurutucu) HER ZAMAN paylaşılan PaylasimliYurutucu üzerinden, ana Qt
thread'ine kuyruklanarak yapılıyor - hologramla aynı sırayı
paylaşıyor (çekirdek meşgulse istek sıraya alınır), ikisi aynı anda paylaşımlı BaglamYoneticisi'ni bozamaz.

Riskli bir adım bu yoldan (WhatsApp) gelirse onay hologram penceresinde
sorulur (bkz. hologram_sunucu.py'deki not) - WhatsApp'tan onay isteme
henüz eklenmedi.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PyQt6.QtCore import QObject, pyqtSignal


class SohbetKoprusu(QObject):
    """Foreign thread (http.server) -> ana Qt thread köprüsü. istek_geldi
    sinyali Qt tarafından otomatik olarak ana thread'e kuyruklanır -
    OnayKoprusu'ndaki ile birebir aynı mekanizma."""

    istek_geldi = pyqtSignal(str, object)

    def __init__(self, paylasimli_yurutucu, kucuk_bubble=None):
        super().__init__()
        self.paylasimli = paylasimli_yurutucu
        self._kucuk_bubble = kucuk_bubble
        self.istek_geldi.connect(self._istegi_isle)

    def mesaj_gonder_ve_bekle(self, mesaj: str, zaman_asimi: float = 70.0) -> str:
        """http.server thread'inden çağrılır - cevap gelene kadar bekler
        (senkron); ThreadingHTTPServer zaten istek başına ayrı thread
        açtığı için bu bloklama diğer istekleri etkilemez."""
        olay = threading.Event()
        kutu = {"cevap": None}
        self.istek_geldi.emit(mesaj, (olay, kutu))
        tamamlandi = olay.wait(timeout=zaman_asimi)
        if not tamamlandi:
            return "Bubble şu an yoğun, cevap zaman aşımına uğradı (isteğin sırada ya da hâlâ işleniyor)."
        return kutu["cevap"] or "(boş cevap)"

    def _istegi_isle(self, mesaj: str, olay_ve_kutu) -> None:
        olay, kutu = olay_ve_kutu

        def yanit_hazir(metin):
            kutu["cevap"] = metin
            olay.set()

        def hata_olustu(hata):
            kutu["cevap"] = f"⚠ {hata}"
            olay.set()

        def bitti():
            # sırada başka istek varsa Bubble "konuşuyor" kalsın
            self._konusuyor_ayarla(not self.paylasimli.bos_mu())

        self._konusuyor_ayarla(True)
        kabul = self.paylasimli.mesaj_baslat(mesaj, yanit_hazir, hata_olustu, bitti)
        if not kabul:
            self._konusuyor_ayarla(not self.paylasimli.bos_mu())
            kutu["cevap"] = "Bubble çok yoğun, bekleyen çok istek var. Biraz sonra tekrar dene."
            olay.set()

    def _konusuyor_ayarla(self, deger: bool) -> None:
        if self._kucuk_bubble is not None:
            self._kucuk_bubble.set_konusuyor(deger)


class _IstekHandler(BaseHTTPRequestHandler):
    koprusu: SohbetKoprusu = None  # sunucuyu_baslat() içinde atanır

    def do_POST(self):
        if self.path != "/api/chat":
            self.send_response(404)
            self.end_headers()
            return

        uzunluk = int(self.headers.get("Content-Length", 0))
        ham = self.rfile.read(uzunluk)
        try:
            veri = json.loads(ham.decode("utf-8"))
        except json.JSONDecodeError:
            veri = {}
        mesaj = (veri.get("message") or "").strip()

        if not mesaj:
            cevap = {"reply": "Boş mesaj aldım."}
        else:
            metin = self.koprusu.mesaj_gonder_ve_bekle(mesaj)
            cevap = {"reply": metin}

        govde = json.dumps(cevap, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def log_message(self, format, *args):
        pass  # http.server'ın varsayılan stderr loglarını sustur


def sunucuyu_baslat(koprusu: SohbetKoprusu, host: str = "127.0.0.1", port: int = 8768) -> ThreadingHTTPServer:
    """Her isteğe ayrı thread açan basit bir HTTP sunucusu - Qt event
    loop'unu hiç bloklamaz, index.js'nin beklediği /api/chat
    sözleşmesini ({message} -> {reply}) birebir karşılar."""
    _IstekHandler.koprusu = koprusu
    sunucu = ThreadingHTTPServer((host, port), _IstekHandler)
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    return sunucu

"""Tek başına deneme: 5 sn sonra yokluk modu başlar, fareyi oynatır.
Gerçek fareyi/klavyeyi oynatınca durur ve rapor verir."""
import os, signal, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt6.QtCore import QCoreApplication, QTimer
from yokluk.surucu import Surucu
from yokluk.ekran import EkranKilidiEngel
from yokluk.katmankopru import KatmanKopru
from yokluk.durum import YoklukModu, fareGezintisi, klonOyunu, terminalGosterisi, yazmaGosterisi, cizimGosterisi

signal.signal(signal.SIGINT, signal.SIG_DFL)
app = QCoreApplication(sys.argv)
suruc = Surucu()


def bitir(mesaj):
    print(mesaj, flush=True)
    os._exit(0)


y = YoklukModu(suruc, EkranKilidiEngel(), rapor=bitir, katman=KatmanKopru())
if not y.izleyici._cihaz:
    print("Girdi cihazı açılamadı: input grubu izni yok (kur.sh sonrası oturumu yeniden aç).")
    sys.exit(1)
y.aktiviteEkle("fare gezintisi", lambda dur: fareGezintisi(suruc, dur))
y.aktiviteEkle("klon oyunu", lambda dur: klonOyunu(suruc, dur, y._yaz), 3)
y.aktiviteEkle("terminal gösterisi", lambda dur: terminalGosterisi(suruc, dur, y), 3)
y.aktiviteEkle("yazma gösterisi", lambda dur: yazmaGosterisi(suruc, dur, y), 3)
y.aktiviteEkle("resim çizme", lambda dur: cizimGosterisi(suruc, dur, y), 3)
print("5 sn sonra başlıyor. Fareye/klavyeye dokunma, sonra dokunup durdur.")
QTimer.singleShot(5000, lambda: print("Başladı." if y.baslat("deneme") else "Başlamadı."))
app.exec()

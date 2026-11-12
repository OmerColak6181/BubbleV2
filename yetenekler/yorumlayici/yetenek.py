"""
yetenekler/yorumlayici/yetenek.py

Open Interpreter'ı Bubble'a bağlayan yetenek.

Open Interpreter Bubble'ın python3.14'ünde çalışmaz (3.13+ desteklemiyor) ve
ağır bağımlılıkları var. Bu yüzden AYRI bir süreçte (yorumlayici-servis/.venv,
python3.12) çalışıyor. Her görev için worker.py başlatılır, iş bitince kapanır
- boşta RAM harcamaz.

Protokol (satır satır JSON, stdin/stdout):
  parent -> worker : {"gorev": "..."}              (ilk satır)
  worker -> parent : {"tip": "onay", "kod": "...", "dil": "python", "sebep": "silme"}
  parent -> worker : {"onay": true|false}
  worker -> parent : {"tip": "bitti", "cevap": "...", "son_cikti": "...", "reddedildi": bool}
                     {"tip": "hata", "hata": "..."}

GÜVENLİK POLİTİKASI (kodun asıl kararı worker.py'de verilir):
  - SİLME, ÇOK DOSYA TAŞIMA ve kapatma/disk komutları içeren kod blokları için gui
    köprüsünden onay sorulur. Köprü bağlı değilse onay otomatik reddedilir.
  - Geri kalan her kod bloğu sorulmadan çalışır (çalıştırılan kod log'a yazılır).
  - Servis/süreç durdurma (systemctl stop, kill...) onay bile sorulmadan yasaktır.

bubble_baslat.py'de gui köprüsüne bağlanır:
    yorumlayici_yetenegi.koprusu_baglan(sunucu.onay_koprusu)
"""

import json
import queue
import subprocess
import threading
import time
from pathlib import Path

from yetenekler.temel_yetenek import TemelYetenek

_KOK = Path(__file__).resolve().parents[2]            # ~/bubble
_SERVIS = _KOK / "yorumlayici-servis"
_PYTHON = _SERVIS / ".venv" / "bin" / "python"
_WORKER = _SERVIS / "worker.py"
_LOG = Path.home() / ".cache" / "bubble" / "yorumlayici.log"

TOPLAM_SURE_SN = 240   # onay bekleme süresi bu sayıma DAHİL DEĞİL
KOD_ONIZLEME_KARAKTER = 700


class YorumlayiciYetenegi(TemelYetenek):

    def __init__(self):
        self._koprusu = None

    def koprusu_baglan(self, koprusu) -> None:
        """bubble_baslat.py, gui_yetenegi.koprusu_baglan ile aynı köprüyü verir."""
        self._koprusu = koprusu

    def manifest(self) -> dict:
        return {
            "isim": "yorumlayici",
            "otomatik_baslat": False,
            "aksiyonlar": [
                {
                    "ad": "gorevi_yap",
                    "parametreler": {
                        "gorev": (
                            "str (birden fazla adım, dosya/veri işleme, hesaplama ya da "
                            "kod yazıp çalıştırmayı gerektiren karmaşık görev; tek basit "
                            "komut için sistem.kabuk_komutu kullan)"
                        ),
                    },
                    "cikti_tipi": "metin",
                    # Her kod bloğu için onay yetenek İÇİNDE sorulur; burada True olsa
                    # kullanıcıya iki kez sorulurdu.
                    "riskli": False,
                },
            ],
            "hizli_kaliplar": [],
        }

    def aktif_mi(self) -> bool:
        return _PYTHON.exists() and _WORKER.exists()

    def calistir(self, aksiyon: str, params: dict) -> dict:
        if aksiyon != "gorevi_yap":
            return self.basarisiz_sonuc(f"bilinmeyen aksiyon: {aksiyon}")

        gorev = (params.get("gorev") or "").strip()
        if not gorev:
            return self.basarisiz_sonuc("görev boş")

        if not self.aktif_mi():
            return self.basarisiz_sonuc(
                "Open Interpreter kurulu değil (yorumlayici-servis/.venv veya worker.py yok)."
            )

        try:
            return self._gorevi_yap(gorev)
        except Exception as e:
            return self.basarisiz_sonuc(f"yorumlayıcı hatası: {e}")

    # ------------------------------------------------------------------

    def _gorevi_yap(self, gorev: str) -> dict:
        _LOG.parent.mkdir(parents=True, exist_ok=True)

        with open(_LOG, "a", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [str(_PYTHON), "-u", str(_WORKER)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                encoding="utf-8",
                bufsize=1,
                cwd=str(Path.home()),
            )

            satirlar: "queue.Queue[str | None]" = queue.Queue()

            def okuyucu():
                for satir in proc.stdout:
                    satirlar.put(satir)
                satirlar.put(None)

            threading.Thread(target=okuyucu, daemon=True).start()

            try:
                self._gonder(proc, {"gorev": gorev})
                bitis = time.monotonic() + TOPLAM_SURE_SN

                while True:
                    kalan = bitis - time.monotonic()
                    if kalan <= 0:
                        return self.basarisiz_sonuc(
                            f"Görev {TOPLAM_SURE_SN} sn içinde bitmedi, durduruldu."
                        )
                    try:
                        satir = satirlar.get(timeout=min(1.0, kalan))
                    except queue.Empty:
                        continue

                    if satir is None:
                        return self.basarisiz_sonuc(
                            f"worker beklenmedik şekilde kapandı (log: {_LOG})"
                        )

                    try:
                        mesaj = json.loads(satir)
                    except ValueError:
                        continue

                    tip = mesaj.get("tip")

                    if tip == "onay":
                        beklemeye_basla = time.monotonic()
                        onay = self._onay_iste(mesaj)
                        bitis += time.monotonic() - beklemeye_basla  # bekleme süreyi yemesin
                        self._gonder(proc, {"onay": onay})

                    elif tip == "bitti":
                        metin = mesaj.get("cevap") or "(yanıt yok)"
                        son_cikti = (mesaj.get("son_cikti") or "").strip()
                        if son_cikti and not mesaj.get("reddedildi"):
                            metin += f"\n\nSon çıktı:\n{son_cikti[-1500:]}"
                        return self.basarili_sonuc(metin)

                    elif tip == "hata":
                        return self.basarisiz_sonuc(mesaj.get("hata") or "bilinmeyen worker hatası")
            finally:
                self._temizle(proc)

    def _onay_iste(self, mesaj: dict) -> bool:
        if self._koprusu is None:
            return False  # köprü yoksa güvenlik gereği reddet

        kod = (mesaj.get("kod") or "").strip()
        dil = mesaj.get("dil") or "kod"
        if len(kod) > KOD_ONIZLEME_KARAKTER:
            kod = kod[:KOD_ONIZLEME_KARAKTER] + "\n... (kısaltıldı)"

        sebep = mesaj.get("sebep") or "risk"
        soru = (
            f"Yorumlayıcı ({sebep}) içeren şu {dil} kodunu çalıştırmak istiyor:\n\n"
            f"{kod}\n\nOnaylıyor musun?"
        )
        try:
            return bool(self._koprusu.sor(soru))
        except Exception:
            return False

    @staticmethod
    def _gonder(proc: subprocess.Popen, veri: dict) -> None:
        proc.stdin.write(json.dumps(veri, ensure_ascii=False) + "\n")
        proc.stdin.flush()

    @staticmethod
    def _temizle(proc: subprocess.Popen) -> None:
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
            try:
                proc.wait(timeout=3)
            except Exception:
                pass

"""Sesli komuttan çalıştırılır: Bubble'ın yokluk modunu başlatır/durdurur.
Kullanım: python3 ~/bubble/yokluk/tetik.py        (başlat)
          python3 ~/bubble/yokluk/tetik.py durdur"""
import os, sys
yol = os.path.expanduser("~/bubble/yokluk/tetik.txt")
with open(yol, "w", encoding="utf-8") as f:
    f.write(sys.argv[1] if len(sys.argv) > 1 else "baslat")

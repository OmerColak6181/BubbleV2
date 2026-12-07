#!/bin/bash
# Bubble'ı kapatıp, açılıştaki (autostart) komutla yeniden başlatır.
sleep 1
pkill -f bubble_baslat.py
pkill -f bubble_hologram.py
sleep 2
CMD=$(grep -m1 '^Exec=' "$HOME/.config/autostart/bubble.desktop" | cut -d= -f2- | sed 's/ %[a-zA-Z]//g')
cd "$HOME/bubble" || exit 1
nohup sh -c "$CMD" >/dev/null 2>&1 &

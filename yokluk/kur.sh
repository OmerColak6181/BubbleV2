#!/bin/bash
set -e
sudo modprobe uinput
echo uinput | sudo tee /etc/modules-load.d/uinput.conf >/dev/null
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/99-bubble-uinput.rules >/dev/null
sudo usermod -aG input "$USER"
sudo udevadm control --reload
sudo udevadm trigger
pip install --user --break-system-packages evdev
echo "Bitti. Oturumu kapat-aç (ya da yeniden başlat), sonra: cd ~/bubble && python3 yokluk/surucu.py"

#!/usr/bin/env bash
# Bubble'ı Linux'ta (Debian/Ubuntu tabanlı dahil) otomatik başlatır.
# Kullanım: bash kur_linux_autostart.sh
#
# Autostart yöntemi olarak ~/.config/autostart/*.desktop kullanılıyor -
# bu, systemd user servisinden farklı olarak GNOME/KDE/XFCE gibi tüm masaüstü
# ortamlarında aynı şekilde çalışır ve DISPLAY/oturum sorunlarına takılmaz.

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT_PATH="$SCRIPT_DIR/masaustu_pet.py"

# ---- 1) Debian/Ubuntu tabanlıysa pip'i apt ile garanti altına al ----
if command -v apt-get >/dev/null 2>&1; then
    if ! command -v pip3 >/dev/null 2>&1; then
        echo "python3-pip apt ile kuruluyor (sudo şifresi isteyebilir)..."
        sudo apt-get update -qq
        sudo apt-get install -y python3-pip python3-venv
    fi
fi

echo "Gerekli Python paketleri kuruluyor (PyQt6, requests, psutil)..."
pip3 install --break-system-packages --upgrade PyQt6 requests psutil 2>/dev/null \
    || pip3 install --upgrade PyQt6 requests psutil

# ---- 2) key dosyası ----
ENV_DIR="$HOME/.config"
ENV_PATH="$ENV_DIR/masaustu-pet.env"
if [ ! -f "$ENV_PATH" ]; then
    mkdir -p "$ENV_DIR"
    cp "$SCRIPT_DIR/masaustu-pet.env.example" "$ENV_PATH"
    echo ""
    echo "ONEMLI: $ENV_PATH oluşturuldu ama içinde henüz gerçek key yok."
    echo "Şununla açıp OPENROUTER_API_KEY= kısmına kendi key'ini yaz:"
    echo "  nano $ENV_PATH"
    echo ""
fi

# ---- 3) masaüstü ortamından bağımsız autostart girişi ----
AUTOSTART_DIR="$HOME/.config/autostart"
mkdir -p "$AUTOSTART_DIR"
DESKTOP_FILE="$AUTOSTART_DIR/masaustu-pet.desktop"
PYTHON_BIN="$(command -v python3)"

cat > "$DESKTOP_FILE" << EOF
[Desktop Entry]
Type=Application
Name=Bubble - Masaüstü AI Pet
Comment=Ekranda dolaşan AI pet
Exec=$PYTHON_BIN $SCRIPT_PATH
Path=$SCRIPT_DIR
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

chmod +x "$DESKTOP_FILE"

echo ""
echo "Tamam! Bubble artık bir sonraki masaüstü girişinde otomatik başlayacak."
echo "Hemen denemek için şimdi çalıştır:"
echo "  python3 \"$SCRIPT_PATH\""
echo ""
echo "Autostart'ı iptal etmek istersen şu dosyayı sil:"
echo "  rm \"$DESKTOP_FILE\""

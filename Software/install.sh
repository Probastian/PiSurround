#!/usr/bin/env bash
# Installation auf Raspberry Pi OS Lite (64 Bit). Mehrfach ausführbar.
set -euo pipefail
cd "$(dirname "$0")"; [ "$(id -u)" = 0 ] || exec sudo bash "$0" "$@"
AIRPLAY=1; SPOTIFY=0; BT=1; STEPS=1; NAME=PiSurround; OLED=
for a in "$@"; do case "$a" in --spotify) SPOTIFY=1;; --no-airplay) AIRPLAY=0;; --no-bluetooth) BT=0;; --encoder-steps=[124]) STEPS=${a#*=};; --name=*) NAME=${a#--name=};;
  --display=2.23) OLED=ssd1305;; --display=3.12) OLED=ssd1322;;
  *) echo "Optionen: --spotify --no-airplay --no-bluetooth --encoder-steps=2 --name=Wohnzimmer --display=3.12"; exit 2;; esac; done
[[ $NAME =~ ^[A-Za-z0-9\ _-]{1,30}$ ]] || { echo "Name: nur Buchstaben, Ziffern, Leerzeichen, - und _"; exit 2; }
[ "$(uname -m)" = aarch64 ] || echo "Warnung: gedacht für 64-Bit Raspberry Pi OS"
bak() { [ -e "$1" ] && [ ! -e "$1.vor-pisurround" ] && cp -a "$1" "$1.vor-pisurround" || true; }

apt-get update
apt-get install -y build-essential pkg-config libasound2-dev libavcodec-dev libavutil-dev alsa-utils libasound2-plugins \
  python3-aiohttp python3-paho-mqtt python3-evdev ir-keytable avahi-daemon
make -C engine clean all; make -C engine install
install -m755 engine/pisurround-offline tools/pisurround-* /usr/local/bin/
id pisurround >/dev/null 2>&1 || useradd --system --home-dir /nonexistent --shell /usr/sbin/nologin pisurround
mkdir -p /opt/pisurround; cp -r control /opt/pisurround/; rm -rf /opt/pisurround/control/__pycache__

CARD=Device
for u in /proc/asound/card*/usbid; do [ -e "$u" ] && grep -q '^0d8c:0102' "$u" && CARD=$(cat "$(dirname "$u")/id"); done
[ -e /etc/default/pisurround ] || cat > /etc/default/pisurround <<EOF
# Kartenname aus: cat /proc/asound/cards
CARD=$CARD
# Latenz: -p Blockgrösse, -n Blöcke im Ausgang, -m/-M Reserve für PCM/Dolby (Frames, 48 = 1 ms)
# Kanäle vertauscht? -c FL,FR,FC,LFE,RL,RR (Center und Sub tauschen: -c 0,1,3,2,4,5)
ENGINE_OPTS="-p 128 -n 3 -m 192 -M 288"
EOF
# Display: ohne Angabe bleibt, was schon eingetragen ist. Ohne Eintrag gilt das kleine (ssd1305)
if [ -n "$OLED" ]; then sed -i '/^PISURROUND_OLED=/d' /etc/default/pisurround; echo "PISURROUND_OLED=$OLED" >> /etc/default/pisurround; fi
bak /etc/asound.conf; cp system/asound.conf /etc/asound.conf
echo "snd-aloop" > /etc/modules-load.d/pisurround.conf
echo "options snd-aloop index=10 id=Loopback pcm_substreams=4" > /etc/modprobe.d/pisurround.conf
modprobe snd-aloop || echo "snd-aloop erst nach dem Neustart verfügbar"

CFG=/boot/firmware/config.txt; [ -e "$CFG" ] || CFG=/boot/config.txt
if [ -e "$CFG" ]; then
  bak "$CFG"
  # Eigene Zeilen einer früheren Installation entfernen, alles andere bleibt unberührt
  sed -i -e '/^# PiSurround/d' -e '/^dtoverlay=rotary-encoder,pin_a=\(17,pin_b=27\|5,pin_b=6\),/d' -e '/^dtoverlay=gpio-key,.*label=pisurround-/d' \
    -e '/^dtoverlay=gpio-ir,gpio_pin=18$/d' "$CFG"
  grep -q '^dtparam=spi=on' "$CFG" || SPI=1
  cat >> "$CFG" <<EOF
[all]
# PiSurround: Lautstärke GPIO 17/27/22, Menü 5/6/13, IR 18, Display an SPI0 (8/10/11) mit 24/25. steps-per-period: siehe LIESMICH.md
dtoverlay=rotary-encoder,pin_a=17,pin_b=27,relative_axis=1,linux_axis=7,steps-per-period=$STEPS
dtoverlay=gpio-key,gpio=22,active_low=1,gpio_pull=up,keycode=113,label=pisurround-button
dtoverlay=rotary-encoder,pin_a=5,pin_b=6,relative_axis=1,linux_axis=8,steps-per-period=$STEPS
dtoverlay=gpio-key,gpio=13,active_low=1,gpio_pull=up,keycode=139,label=pisurround-menu
dtoverlay=gpio-ir,gpio_pin=18
EOF
  # config.txt kennt keine Kommentare hinter einem Wert, darum steht SPI allein
  [ "${SPI:-0}" = 0 ] || echo "dtparam=spi=on" >> "$CFG"
fi

# Display: ohne diese Pakete läuft alles ausser der Anzeige
apt-get install -y python3-pil fonts-dejavu-core; apt-get install -y fonts-inter || true
apt-get install -y python3-spidev || true
python3 -c "import RPi.GPIO" 2>/dev/null || apt-get install -y python3-rpi-lgpio || apt-get install -y python3-rpi.gpio || true
apt-get install -y python3-luma.oled || { apt-get install -y python3-pip && pip3 install --upgrade --target /opt/pisurround/lib luma.oled; } || echo "Hinweis: luma.oled fehlt, das Display bleibt dunkel"
for g in spi gpio bluetooth; do getent group $g >/dev/null || groupadd --system $g; done

if [ $AIRPLAY = 1 ]; then
  apt-get install -y shairport-sync; bak /etc/shairport-sync.conf
  cat > /etc/shairport-sync.conf <<EOF
general = { name = "$NAME"; output_backend = "alsa"; };
alsa = { output_device = "pisurround_airplay"; };
metadata = { enabled = "yes"; include_cover_art = "no"; socket_address = "127.0.0.1"; socket_port = 5555; socket_msglength = 65000; };
EOF
  shairport-sync -V 2>/dev/null | grep -q metadata || echo "Hinweis: dieses shairport-sync kann keine Titel liefern, AirPlay selbst läuft trotzdem"
  systemctl enable shairport-sync; systemctl restart shairport-sync || true
fi
if [ $SPOTIFY = 1 ]; then
  # Fremde Paketquelle: raspotify (librespot als Dienst)
  curl -fsSL https://dtcooper.github.io/raspotify/install.sh | sh
  bak /etc/raspotify/conf; sed -i '/^LIBRESPOT_\(NAME\|BACKEND\|DEVICE\|BITRATE\|ONEVENT\)=/d' /etc/raspotify/conf
  printf 'LIBRESPOT_NAME="%s"\nLIBRESPOT_BACKEND=alsa\nLIBRESPOT_DEVICE=pisurround_spotify\nLIBRESPOT_BITRATE=320\nLIBRESPOT_ONEVENT=/usr/local/bin/pisurround-spotify-event\n' "$NAME" >> /etc/raspotify/conf
  systemctl enable raspotify; systemctl restart raspotify || true
fi
if [ $BT = 1 ]; then
  apt-get install -y bluez bluez-tools bluez-alsa-utils
  D=$(command -v bluealsad || command -v bluealsa || true)
  U=$(systemctl list-unit-files 'bluealsa*.service' 'bluez-alsa*.service' --no-legend | awk '{print $1}' | grep -v aplay | head -1); U=${U:-bluealsa.service}
  if [ -n "$D" ]; then
    mkdir -p "/etc/systemd/system/$U.d" /etc/systemd/system/bluealsa-aplay.service.d
    printf '[Service]\nExecStart=\nExecStart=%s -p a2dp-sink\n' "$D" > "/etc/systemd/system/$U.d/pisurround.conf"
    printf '[Service]\nExecStart=\nExecStart=%s -D pisurround_bluetooth\n' "$(command -v bluealsa-aplay)" > /etc/systemd/system/bluealsa-aplay.service.d/pisurround.conf
    systemctl daemon-reload; systemctl enable "$U" bluealsa-aplay; systemctl restart "$U" bluealsa-aplay || true
  fi
fi
# Im Netz bekannt machen, damit Home Assistant die Anlage von selbst findet
mkdir -p /etc/avahi/services
cat > /etc/avahi/services/pisurround.service <<EOF
<?xml version="1.0" standalone="no"?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<service-group>
  <name>$NAME</name>
  <service><type>_pisurround._tcp</type><port>8080</port></service>
</service-group>
EOF
chmod 644 /etc/avahi/services/pisurround.service; systemctl enable --now avahi-daemon || true
install -m644 system/pisurround-*.service system/pisurround-*.path /etc/systemd/system/
systemctl daemon-reload; systemctl enable pisurround-engine pisurround-control pisurround-pair.path pisurround-poweroff.path
echo; echo "Fertig. Jetzt: sudo reboot"; echo "Danach die Karte prüfen (siehe LIESMICH.md) und http://$(hostname).local:8080 öffnen."

# Third-party software

This repository contains only PiSurround's own code and design files. The SD card image also contains software from others, each under its own licence.
The licence texts are inside the image under `/usr/share/doc`.

| Part | Licence | Source |
|---|---|---|
| Linux kernel for the Raspberry Pi | GPL-2.0 | [raspberrypi/linux](https://github.com/raspberrypi/linux), built by [raspberrypi/firmware](https://github.com/raspberrypi/firmware) |
| Raspberry Pi boot firmware | Broadcom licence, for use on Raspberry Pi only | [raspberrypi/firmware](https://github.com/raspberrypi/firmware) |
| Wi-Fi and Bluetooth firmware | Cypress and Broadcom licences | [RPi-Distro/firmware-nonfree](https://github.com/RPi-Distro/firmware-nonfree), [RPi-Distro/bluez-firmware](https://github.com/RPi-Distro/bluez-firmware) |
| FFmpeg (libavcodec, libavutil), only the Dolby Digital and DTS decoders, linked dynamically | LGPL-2.1 or later | [FFmpeg](https://github.com/FFmpeg/FFmpeg) |
| PipeWire and WirePlumber, only used for Spotify | MIT | [pipewire](https://gitlab.freedesktop.org/pipewire/pipewire), [wireplumber](https://gitlab.freedesktop.org/pipewire/wireplumber) |
| Ubuntu 24.04 packages, including shairport-sync, BlueZ, BlueALSA, systemd and Python | various, see `/usr/share/doc/*/copyright` in the image | [Ubuntu Ports](http://ports.ubuntu.com/ubuntu-ports) (`deb-src`) |

**Not included:** Soloist, Spotify's own closed-source player. The device loads it directly from Spotify, and only after somebody has entered their own key. Spotify's terms apply to it.

The exact versions are in [`Software/image/build.sh`](Software/image/build.sh), which builds the image from these sources.

## Trademarks

PiSurround is an independent hobby project. It isn't affiliated with or endorsed by any of the companies mentioned here.
Dolby, DTS, AirPlay, Spotify, Bluetooth, Home Assistant, Raspberry Pi, Teufel and other names belong to their owners and are only used to say what works together.

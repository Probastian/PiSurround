# PiSurround

**Turn a Raspberry Pi and a cheap USB sound card into a 5.1 surround decoder.**

Your TV or console sends Dolby Digital, DTS or stereo over one optical cable. PiSurround decodes it, applies room correction and an equalizer,
and feeds the six inputs of an active 5.1 subwoofer or amplifier. It started as a replacement for a Teufel ControlStation 2.

![PiSurround in the Nordic case, light and dark](CAD/Nordic/images/colours.png)

## Features

- **Decodes** Dolby Digital, DTS and PCM from the optical input, with automatic switching and protection against loud noise
- **Plays music** over AirPlay, Bluetooth and Spotify Connect
- **Low latency:** about 15 ms for PCM, calculated with the default buffers
- **Sound:** upmix from stereo to 5.1, distances and levels from a room sketch, 8-band equalizer per speaker, night mode, clearer voices, loudness, lip sync
- **Web interface** made for the phone, with a step-by-step setup wizard
- **On the device:** a small OLED that stays dark until you need it, two knobs, any infrared remote
- **Home Assistant** integration, found automatically, plus MQTT and a simple HTTP API
- **English and German**, more languages are [one file each](Software/README.md#adding-a-language)
- **3D-printed case**

## What's in here

| Folder | Contents |
|---|---|
| [`Software`](Software) | Decoder and DSP (C), control service and web interface (Python), installer, SD card image build, Home Assistant integration |
| [`CAD`](CAD) | Cases: the [Nordic](CAD/Nordic) one for the 2.23" display and the [Classic](CAD/Classic) one for the 3.12" display |
| [`BOM`](BOM) | Parts list and wiring |

## Hardware

Raspberry Pi 3B, 3B+ or 4B, a USB sound card with the CM6206 chip (for example the LogiLink UA0099), a 2.23" OLED, two rotary encoders and an optical cable.
The [parts list](BOM) has shops and prices.

## Try it without a Raspberry Pi

The demo runs the real web interface, setup wizard and display on your computer, with simulated Wi-Fi and no sound output. It needs Docker:

```
Software/demo/run.sh          # then open http://localhost:8086
```

In the wizard, pick the network `Home` with the password `secret123`.

## Quick start

1. Get the parts and **test the sound card before you open it**, see [Getting started](Software/README.md#getting-started).
2. Build the SD card image. This works on macOS (Apple silicon) and Linux and needs Docker:
   ```
   git clone https://github.com/Probastian/PiSurround && cd PiSurround
   Software/image/build-image.sh          # result: build/PiSurround.img.xz
   ```
3. Write it to a card with Raspberry Pi Imager, switch on the Pi and join the Wi-Fi shown on the display. The setup wizard does the rest.

Prefer a normal Raspberry Pi OS? [`Software/install.sh`](Software/README.md#install-on-raspberry-pi-os) sets everything up there.

## Status

Early days: the software is tested on a PC with real Dolby and DTS streams, and the image boots in the Raspberry Pi 3 emulator.
**Nothing has run on real hardware yet**, and the case hasn't been printed. Reports are welcome.

## Safety

- Turn the subwoofer down before the first start. A decoder fault can be loud.
- The web interface has **no password**. Run it on your home network only and never forward its port on the router.

## Contributing and licences

Reports and pull requests are welcome, see [CONTRIBUTING](CONTRIBUTING.md). Security problems: [SECURITY](SECURITY.md).
PiSurround is under the [MIT licence](LICENSE), the cases in `CAD` are under [CC BY 4.0](CAD/LICENSE.md).
Software from others and trademarks are listed in [THIRD_PARTY](THIRD_PARTY.md). PiSurround isn't affiliated with any of the brands it works with.

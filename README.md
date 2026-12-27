# PiSurround

5.1-Decoder auf einem Raspberry Pi 3B, 3B+ oder 4B, als Ersatz für eine Teufel ControlStation 2.
TV-Ton kommt optisch herein (PCM, Dolby Digital, DTS), sechs Kanäle gehen an den aktiven Subwoofer.
Dazu AirPlay, Bluetooth, Spotify Connect, Weboberfläche, Home Assistant, OLED-Display und zwei Drehknöpfe.

| Ordner | Inhalt |
|---|---|
| [`Software`](Software) | Decoder und DSP (C), Steuerung und Weboberfläche (Python), Installer, Image-Bau, Home-Assistant-Integration |
| [`CAD`](CAD) | Gehäuse: Druckdateien (3MF) und Quelldaten |
| [`BOM`](BOM) | Einkaufsliste und Verkabelung |

**Einstieg:** [Anleitung](Software/LIESMICH.md), dann [Einkaufsliste](BOM/README.md) und [Gehäuse](CAD/README.md).

## Stand

Die Software ist am PC getestet. **Auf echter Hardware ist noch nichts gelaufen**, auch das Gehäuse ist noch nicht gedruckt.
Fertige Images liegen nicht im Repo. [`Software/image/bauen.sh`](Software/image/bauen.sh) baut eins, auch auf dem Mac.

## Sicherheit

Die Weboberfläche hat kein Passwort. Nur im eigenen Heimnetz betreiben und nicht ins Internet freigeben.

# Parts list

Prices were checked on the shop pages on 27 December 2026 wherever a shop is named. Without a shop, the price is an estimate or open.
The same list as a file for calculating: [`bom.csv`](bom.csv).

## Electronics

| Qty | Part | Shop | Unit price | Note |
|---|---|---|---|---|
| 1 | Raspberry Pi 3B, 3B+ or 4B | already there | - | |
| 1 | LogiLink UA0099 (USB sound card, CM6206) | reichelt | €35.39 | **Test it before you open it.** After that you probably can't return it |
| 1 | Waveshare 2.23" OLED HAT, 128x32 | BerryBase `OLED-223W` | €13.90 | For the Nordic case |
| 2 | Rotary encoder with switch, Bourns PEC11R-4215F-S0024 | BerryBase | €2.50 | D-shaft, 15 mm |
| 1 | IR receiver 38 kHz, TSOP38238 or TSOP4838 | BerryBase | €0.80 | Optional. Check the pinout in the datasheet of the one you buy |
| 1 | Power supply for the Pi | | | Pi 4: USB-C, 5.1 V / 3 A. Pi 3: Micro-USB, 5.1 V / 2.5 A |
| 1 | microSD card, 16 GB or more | | | |

## Cables

| Qty | Part | Shop | Unit price | Note |
|---|---|---|---|---|
| 1 | Toslink cable 1.5 m | BerryBase | €2.05 | From the TV to the sound card. Cable at most 5 mm thick, plug at most 22 mm long |
| 3 | 3.5 mm stereo jack to 2x RCA plug | | approx. €4 | Plug housing at most 11 mm thick |
| 1 | USB cable A to B, 30 to 50 cm | | | **A plug angled to the side**, sticking out 20 mm at most. A straight one usually doesn't fit |
| 7 | Jumper wire female to female | BerryBase | 40 pcs from €1.60 | Display |
| 13 | Jumper wire female to open end | | | Encoders and IR |

## Small parts

Screws, feet, cable ties and filament depend on the case, see [`CAD`](../CAD).
You also need solder, heat-shrink tubing, black electrical tape and 1 mm foam tape.

## Wiring on the Pi

| Part | GPIO | Pin |
|---|---|---|
| Right knob A / B / switch / ground | 17 / 27 / 22 / - | 11 / 13 / 15 / 9 and 20 |
| Left knob A / B / switch / ground | 5 / 6 / 13 / - | 29 / 31 / 33 / 30 and 34 |
| Display VCC (3.3 V) / GND | - | 17 / 25 |
| Display DIN / CLK / CS | 10 / 11 / 8 | 19 / 23 / 24 |
| Display DC / RST | 24 / 25 | 18 / 22 |
| IR signal / ground / 3.3 V | 18 / - / - | 12 / 14 / 1 |

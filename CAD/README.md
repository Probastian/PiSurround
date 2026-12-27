# Cases

## Nordic

The current case, for the 2.23" display (128x32). 172 x 132 x 38 mm, 47 mm high with legs.

![Nordic case](Nordic/images/case.png)

Print files are in [`Nordic/print-files`](Nordic/print-files). Everything fits a 220 x 220 mm bed and is designed to print without supports.

| File | Light version | Dark version |
|---|---|---|
| `Nordic-First-Jack-Plate`, `Nordic-Plate-1-Base`, `-2-Lid`, `-3-Small-Parts` | cream PETG | forest green PETG |
| `Nordic-First-Front`, `Nordic-Plate-5-Legs` | oak wood PLA | walnut wood PLA |
| `Nordic-Plate-4-Knobs` | terracotta PETG | cream PETG |

**Hardware**

| Qty | Part | For |
|---|---|---|
| 4 | Pan head screw for plastic, M3 x 20 | lid |
| 6 | Pan head screw for plastic, M3 x 10 | sound card clamps (2), legs (4) |
| 3 | Pan head screw for plastic, M3 x 8 | display clamps |
| 4 | Screw for plastic, M2.5 x 6 | Raspberry Pi |
| 4 | Felt pad, 8 mm, self-adhesive | legs |
| 5 | Cable tie, 2.5 to 3.6 mm wide | cable routing, see [`inside.png`](Nordic/images/inside.png) |

The USB cable needs a **side-angled A plug** that sticks out 20 mm at most. There is a power plate for the Pi 3 and one for the Pi 4.
The plug body of the power supply can be up to 12.3 x 6.7 mm (USB-C) or 11.5 x 8.3 mm (Micro-USB).

## Classic

The older case, for the 3.12" display (256x64). Print files are in [`Classic/print-files`](Classic/print-files).

## Before you print

- Measure your display and sound card. Some dimensions were taken from photos or assumed.
- Print the two `First` files first and hold them against the real boards. They are final parts, not extra test prints.
- Heat inside the case hasn't been calculated or measured. Keep the slots at the bottom and back clear and watch the CPU temperature.
- Have someone with experience check the build before you leave it running unattended, above all heat and wiring.

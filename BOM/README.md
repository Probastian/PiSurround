# Einkaufsliste

Preise am 27.12.2026 auf den Shopseiten geprüft, wo ein Shop steht. Ohne Shop ist der Preis geschätzt oder offen.
Dieselbe Liste zum Weiterrechnen: [`bom.csv`](bom.csv).

## Elektronik

| Anzahl | Teil | Shop | Stückpreis | Hinweis |
|---|---|---|---|---|
| 1 | Raspberry Pi 3B, 3B+ oder 4B | vorhanden | - | |
| 1 | LogiLink UA0099 (USB-Soundkarte, CM6206) | reichelt | 35,39 € | **Zuerst testen, dann öffnen.** Danach ist die Rückgabe wahrscheinlich ausgeschlossen |
| 1 | Waveshare 2.23" OLED HAT, 128x32 | BerryBase `OLED-223W` | 13,90 € | Für das nordische Gehäuse |
| 2 | Drehgeber mit Taster, Bourns PEC11R-4215F-S0024 | BerryBase | 2,50 € | D-Welle, 15 mm |
| 1 | IR-Empfänger 38 kHz, TSOP38238 oder TSOP4838 | BerryBase | 0,80 € | Optional. Pinbelegung im Datenblatt des gekauften Typs prüfen |
| 1 | Netzteil passend zum Pi | | | Pi 4: USB-C, 5,1 V / 3 A. Pi 3: Micro-USB, 5,1 V / 2,5 A |
| 1 | microSD-Karte, 16 GB oder mehr | | | |

## Kabel

| Anzahl | Teil | Shop | Stückpreis | Hinweis |
|---|---|---|---|---|
| 1 | Toslink-Kabel 1,5 m | BerryBase | 2,05 € | Vom TV zur Soundkarte. Kabel höchstens 5 mm dick, Stecker höchstens 22 mm lang |
| 3 | 3,5-mm-Klinke (stereo) auf 2x Cinch-Stecker | | ca. 4 € | Steckergehäuse höchstens 11 mm dick |
| 1 | USB-Kabel A auf B, 30 bis 50 cm | | | **A-Stecker seitlich gewinkelt**, höchstens 20 mm vorstehend. Ein gerader passt meist nicht |
| 7 | Steckbrücke Buchse auf Buchse | BerryBase | 40 Stück ab 1,60 € | Display |
| 13 | Steckbrücke Buchse auf offenes Ende | | | Drehgeber und IR |

## Kleinteile (nordisches Gehäuse)

| Anzahl | Teil | Wofür |
|---|---|---|
| 4 | Linsenkopfschraube für Kunststoff M3 x 20 | Deckel |
| 2 | Linsenkopfschraube für Kunststoff M3 x 10 | Klemmen der Soundkarte |
| 3 | Linsenkopfschraube für Kunststoff M3 x 8 | Displayklemmen |
| 4 | Schraube für Kunststoff M2,5 x 6 | Raspberry Pi |
| 4 | Gummifuß, selbstklebend, 12 x 5,5 mm | Unterseite |
| 6 | Kabelbinder, 2,5 bis 3,6 mm breit | Kabelführung |
| - | Filament: PETG warmweiß ca. 184 g, Holz-PLA Birke ca. 10 g | Gehäuse, Front |
| - | Lötzinn, Schrumpfschlauch, schwarzes Isolierband, 1 mm Schaumstoff-Klebeband | |

Aufbau Schritt für Schritt: [3D-Modell](https://claude.ai/artifact/1CeXZ654uNe4tp238ALrNw), Reiter „Bauen“ (privat, nur mit eigenem Konto sichtbar).

## Verkabelung am Pi

| Teil | GPIO | Pin |
|---|---|---|
| Rechter Knopf A / B / Taster / Masse | 17 / 27 / 22 / - | 11 / 13 / 15 / 9 und 20 |
| Linker Knopf A / B / Taster / Masse | 5 / 6 / 13 / - | 29 / 31 / 33 / 30 und 34 |
| Display VCC (3,3 V) / GND | - | 17 / 25 |
| Display DIN / CLK / CS | 10 / 11 / 8 | 19 / 23 / 24 |
| Display DC / RST | 24 / 25 | 18 / 22 |
| IR Signal / Masse / 3,3 V | 18 / - / - | 12 / 14 / 1 |

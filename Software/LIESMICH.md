# PiSurround

Ein 5.1-Decoder auf dem Raspberry Pi. TV-Ton kommt optisch herein, drei Klinkenbuchsen gehen über Adapterkabel auf die sechs Cinch-Eingänge deines Teufel-Subwoofers.
Dazu AirPlay, Bluetooth, Spotify Connect, Weboberfläche und Home Assistant.

```
TV optisch ─► Soundkarte ─► Erkennung PCM/Dolby/DTS ─► Decoder ─┐
AirPlay, Spotify, Bluetooth ─► Loopback ────────────────────────┼─► Taktanpassung ─► DSP ─► Soundkarte ─► 3x Klinke
Handy, Home Assistant, Knöpfe, IR ────► Steuerung (Python) ─────┘     pisurroundd (C)
```

**Stand:** Decoder, Umschaltung, Taktanpassung, Klangregelung, Web-API und Oberfläche sind am PC getestet, mit echten
Dolby- und DTS-Strömen. **Noch nie auf echter Hardware gelaufen:** Soundkarte, Installer, AirPlay, Bluetooth, Spotify,
Titelanzeige, Display, Drehknöpfe und IR. Die Home-Assistant-Integration lief gegen ein echtes Home Assistant, aber noch nicht mit einem Pi im Netz.

## Einkaufsliste

| Teil | Preis ca. | Hinweis |
|---|---|---|
| LogiLink UA0099 | 35-45 € | **Zuerst nur diese kaufen, mit Rückgaberecht** |
| 3 Adapterkabel 3,5-mm-Klinke auf 2x Cinch-Stecker | 12 € | aussen, von der Rückwand zum Subwoofer |
| 2 Drehgeber EC11 mit Taster | 4 € | D-Welle, 15 mm lang |
| Waveshare 2.23inch OLED HAT, 128x32, weiß | 14 € | BerryBase OLED-223W. Passt in die nordische Front. Für das klassische Gehäuse: OLED 3,12", 256x64, SSD1322, SPI |
| IR-Empfänger TSOP4838 | 1 € | |
| Optisches Kabel | 5 € | |
| Schrauben, Füße | 5 € | genaue Liste in "Build it" beim Gehäuse |

Preise ausser der Karte sind geschätzt. Pi, Netzteil und SD-Karte sind nicht eingerechnet.

## Image selbst erstellen

Statt Raspberry Pi OS und Installer (Schritte 2 und 3 unten) geht auch ein eigenes, schlankes Image mit Einrichtungs-Assistent.
Der Bau läuft in einem Container, auf einem Mac mit Apple-Chip ohne Emulation:

```
colima start --cpu 6 --memory 8        # oder Docker Desktop
Software/image/bauen.sh                # Ergebnis: build/PiSurround.img.xz
```

1. Mit dem Raspberry Pi Imager als eigenes Image auf die Karte schreiben. Die Frage nach Anpassungen mit **Nein** beantworten.
2. Einschalten. Das Display zeigt WLAN-Name (`PiSurround-` und vier Zeichen, bei jedem Gerät andere) und Passwort (`pisurround`).
3. Verbinden. Der Assistent geht von selbst auf, sonst `http://10.51.0.1` öffnen: erst WLAN, Name und Zeitzone, dann Audio.

SSH ist aus, bis eine Datei `authorized_keys` mit deinem öffentlichen Schlüssel auf der Boot-Partition liegt. Ein Standardpasswort fürs System gibt es nicht.
Im Emulator (Pi 3) startet das System bis zum Einrichtungsmodus. **Auf einem echten Pi ist das Image noch nicht gelaufen.**

## Reihenfolge

1. **Pi bestimmen.** `cat /proc/device-tree/model`. 3B, 3B+ und 4B passen.
2. **Raspberry Pi OS Lite, 64 Bit**, mit WLAN und SSH aufspielen.
3. **Installieren:** Ordner auf den Pi kopieren, dann `./install.sh` (mit Spotify: `./install.sh --spotify`,
   das bindet eine fremde Paketquelle ein). Danach `sudo reboot`.
4. **Karte testen.** Das entscheidet über das ganze Projekt:
   ```
   sudo systemctl stop pisurround-engine
   sudo pisurround-cardtest
   sudo systemctl start pisurround-engine
   ```
   Der Subwoofer bleibt dabei ausgeschaltet. Kommt nicht "GUT", schick die Karte zurück.
   **Öffne die Karte erst nach einem "GUT".** Danach ist die Rückgabe wahrscheinlich ausgeschlossen.
5. **Leise anfangen.** Subwoofer auf Minimum, dann `http://<name>.local:8080` öffnen und jeden Testton prüfen.
   Sind Center und Subwoofer vertauscht: in `/etc/default/pisurround` an ENGINE_OPTS `-c 0,1,3,2,4,5` anhängen.
6. **Raum eintragen:** Boxen und Sitzplatz ziehen.
7. **Karte öffnen und zuerst die zwei Proben drucken.** Passen sie, sind beide schon die fertigen Teile. Druckbett mindestens 220 x 220 mm.

   | | `CAD/Klassisch/Druckdateien` | `CAD/Nordisch/Druckdateien` |
   |---|---|---|
   | Probe für die Soundkarte | `Zuerst-Buchsenplatte` | `Nordisch-Zuerst-Buchsenplatte` (gleiches Teil) |
   | Probe für das Display | `Zuerst-Frontprobe` | `Nordisch-Zuerst-Holzfront`, aus Holz-PLA |
   | Danach | `Gehaeuse-Platte-1` bis `-3` | `Nordisch-Platte-1` bis `-3` |
   | Display | 3,12", mit `./install.sh --display=3.12` | 2,23", Standard |
   | Schrauben der Displayklemmen | M3 x 10 | M3 x 8 |

### Anschlüsse aussen

| Buchse der Karte | Cinch-Stecker | Teufel-Eingang |
|---|---|---|
| FRONT | weiss / rot | Front L / R |
| SURROUND | weiss / rot | Rear L / R |
| CENTER / BASS | weiss / rot | Center / Sub, sonst tauschen |

HEADPHONES, LINE-IN und BACK bleiben frei.

## PS5

Optisch passt entweder Stereo oder komprimiertes 5.1 durch das Kabel. Unkomprimiertes 5.1 geht nicht. Teste beides:

| | PS5: Audioformat | TV: Digitalausgang | Ergebnis |
|---|---|---|---|
| **Schnell** | Linear PCM | PCM | Stereo, vom Pi auf 5.1 verteilt |
| **Räumlich** | Dolby Digital | Bitstream/Passthrough | echtes 5.1, mehr Verzögerung |

Anteil dieser Box, gerechnet mit den Standardpuffern: PCM rund 15 ms, Dolby rund 35 ms. Kodieren in der PS5 und die
Verarbeitung im TV kommen dazu. Knackst nichts, geht es schneller: `-p 64`. Knackst es: `-n 4`.

## Bedienung

- **Rechter Knopf:** drehen = Lautstärke, drücken = stumm, lang drücken = nächstes Profil
- **Linker Knopf:** drehen = Quelle wählen, sie gilt nach knapp einer Sekunde. Einmal drücken = Zustand anzeigen, noch einmal = Menü.
  Lang drücken = eine Ebene zurück
- **Titel und Interpret** von AirPlay, Spotify und Bluetooth stehen auf dem Display, in der Weboberfläche und in Home Assistant.
  Lange Titel laufen durch, auf dem kleinen Display auch der Interpret. Schriftzeichen ohne passende Schrift, etwa japanische, erscheinen als Kästchen
- **Display:** ganz aus, bis du etwas bedienst. Nach 8 Sekunden geht es wieder aus. Mit "Bei Titelwechsel zeigen" geht es auch
  bei jedem neuen Lied für 6 Sekunden an
- **Im Menü:** Klangprofil, Nachtmodus, Stimmen, Bass, Höhen, Loudness, Boxenpegel, TV-Verzögerung, Stereo-Verteilung, Testtöne,
  Bluetooth koppeln, Anzeige, Info und Herunterfahren
- **Fernbedienung:** beliebige IR-Fernbedienung in der Weboberfläche anlernen
- **Bluetooth koppeln:** im Menü am Gerät oder mit `sudo pisurround-pair`, öffnet zwei Minuten lang
- **Quelle automatisch:** Es spielt, was zuletzt begonnen hat. Nach 3 s Pause geht es zurück.
- **AirPlay:** Das Debian-Paket kann AirPlay 1, also kein Multiroom. AirPlay 2 muss man selbst bauen.

## Weboberfläche

`http://<name>.local:8080`, gemacht fürs Handy. Auf der Startseite liegen Quelle, Klangprofil und unten fest die Lautstärke.
Alles andere steht unter "Einrichten": Raum, Boxen, Klangprofile, Quellen, Equalizer, Fernbedienung, Display, Home Assistant und Gerät.

## Klangfunktionen

| Funktion | Wirkung |
|---|---|
| Nachtmodus, 3 Stufen | Leises lauter, Lautes leiser. Im Profil "Nacht" schon an |
| Stimmen anheben | Sprachbereich im Center, bis +9 dB |
| Bass, Höhen | Klangregler für alle Boxen |
| Loudness | Hebt Bass und etwas Höhen an, je leiser du hörst |
| Equalizer | 8 Bänder je Box, auch "alles darunter" und "alles darüber", Vergleich ohne Klangänderung |
| Subwoofer | Trennfrequenz, Effektpegel, Tiefbass-Schutz, Umpolen |
| Raum | Abstände und Pegel aus der Skizze |
| Quellen | Pegel je Quelle, TV-Ton bis 200 ms verzögern |

Ausser der gewollten TV-Verzögerung kostet nichts davon zusätzliche Latenz.

**Kein Passwort:** Jeder in deinem WLAN kann die Anlage bedienen und verstellen, auch über die API. Die Prüfung auf fremde
Webseiten schützt nur den Browser. Gib Port 8080 nie im Router frei und lass Gäste ins Gast-WLAN.

## Home Assistant

Die Anlage erscheint als Media-Player. Einen MQTT-Broker brauchst du nicht.

1. Kopier `homeassistant/custom_components/pisurround` nach `config/custom_components/pisurround` in Home Assistant.
2. Starte Home Assistant neu.
3. Unter "Einstellungen", "Geräte & Dienste" sollte PiSurround als gefunden erscheinen. Falls nicht: "Integration
   hinzufügen", PiSurround suchen, Adresse des Pi und Port 8080 eintragen.

Über HACS geht es erst, wenn der Inhalt von `homeassistant/` in einem eigenen GitHub-Repository liegt. Das trägst du dort
als benutzerdefiniertes Repository ein.

| Du bekommst | Damit geht |
|---|---|
| Media-Player | Lautstärke, stumm, Quelle, Klangprofil (als "Klangmodus"), Zustand, Titel, Interpret und Album |
| Auswahl | Stereo auf die Boxen verteilen, Nachtmodus |
| Zahlen | Pegel von Center, Subwoofer und hinteren Boxen, Stimmen, Bass, Höhen |
| Sensoren | Tonformat vom TV, Problem mit der Soundkarte |

Start und Pause fehlen, weil der Pi das Abspielgerät nicht steuert. Änderungen kommen sofort an.
Vorausgesetzt ist Home Assistant 2026.2. Getestet ist nur 2026.10.4.

**Lieber MQTT?** Einrichten, Home Assistant, "Stattdessen MQTT verwenden". Nimm nur einen der beiden Wege, sonst taucht
die Anlage doppelt auf.

HTTP geht auch: `curl -H 'Content-Type: application/json' -d '{"volume":30}' http://<name>.local:8080/api/set`

## Schutz vor lautem Rauschen

Ein Dolby-Strom als normaler Ton abgespielt ist volles Rauschen. Dagegen gibt es:
- stumm, bis 170 ms lang sicher kein Datenstrom erkannt wurde
- sofort stumm bei Rauschverdacht; fehlt der Blockanfang, können bis zu 2,7 ms durchkommen
- Obergrenze der Lautstärke (-10 dB), Limiter und leiser Start

## Verkabelung am Pi

| Teil | GPIO | Pin |
|---|---|---|
| Rechter Knopf (Lautstärke) A / B / Taster | 17 / 27 / 22 | 11 / 13 / 15 |
| Rechter Knopf Masse | - | 9 und 20 |
| Linker Knopf (Menü) A / B / Taster | 5 / 6 / 13 | 29 / 31 / 33 |
| Linker Knopf Masse | - | 30 und 34 |
| Display 2,23" CLK / DIN | 11 / 10 | 23 / 19 |
| Display 2,23" CS / DC / RST | 8 / 24 / 25 | 24 / 18 / 22 |
| Display 2,23" VCC (3,3 V) / GND | - | 17 / 25 |
| IR Signal / Masse / 3,3 V | 18 / - / - | 12 / 14 / 1 |

**Kleines Display (2,23"):** Es hat hinten eine lange Buchsenleiste und eine abgewinkelte Leiste mit sieben Stiften. Nimm die sieben Stifte und
sieben Steckbrücken Buchse auf Buchse, die lange Leiste bleibt frei. Nach dem Aufdruck gehen. SPI ist ab Werk eingestellt, es gibt nichts umzulöten.

**Grosses Display (3,12"):** mit `./install.sh --display=3.12` auswählen. Dort sind DC und RESET vertauscht: DC an GPIO 25 (Pin 22),
RESET an GPIO 24 (Pin 18). Das Modul muss auf **4-Draht-SPI** gebrückt sein, meist mit kleinen Widerständen auf der Rückseite. Nur 3,3 V
anschliessen, solange der Verkäufer nicht ausdrücklich etwas anderes angibt.

## Fehlersuche

- **Nur jeder zweite Klick wirkt:** `./install.sh --encoder-steps=2` (Drehgeber mit 30 Rasten). Springt danach jeder Klick zwei Schritte, wieder ohne die Option installieren.
- **Knopf dreht falsch herum:** A und B vertauschen.
- **Display steht auf dem Kopf:** `PISURROUND_OLED_FLIP=1` in `/etc/default/pisurround` eintragen.
- **Display bleibt dunkel:** `journalctl -u pisurround-control | grep -i display`, dann die Kabel prüfen, vor allem DC und RST. Beim 3,12"-Modul auch die SPI-Brücken.
- **Bild um vier Punkte verschoben oder am Rand abgeschnitten:** `PISURROUND_OLED_OFFSET=0` in `/etc/default/pisurround` eintragen. Waveshare
  nennt für dasselbe Display mal den Chip SSD1305, mal den SSD1309, die Spalten können deshalb anders liegen.


`journalctl -u pisurround-engine -u pisurround-control -f` und `cat /proc/asound/cards`

## Entwickeln

```
make -C engine && python3 -m pytest tests                 # Engine und Steuerung: ffmpeg, pytest, aiohttp
python3 tests/gallery.py display.png                      # alle Ansichten des kleinen Displays als Bild
python3 tests_ui/check_ui.py bilder                       # Oberfläche: playwright mit Chromium
python3 -m pytest -c /dev/null --rootdir=tests_ha -o asyncio_mode=auto tests_ha
```
Der letzte Test braucht eine eigene Umgebung mit pytest-homeassistant-custom-component.

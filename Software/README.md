# PiSurround software

TV sound comes in optically, three headphone-style jacks go through adapter cables to the six RCA inputs of your subwoofer or amplifier.
Plus AirPlay, Bluetooth, Spotify Connect, web interface and Home Assistant.

```
TV optical ─► sound card ─► detect PCM/Dolby/DTS ─► decoder ────┐
AirPlay, Spotify, Bluetooth ─► loopback ────────────────────────┼─► clock matching ─► DSP ─► sound card ─► 3x jack
Phone, Home Assistant, knobs, IR ────► control (Python) ────────┘     pisurroundd (C)
```

**Status:** decoder, switching, clock matching, sound controls, web API and interface are tested on a PC with real Dolby and DTS streams.
On a real Pi 3B with a CM6206 card, setup, web updates and sound over AirPlay work, on all six speakers. **Not confirmed on real hardware yet:** TV input, Spotify,
display, knobs and IR. The Home Assistant integration ran against a real Home Assistant, but not yet with a Pi on the network.

## Getting started

Parts and wiring are in the [parts list](../BOM).

1. **Check your Pi.** `cat /proc/device-tree/model`. 3B, 3B+ and 4B work.
2. **Set up the software**, either with [your own image](#build-the-image) or [on Raspberry Pi OS](#install-on-raspberry-pi-os).
3. **Test the card.** This decides whether the project works at all. Log in over SSH and run:
   ```
   sudo systemctl stop pisurround-engine
   sudo pisurround-cardtest
   sudo systemctl start pisurround-engine
   ```
   Keep the subwoofer switched off. If the result isn't "GOOD", return the card.
   **Only open the card after a "GOOD".** You probably can't return it afterwards.
   The slim image has no test program, there the wizard's "Sound from the TV" step has to show "Dolby Digital".
4. **Start quietly.** Subwoofer to minimum, then open the web interface and check every test tone.
   The wizard fixes swapped channels, no replugging needed.
5. **Enter your room:** drag the speakers and your seat or type the distances. Optionally [measure it with the phone](docs/calibration.md).
6. **Open the card, print the two test parts first** and only then the rest, see [`CAD`](../CAD).

### Connections

| Jack on the card | RCA plug | Input |
|---|---|---|
| FRONT | white / red | Front L / R |
| SURROUND | white / red | Rear L / R |
| CENTER / BASS | white / red | Center / Sub, swap if needed |

HEADPHONES, LINE-IN and BACK stay empty.


## Updates and releases

The ready-made image can update itself, by hand or automatically. This is off by default, every update is signed, and a system that doesn't start properly is undone by itself: [docs/updates.md](docs/updates.md). How versions and releases come about: [docs/releases.md](docs/releases.md).

## Build the image

A slim system of its own with a setup wizard. The build runs in a container, on a Mac with Apple silicon without emulation:

```
colima start --cpu 6 --memory 8            # or Docker Desktop
Software/image/build-image.sh              # result: build/PiSurround.img.xz
```

The first build fetches and compiles everything, later ones reuse it. `--release` makes the file smaller, `--fresh` fetches the Ubuntu packages again for security updates.

1. Write it to the card with Raspberry Pi Imager as a custom image. Answer the question about customisation with **No**.
2. Switch on. The display shows the Wi-Fi name (`PiSurround-` and four characters, different on every device) and the password (`pisurround`).
3. Join it. The wizard opens by itself, otherwise go to `http://10.51.0.1`: first language, Wi-Fi, name and time zone, then audio.

SSH is off until a file `authorized_keys` with your public key is on the boot partition. There is no default system password.

## Install on Raspberry Pi OS

Write **Raspberry Pi OS Lite, 64-bit** with Wi-Fi and SSH, copy this folder to the Pi, then:

```
./install.sh            # add --lang=de for German
sudo reboot
```

Then open `http://<name>.local:8080`. Other options: `--name=LivingRoom`, `--display=3.12`, `--encoder-steps=2`, `--no-airplay`, `--no-bluetooth`. Safe to run again.

## PS5

Optical carries either stereo or compressed 5.1. Uncompressed 5.1 doesn't fit. Try both:

| | PS5 audio format | TV digital output | Result |
|---|---|---|---|
| **Fast** | Linear PCM | PCM | stereo, spread to 5.1 by the Pi |
| **Spatial** | Dolby Digital | Bitstream/Passthrough | real 5.1, more delay |

This box's share, calculated with the default buffers: about 15 ms for PCM, about 35 ms for Dolby. Encoding in the PS5 and processing
in the TV come on top. If nothing crackles, you can go faster with `-p 64`. If it crackles: `-n 4`. Both go into `ENGINE_OPTS` in `/etc/default/pisurround`.

## Using it

- **Right knob:** turn = volume, press = mute, long press = next profile
- **Left knob:** turn = pick a source (it is then held, see below), applied after just under a second. Press once = status, press again = menu.
  Long press = one level back
- **Title and artist** from AirPlay, Spotify and Bluetooth appear on the display, in the web interface and in Home Assistant.
  The web interface and Home Assistant also show the album cover from AirPlay and Spotify, not from Bluetooth: the BlueZ version in the image can't fetch them.
  Long titles scroll. Characters without a matching font, such as Japanese, show up as boxes
- **Display:** completely off until you use a knob, off again after 8 seconds. With "On new song" it also lights up for 6 seconds with every new song
- **Menu:** sound profile, night mode, voices, bass, treble, loudness, levels, TV delay, stereo spread, automatic source, test tones,
  Bluetooth pairing, display, language, network, info, shut down
- **Spotify:** needs Premium and a free key of your own, only in the ready-made image: Settings > Spotify, see [docs/spotify.md](docs/spotify.md)
- **Remote control:** teach it any infrared remote in the web interface
- **Pair Bluetooth:** in the menu on the device or with `sudo pisurround-pair`, open for two minutes or until a phone is paired. Never over the network.
  Several phones can be connected, one is heard: [docs/bluetooth.md](docs/bluetooth.md)
- **Automatic source:** whatever starts playing is heard at once, less than a tenth of a second after its sound arrives. A click doesn't count as a start.
  When it stops, the box goes back to what else is playing after 2 s, or stays if nothing is. Shorter gaps, as between two tracks, change nothing
- **Picking a source yourself** holds it against everything that is already playing. Something that newly starts is still heard at once and ends the hold.
  Otherwise automatic takes over again once the source has been silent for 10 minutes without a break.
  At once: tap the round button next to the sources, or "Back to automatic" in the menu. The minutes (1 to 120) and the switch for automatic are under "Sources".
  With automatic off, only you switch. A restart forgets a held source, but not the switch
- **Sounds:** short, quiet, low tones when the box starts or shuts down, when Bluetooth pairing opens or has worked, and when a phone connects or leaves.
  They follow the volume and never get loud. Off with "Sounds" under "Device"
- **AirPlay:** the packaged version speaks AirPlay 1, so no multiroom. AirPlay 2 has to be compiled by hand. Whoever connects last is heard: [docs/airplay.md](docs/airplay.md)
- **Volume of the phone:** with AirPlay and Spotify it is the volume of the device, in both directions. Connecting never makes it louder

## Web interface

`http://<name>.local:8080`, made for the phone. The home page has source, sound profile and, fixed at the bottom, the volume.
Everything else is under "Settings": room, measuring, speakers, sound profiles, sources, equalizer, remote control, display, Home Assistant, device, network, Bluetooth, Spotify and voice.

**No password:** anyone on your Wi-Fi can use and change the device, also through the API. The check for other websites only protects
the browser. Never forward its port on the router, and keep guests on the guest Wi-Fi.
The microphone is the exception: its sound only goes to the Home Assistant you agreed to at the device, see [docs/voice.md](docs/voice.md).

## Sound

| Function | Effect |
|---|---|
| Night mode, 3 levels | quiet parts louder, loud parts quieter, bass thumps held back on their own. Follows the loudness of the last seconds, so voices and music stay calm. On by default in the "Night" profile |
| Boost voices | speech range of the center, up to +9 dB |
| Bass, treble | tone controls for all speakers |
| Loudness | raises bass and a little treble the quieter you listen. On by default in Movie, Music and Night |
| Sound profiles | five built-in ones, see below, about equally loud. Change them, reset them, save your own |
| Equalizer | ten sliders from 31 Hz to 16 kHz, for all speakers together or only some, compare without changes. Eight presets for a quick start, plus your own for all profiles |
| Subwoofer | crossover, effects level, subsonic filter, polarity |
| Room | distances and levels from the sketch, or [measured with the phone](docs/calibration.md) |
| Sources | automatic switching, level per source, delay TV sound by up to 200 ms |

Apart from the TV delay you set yourself, none of it adds latency.

| Profile | Character |
|---|---|
| Movie | voices from the center, ambience and effects around you |
| Gaming | strong rear speakers and clear treble: hear where something comes from |
| Music | wide stereo stage in front, the ambience of the recording behind you |
| Party | the same sound from every speaker, more bass and treble |
| Night | full and warm at low volume, voices clear, effects and thumps tamed |

An update replaces a built-in profile only if you never changed it. The reset button on the sound page brings in the current settings.
The settings are based on measurements of synthetic speech, music and film sound (`python3 tests/listening.py`), not on listening tests.

## Home Assistant

The device appears as a media player. You don't need an MQTT broker.

1. Copy `homeassistant/custom_components/pisurround` to `config/custom_components/pisurround` in Home Assistant.
2. Restart Home Assistant.
3. PiSurround should show up as discovered under "Settings", "Devices & services". If not: "Add integration",
   search for PiSurround, enter the address of the Pi and port 8080.

HACS only works once the contents of `homeassistant/` are in a GitHub repository of their own, added there as a custom repository.

| You get | It does |
|---|---|
| Media player | volume, mute, source, sound profile (as "sound mode"), state, title, artist, album and cover (AirPlay, Spotify), [playing media](#play-media-from-home-assistant) |
| Selects | spread stereo across the speakers, night mode |
| Switch | automatic source. Turning it on also releases a source picked by hand |
| Numbers | levels of center, subwoofer and rear speakers, voices, bass, treble |
| Sensors | audio format from the TV, sound card problem |
| Voice | with a USB microphone: talk to Home Assistant, announcements. Off until you agree at the device: [docs/voice.md](docs/voice.md) |

Play and pause are only there for what Home Assistant plays itself, because the Pi doesn't control other players. Changes arrive immediately.
Requires Home Assistant 2026.2. Only 2026.10.4 is tested. The built-in profiles are called `movie`, `gaming`, `music`, `party` and `night` in every language.

**Prefer MQTT?** Settings, Home Assistant, "Use MQTT instead". Pick only one of the two ways, or the device shows up twice. Titles and covers need the integration.
MQTT can't play media: discovery has no media player, and sound doesn't belong on a broker.

### Play media from Home Assistant

Music, radio, media sources and speech, from the media browser, automations and scripts. Integration and device both need a version with this function.

```yaml
- action: tts.speak
  target: { entity_id: tts.home_assistant_cloud }
  data: { media_player_entity_id: media_player.pisurround, message: "Dinner is ready" }
- action: media_player.play_media
  target: { entity_id: media_player.pisurround }
  data: { media_content_id: "https://example.com/radio.mp3", media_content_type: music }
```

- **Media** plays as the source "Home Assistant" with play, pause and stop. It ends a source picked by hand, and with automatic off it selects itself. A live stream goes on live after a pause.
- **Announcements** (`announce: true`, always the case with `tts.speak`) are mixed over what plays, which gets quieter meanwhile. The action takes until the announcement is over, then the script goes on. A new announcement replaces the current one.
- Only `http` and `https` addresses and media sources, only sound. There is no queue, no seeking and no shuffle.

Home Assistant decodes with its own ffmpeg and sends raw sound, about 1.5 Mbit/s. The device never fetches an address and needs no decoder:
`/api/stream?kind=media` and `kind=announce` are WebSockets for 16-bit stereo at 48 kHz, described in [`control/stream.py`](control/stream.py).

HTTP works too: `curl -H 'Content-Type: application/json' -d '{"volume":30}' http://<name>.local:8080/api/set`

**Sources:** `/api/state` lists everything that can be selected as `sources` (`id`, `kind`, `name`, `active`). Select one with `{"source":"tv"}`, switch automatic
with `{"auto_source":true}` and set the minutes with `{"auto_return":10}`. `status.held` and `status.return_in` (seconds) tell whether a source is held.
Up to version 2, "Auto" was a source of its own. It still works as a command, but it is never reported any more: conditions in automations have to look at the switch instead.
In MQTT, the select "Source" has no option `auto` any more, use the switch.
The source `media` is what Home Assistant plays on the box. It is on the list once it has been used since the last start.

**Sound from other programs** on the Pi goes through two Unix sockets next to the one of the engine, as raw S16_LE, 48000 Hz, stereo:

| Socket in `/run/pisurround` | Effect |
|---|---|
| `media.sock` | the source `media`. One writer at a time, a new one replaces the old one and drops what is still buffered |
| `announce.sock` | played over the current source, which gets 15 dB quieter meanwhile. Not a source |

The engine buffers 200 ms and then lets the writer wait. What was written before closing (or half-closing) is played to the end, then the engine hangs up, too. To stop at once, connect again.
`engine.sock` takes text commands, among them `duck 1` and `duck 0` (current source 15 dB quieter, at most 30 s) and `chime on`, `off`, `pair`, `connect` or `disconnect`.

## Protection against loud noise

A Dolby stream played as normal sound is full-scale noise. Against that:
- muted until 170 ms have passed that are certainly not a bitstream
- muted at once if it looks like noise; if the start of a block is missing, up to 2.7 ms can get through
- volume ceiling (-10 dB unless you raise it, at most +12 dB), limiter and quiet start

## Displays

**Small display (2.23"):** on the back it has a long socket strip and an angled strip with seven pins. Use the seven pins and
seven female to female jumper wires, the long strip stays empty. Follow the labels. It is set to SPI at the factory, nothing to solder.

**Large display (3.12", 256x64, SSD1322):** select it with `./install.sh --display=3.12`. DC and RESET are swapped there: DC on GPIO 25 (pin 22),
RESET on GPIO 24 (pin 18). The module has to be set to **4-wire SPI**, usually with small resistors on the back. Connect 3.3 V only,
unless the seller explicitly says otherwise.

## Troubleshooting

- **No hotspot, no web interface:** the green light on the Pi blinks a code, and a file `debug.txt` on the card gets you a report: [docs/diagnosis.md](docs/diagnosis.md).
- **Only every second click counts:** `./install.sh --encoder-steps=2` (encoders with 30 detents). If every click then jumps two steps, install again without the option.
- **Knob turns the wrong way:** swap A and B.
- **Display is upside down:** set `PISURROUND_OLED_FLIP=1` in `/etc/default/pisurround`.
- **Display stays dark:** `journalctl -u pisurround-control | grep -i display`, then check the wires, above all DC and RST. With the 3.12" module also the SPI jumpers.
- **Picture shifted by four pixels or cut off at the edge:** set `PISURROUND_OLED_OFFSET=0` in `/etc/default/pisurround`. Waveshare
  names the chip SSD1305 in one place and SSD1309 in another for the same display, so the columns may be placed differently.

`journalctl -u pisurround-engine -u pisurround-control -f` and `cat /proc/asound/cards`

## Development

```
make -C engine && python3 -m pytest tests                 # engine and control: ffmpeg, pytest, aiohttp, numpy, openssl
python3 tests/gallery.py display.png en                   # every screen of the small display as a picture
python3 tests_ui/flow.py flow --lang en                   # clicks through the whole web interface and draws it as a flow board: playwright with Chromium
python3 -m pytest -c /dev/null --rootdir=tests_ha -o asyncio_mode=auto tests_ha
```
The last one needs an environment of its own with pytest-homeassistant-custom-component, ffmpeg and the requirements of Home Assistant's `conversation` and `assist_pipeline`.

### Adding a language

1. Copy [`control/lang/en.json`](control/lang/en.json) to `control/lang/<code>.json`, for example `fr.json`, and translate the values. Words in `{braces}` stay as they are.
2. For Home Assistant, do the same with `homeassistant/custom_components/pisurround/translations/en.json`.
3. Run `python3 -m pytest tests/test_i18n.py`. It fails if a text is missing.

Display, menu, web interface and wizard pick up the file by themselves.

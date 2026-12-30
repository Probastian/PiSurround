# Bluetooth

Several phones can be connected at the same time. Each one is a source of its own, and exactly one of them is heard.

## Using it

- **Pair:** in the menu on the device, "Pair Bluetooth". Open for two minutes, or until a phone is paired. The display shows it.
- **Or just pick Bluetooth as the source** while no phone is connected. At the device, with the left knob or a learned remote key, this opens pairing right away.
  In the web interface, Home Assistant and MQTT it only switches over, unless the device is in [debug mode](diagnosis.md): there the web interface and the Home Assistant integration open pairing, too.
  The phone that connects next takes over the choice. If none does, automatic switching returns after the usual time.
- **In range:** a paired phone that is near and has Bluetooth on is on the list of sources without being connected, in the web interface with a dashed edge. Picking it connects it.
  If that fails, the choice falls back. Phones may still connect by themselves, and BlueZ tries again for about two minutes if a connection breaks off.
- **Manage:** in the web interface, Settings > Bluetooth: connect, disconnect, forget. This doesn't need the knob, because it lets nobody new in.
- **Switch:** with automatic switching, the phone that started last is heard, and the one before is paused. A short notification sound doesn't take over.
  If you pick a phone yourself, it is held like every other source, until something else newly starts.
- **Automatic off:** if the phone you picked leaves, TV takes its place. Once the phone is back and plays, it is heard again, also after a restart.
- **The phone deleted the pairing?** Then forget it here as well before pairing again. BlueZ refuses to replace an existing pairing.

On Raspberry Pi OS, `sudo pisurround-pair` opens pairing as well.

## How one phone is picked

`bluealsa` receives the sound of every connected phone and throws away whatever nobody fetches. So a silent phone costs nothing but radio time, and nothing piles up.

1. `control/bluetooth.py` asks BlueZ once a second who is connected and playing. It decides who is heard: the phone picked in `control/sources.py`, else the one that started last.
2. It writes this one address to `/run/pisurround-control/bluetooth`.
3. `tools/pisurround-bluetooth`, which runs as `bluealsa-aplay.service`, runs `bluealsa-aplay` for exactly this address. The old player has ended before the next one starts, and the loopback channel can only be opened once anyway. So two phones are never mixed.

The engine knows only one Bluetooth input and can't tell one phone from the next. So if a phone plays, then TV starts, and then a second phone, it gets the command `started bluetooth`. Otherwise TV would stay.

Without BlueZ, for example after `install.sh --no-bluetooth`, there is no Bluetooth source.

Why not simpler? `bluealsa-aplay --single-audio` does the opposite of what we want: whoever plays first stays, and every other phone gets a pause command. Without that option, whoever opens the channel first wins, and nobody can choose. This is the same in the versions of Ubuntu 24.04 (4.1.1) and Debian 13 (4.3.1).

**Volume:** `bluealsa` applies the volume of each phone by itself. The volume of PiSurround comes on top, for all alike.

**Limits:** Bluetooth allows seven active devices. Long before that, the radio gets tight, above all on the Pi 3, where Wi-Fi shares it. Two or three phones are realistic; more is untested.

## Who is in range?

A normal scan only finds phones whose Bluetooth settings are open at that moment. So `control/nearby.py` calls every absent paired device by its address, one at a time, and asks for its name. A phone with Bluetooth on answers, even while locked. Nothing is connected, and the phone shows nothing.

- **How often:** every 15 seconds per device, every 60 while something plays. Two calls without an answer in a row, and the device is off the list.
- **Never** while a phone plays over Bluetooth, pairs or connects. An absent device keeps the radio busy for five seconds, and on the Pi that radio also does Wi-Fi.
- **No rights needed.** The kernel lets every program send this one command.
- **Not every device answers.** If yours doesn't, connect it from the device itself or under Settings > Bluetooth.

## Security

- **Pairing needs somebody at the device.** The web interface has no password, so the control service refuses to open pairing over the network, no matter what the page shows. Home Assistant and MQTT can't do it either. That also goes for picking Bluetooth as the source.
- **Closed twice.** After two minutes, the program closes pairing, and BlueZ does it by itself if the program is gone.
- **Only devices that send music are let in for good.** A keyboard that is paired isn't trusted, so it can't come back. Input devices over Bluetooth never count as the knobs, whatever they are called. Otherwise a phone could answer questions on the display.
- **No root rights.** Pairing and playing run as the user `pisurround`. Both take no commands; the player takes one address in a fixed format.
- **Names are foreign text.** They are shortened, control characters are removed, and they are never treated as HTML.

### What it doesn't protect against

- **Other devices in your network** can disconnect and forget your phones, and see their names and addresses. They also see which paired phones are in range, so who is at home.
- **Neighbours during the two minutes.** The device has no way to show and compare a number while pairing. Whoever is faster gets in, and pairing closes. Look at the name on the display; if it isn't yours, forget it.
- **A hacked control service** could open pairing, because it is the one that asks for it on behalf of the knob.
- **Debug mode**, see [diagnosis.md](diagnosis.md): then anybody in your network can open pairing.

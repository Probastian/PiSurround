# Diagnosis

For the ready-made image, when there is no display, no network and no hotspot.

## The green light

Wait one minute after switching on. Until then, the light flickers with the card.

| Green light | Meaning |
|---|---|
| never on, or a fixed pattern right from the start | the Pi doesn't start: check the power supply, or write the card again |
| never on, and a light on the network socket blinks every five seconds | the Pi 3 finds no `start.elf` on the first partition and tries to start over the network |
| slow, even blinking | the hotspot is open |
| steady, back to normal after two minutes | connected by Wi-Fi or cable |
| 2 flashes, pause | no Wi-Fi chip found: driver, firmware or power supply |
| 3 flashes, pause | Wi-Fi chip found, but neither hotspot nor connection works |
| 4 flashes, pause | the network helper doesn't answer |
| 5 flashes, pause | the web interface doesn't answer |
| 6 flashes, pause | the sound engine doesn't answer |

The red light should be steady. If it goes out, the voltage is too low.

## The report

1. Put the card into a computer and create an empty file `debug.txt` on the partition `PISURROUND`.
2. Start the Pi and wait at least two minutes. A screen on HDMI shows a short version.
3. Switch off, put the card back into the computer and open `report.txt`.
4. Delete `debug.txt`, or switch debug mode off in the web interface.

The report is renewed 20, 45, 120, 300 and 600 seconds after the diagnosis starts, then no more until the next restart. If it still says "No report yet", the system didn't start far enough.

Cards written before this version have no `report.txt`, and an update doesn't add it. They only have the light and HDMI. Write the card once more to get the report.

## Without display and knobs

If `debug.txt` was there at switching on, everything that otherwise needs somebody at the device works in the web interface:

- [pair Bluetooth](bluetooth.md)
- allow and install [updates](updates.md), from a file and older versions too
- shut down and factory reset, under Settings > Debug mode

"Switch off" on the same page deletes `debug.txt` from the card and ends all of this at once, without a restart. To switch it on again, you need the card.

For a closer look there is SSH, with your public key in a file `authorized_keys` on the same partition.

## Security

- **Debug mode can't be turned on over the network.** Only a file on the card does it, so you need the card in your hands. Whoever has that can read the settings anyway. The web interface doesn't offer the report, because it has no password.
- **While it is on, anybody in your network counts as somebody at the device.** They can pair phones, set up Spotify, have the [microphone](voice.md) send its sound to them, allow updates, install an older version with known flaws, shut down and erase all settings. Paired phones, allowed updates and whoever may listen stay after debug mode is off. Only use it in a network you trust, switch it off afterwards, and check the paired devices, the update settings and where the microphone is connected to.
- **Updates still need a valid signature.** Debug mode only replaces the press on the knob.
- **The web interface can't create the permission.** The service with root rights reads the card and leaves a note in `/run/pisurround-debug`. The web interface can read it, but not create or change it, and looks again at every request. It can only ask for one thing: to switch off. Then `pisurround-debug-off.service` deletes `debug.txt` and, once that is certain, the note.
- **Off by default.** Without `debug.txt`, nothing is written to the card or shown on HDMI, and whatever weakens the protection has to be confirmed at the device. The light only shows the state.
- **Private data stays out.** Network names, passwords, keys, user names, server addresses and the device name are replaced, MAC addresses are cut in half. Networks nearby and the logs of AirPlay, Spotify and Bluetooth are never included, only how long connecting took. If the settings can't be read, private data can't be recognised, so all logs are left out.
- **The card's file system stays intact.** `report.txt` has a fixed size and is overwritten in place. Switching off marks the entries of `debug.txt` as deleted, one byte each. The allocation table and `autoboot.txt` are never written.
- **Few rights.** The service opens no port, runs fixed commands without a shell and has one root capability, for protected files.

**What remains:** recognising private data is never perfect. Have a look at the report before you publish it. SSH gives full access to whoever has the private key; delete `authorized_keys` when you are done.

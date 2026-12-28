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
4. Delete `debug.txt`.

The report is renewed 20, 45, 120, 300 and 600 seconds after the diagnosis starts, then no more until the next restart. If it still says "No report yet", the system didn't start far enough.

Cards written before this version have no `report.txt`, and an update doesn't add it. They only have the light and HDMI. Write the card once more to get the report.

For a closer look there is SSH, with your public key in a file `authorized_keys` on the same partition.

## Security

- **Nothing over the network.** No port, page or password was added. The web interface doesn't offer the report, because it has no password. Only a file on the card turns it on, so you need the card in your hands. Whoever has that can read the settings anyway.
- **Off by default.** Without `debug.txt`, nothing is written to the card or shown on HDMI. The light only shows the state.
- **Private data stays out.** Network names, passwords, keys, user names, server addresses and the device name are replaced, MAC addresses are cut in half. Networks nearby and the logs of AirPlay, Spotify and Bluetooth are never included. If the settings can't be read, private data can't be recognised, so all logs are left out.
- **The card's file system stays intact.** `report.txt` has a fixed size and is overwritten in place. Folder, allocation table and `autoboot.txt` are never written.
- **Few rights.** The service opens no port, runs fixed commands without a shell and has one root capability, for protected files.

**What remains:** recognising private data is never perfect. Have a look at the report before you publish it. SSH gives full access to whoever has the private key; delete `authorized_keys` when you are done.

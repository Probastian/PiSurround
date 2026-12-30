# Spotify

Spotify refuses open-source players such as librespot the keys to its songs. So PiSurround uses **Soloist**, Spotify's own player for devices like this one.
It is closed source and may not be passed on. That is why it isn't in the image: the device loads it directly from Spotify once you have entered your own key.

## Setting it up

You need Spotify Premium and the ready-made image. `install.sh` on Raspberry Pi OS doesn't offer Spotify.

1. In the web interface, open Settings > Spotify and tap "Get a key". That opens [Spotify's page](https://developer.spotify.com/dashboard/soloist).
2. Paste the key and tap "Set up".
3. Confirm at the device with the menu knob. In [debug mode](diagnosis.md) this isn't needed.
4. Once it is loaded (14 MB), choose the device in the Spotify app.

Until then, Spotify isn't on the list of sources. The bin on the same page deletes key, player and login.

## Renewal

Every build of Soloist stops working 90 days after it was made. The device looks for a newer one every two weeks and starts it once Spotify has been silent for ten minutes.
If it was switched off for months, it loads a new one as soon as it is online again. If Spotify ever stops offering Soloist, Spotify on this device ends with the last build.

## Volume

The volume in the Spotify app and the volume of the device are one, in both directions. Soloist runs with
[`--volume-passthrough`](https://developer.spotify.com/documentation/soloist/reference/command-line#volume-passthrough): it plays at full level and only reports the volume, the engine makes it quieter.
The volume ceiling stays the limit, and 0 is mute.

- **Connecting never makes the device louder.** Its volume counts, and the app is told about it.
- **Only while you hear Spotify** does the app change the volume.

## How long connecting takes

Finding the device and starting a song happens between the app, Spotify's servers and Soloist. Soloist has no setting for it. On our side, the Wi-Fi chip stays awake, and the sound server never puts the output to sleep.
The log of the control service says how long it took from the start of the song until you hear it, for example `spotify: heard 0.9 s after connecting`.

## How it works

| Part | User | Does |
|---|---|---|
| `image/pisurround-soloist` | `pisurround-soloist` | keeps the key and the archive in `/data/soloist`, loads and checks it, never runs it |
| `image/pisurround-spotify` | `pisurround-spotify` | unpacks it into memory, runs it with PipeWire and WirePlumber, which pass the sound to the loopback card |
| `control/spotify.py` | `pisurround` | passes the key on, asks for confirmation, reads title, artist and the address of the cover from Soloist on 127.0.0.1 and keeps the volume in step (`volume.py`) |
| `control/covers.py` | `pisurround` | loads the cover from `i.scdn.co`, Spotify's image server, and keeps the last few in memory |

## Security

Nobody outside Spotify can check what Soloist does, and it isn't signed with our key. So:

- **Somebody at the device has to agree** before it is loaded for the first time or gets another key. Removing it is always possible.
- **One server only,** over HTTPS with normal certificate checks. Redirects aren't followed, the size is limited, and only a program for this processor is accepted.
- **Covers** come from one server only as well, over HTTPS, without redirects, up to 3 MB. Only JPEG and PNG are passed on, and the device never decodes them.
- **Locked in.** It runs without any special rights and can only write to its own folder. It can't open the settings, the Wi-Fi password, SSH keys, the update service, D-Bus or the real sound card.
- **It can't replace itself.** Loader and player are different users.
- **The key** is never sent back to the browser, never written to a log or a report, and never part of a command line.

### What it doesn't protect against

- **Crash reports.** If Soloist crashes, it may send a report to Spotify. That is part of the program and can't be switched off here.
- **Spotify itself.** HTTPS proves that the file comes from Spotify's server, not that it is harmless. The player also needs the network, so like every device in your home it can reach the others, and the web interface of PiSurround, which has no password.
- **Listeners in your Wi-Fi while you enter the key.** The web interface has no encryption, so the key crosses your network readable once.
- **Somebody with the memory card.** Key and login are on it unencrypted. Delete them first if you give it away.
- **Other devices in your network** can remove Spotify and see what is playing.

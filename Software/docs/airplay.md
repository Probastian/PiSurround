# AirPlay

AirPlay comes from [Shairport Sync](https://github.com/mikebrady/shairport-sync), in the image version 3.3.8 from Ubuntu 24.04. It speaks AirPlay 1.

## Volume

The slider on the phone and the volume of the device are one. Shairport Sync plays at full level (`ignore_volume_control`), only the engine makes it quieter, and the volume ceiling stays the limit.

- **Connecting never changes the device.** Its volume counts, and the phone is told about it.
- **Phone to device:** Shairport Sync reports every change together with the titles. The bottom of the slider is mute. Only the source you hear can change the volume.
- **Device to phone:** goes through the phone's remote control. Macs and older iPhones take a value.
  [iOS 27 ignores it](https://github.com/mikebrady/shairport-sync/issues/2339), but still knows "louder" and "quieter", so its slider moves in its own 16 steps until it fits.
- **If a phone can't be told,** what counts is how far its slider moves, not where it is. Up never further than your finger, down in proportion, so both reach zero together. Nothing jumps.

With `install.sh`, Raspberry Pi OS brings Shairport Sync 4. It [doesn't report mute](https://github.com/mikebrady/shairport-sync/blob/4.3.2/player.c#L3377) with this setting, so there the bottom of the slider only means very quiet.

## How long connecting takes

| Part | Time | Can it be changed? |
|---|---|---|
| Wi-Fi chip asleep | slower answers, not measured here | yes: it stays awake now. The kernel [lets it sleep by default](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/net/wireless/Kconfig#L159) |
| Another phone still connected | "busy", up to 2 minutes if it just left | yes: whoever connects last is heard (`allow_session_interruption`) |
| Buffer of AirPlay | about 2 s | no: the phone asks for it, [usually 88200 samples](https://github.com/mikebrady/shairport-sync/blob/3.3.8/player.c#L1084). It is what evens out the Wi-Fi. Videos take it into account |

The log of the control service says for every connection how long it took, for example `airplay: heard 2.6 s after connecting, first data after 0.4 s`. It is part of the [report](diagnosis.md), together with the power saving of the Wi-Fi chip.

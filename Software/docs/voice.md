# Voice

With a USB microphone, the device becomes a voice satellite of Home Assistant: say the wake word, ask, and the answer comes from the speakers.
**Not tried with a real microphone yet.** The way of the sound is tested with a simulated one.

## Setting it up

You need the PiSurround integration, and in Home Assistant an assistant with wake word, speech-to-text and text-to-speech
([how to](https://www.home-assistant.io/voice_control/)).

1. Plug the microphone into a USB port of the Pi. It appears under Settings > Voice in the web interface.
2. In Home Assistant: Settings > Devices & services > PiSurround > Configure.
3. Press the menu knob while the display shows the same number as Home Assistant. In [debug mode](diagnosis.md) this isn't needed.

Home Assistant then has a satellite for announcements and questions, and two selects: which assistant answers, and how long a pause ends the question.

## How it works

| Part | Does |
|---|---|
| `control/voice.py` | records with `arecord` (16 kHz, mono), holds silence back, lowers the music while you speak, passes answers to the engine |
| `assist_satellite.py` in the integration | runs the assistant of Home Assistant, converts answers with its ffmpeg to what the engine plays |

One WebSocket connection, opened by Home Assistant, carries all of it (`/api/voice/stream`). There is no further open port.
We don't use the Wyoming protocol: it would need a second port, has no login, and the satellite would be a second device.

**Wake word:** Home Assistant looks for it. The device only sends when something is louder than the room has been lately, from half a second before
until one and a half seconds after. During a question everything is sent, for at most 30 seconds. While the device speaks, nothing is sent.

## Privacy and security

The web interface has no password, so anyone in your network reaches it. For the microphone, that isn't enough protection:

- **Off by default.** Nothing records until somebody at the device agrees. The same goes for turning it on again later in the web interface.
- **Off at once,** for anybody: in the web interface, in the menu, or by pulling the plug.
- **One listener.** When Home Assistant is set up, it gets a random key, which counts only after the press on the knob. Without it there is no sound, not even in debug mode.
  Setting up another Home Assistant or "Disconnect" makes the old key worthless. The device only keeps a checksum of it.
- **Always visible.** While sound leaves the device, a microphone is on the display and lights up on the home page of the web interface.
- **Nothing is kept.** The device writes no sound and no text to the card or the log.
- **Few rights.** The service can open USB microphones, but not the sound card, the TV input or the music.

### What it doesn't protect against

- **Listeners in your network.** The connection isn't encrypted. Whoever can read along there gets the sound, and the key with it.
- **Debug mode, and `updates.txt` for one hour.** Then nobody has to press the knob: anybody in your network can set up a listener of their own.
  Settings > Voice shows the address the sound goes to. Afterwards, disconnect and set up again if you aren't sure.
- **Going back to an older version.** It gets back the settings it had, and with them whoever was allowed to listen then. Check Settings > Voice afterwards.
- **The level.** Everybody in the network can see how loud it is at the microphone, and whether somebody is talking to the assistant. Not what is said.
- **Home Assistant.** What it does with the sound is up to the assistant you choose, for example a cloud service.
- **Somebody at the device,** who can agree to anything.

## Loud music

The microphone hears the speakers too, and there is no echo cancellation. Expect it to work well when it is quiet and badly when it is loud:
as soon as the music is louder at the microphone than your voice, the wake word is missed. Music also keeps the connection open, about 32 kB a second.
Once the wake word was heard, the music gets 15 dB quieter.

What helps, in this order: put the microphone close to your seat and away from the speakers, or use a conference microphone with several capsules that points its
hearing at voices. One with built-in echo cancellation only cancels what it plays itself, so it can't remove our speakers.

## Not there yet

- **Wake word on the device.** Realistic: Home Assistant's [Linux Voice Assistant](https://github.com/OHF-Voice/linux-voice-assistant) does it and recommends at least a Pi 3
  with a microphone array. It needs TensorFlow Lite and models in the image. Then sound would leave the device only after the wake word.
- **Echo cancellation** with the six channels the engine plays as a reference.
- **Timers,** and interrupting an answer by voice.

## Troubleshooting

- **"Choose an assistant with a wake word":** Home Assistant refused. The reason is in its log.
- **Sound drops out since the microphone is there:** the ports of a Pi 3 share one USB connection. Try another port or a microphone with less data (16 kHz, mono).
- **The microphone isn't listed:** only USB microphones are, not Bluetooth and not boards on the pins.

# Room and measuring with the phone

## The drawing

"Settings", "Room": drag the speakers and your seat, or type distances. Every line can be tapped.

- **Distance to your seat:** the speaker moves along the line to you, everything else stays.
- **Front left to front right, rear left to rear right:** both move by the same amount.
- **Any other pair:** the speaker you have selected moves; in the overview it is the second one named.
- If a distance doesn't fit, the page says how much does and offers to enlarge the room.
- Left and right snap into symmetry while dragging. Arrow keys move by 10 cm, with Shift by 1 cm.

From the drawing come the delay and, if switched on, the level of every speaker.

## Measuring

Every speaker plays a rising tone, the phone records it at your seat. Front left plays a second time at the end, half as loud.

| Result | From |
|---|---|
| Delay | arrival time of the direct sound, 700 Hz to 7 kHz |
| Level | average from 400 Hz (or twice the crossover, if higher) to 6 kHz |
| Swapped plus and minus | compared with the other speakers. Only reported when it is clear |
| Subwoofer delay and polarity | position at which it adds up best with the front speakers around the crossover, starting from the drawing |
| Subwoofer level | compared with the front speakers next to the crossover |
| Booming | narrow peaks below 300 Hz, lowered by 6 dB at most. Dips are left alone |

It is a proposal. Nothing changes until you tap "Apply", and the drawing, your levels and your equalizer stay as they are.
Afterwards you can listen without it for 30 seconds, switch it off, or go back to the previous result.

**Limits.** One microphone hears differences, not distances: for metres, measure one speaker with a tape. Phone microphones are
not calibrated, so there is no "perfect curve". Subwoofer values are approximate. If the crossover changes, measure again.

### With the phone's browser

Browsers only allow the microphone on https pages. So while you measure, the device opens a second page on port 8443. Its certificate is
made on the device, so the browser shows a warning:

- **iPhone, Safari:** "Show Details", "visit this website", then allow the microphone.
- **Android, Chrome:** "Advanced", "Proceed to ...", then allow the microphone.

The page only offers measuring and closes after 20 minutes without use. The key is in `/var/lib/pisurround/tls`, readable only by the control
service. You don't have to install or trust anything permanently.

### With the recorder app

Works without the warning: start recording, tap "Play tones", stop, choose the file. The browser converts it to WAV before sending it.
Record lossless if you can, without noise reduction.

### Safety

- The tone starts at -36 dB, never exceeds your volume ceiling, and has a fixed limit of -12 dB in the engine (-16 dB from the page).
- Small speakers get nothing far below the crossover, and at least nothing below 80 Hz. The crossover filter is active as well.
- The sound belongs to one connection. If the phone disappears, it stops within a second.
- The recording is analysed in memory and never written to the card.

### If it is rejected

| Message | Reason |
|---|---|
| too quiet, too much noise | less than about 7 dB between tone and noise |
| distorted | overtones above -20 dB. Repeat more quietly |
| phone changed its level | the second, quieter tone wasn't 6 dB quieter in the recording |
| phone moved | first and last tone from the same speaker don't match |
| not complete | tones missing at the start or the end |

### How exact

In simulated rooms (reflections up to second order, reverb, noise, phone clock 100 ppm off): distances within 1 cm, level differences within
0.3 dB. Not tried in a real room yet; expect a few centimetres and 1 to 2 dB there. The recognisable limits are in `tests/test_calibration.py`.

## For developers

- `engine/sweep.h`: the signal, shared by engine and analysis
- `engine/analyze.c`: `pisurround-analyze RATE CROSSOVER < pcm` prints raw values as JSON. About half a second on a PC
- `control/calibration.py`: judges them and builds the proposal
- `control/measuring.py`: playback, upload, https page
- `demo/synthroom.py`: the invented room. In the demo, the measuring page has a button "Simulate a recording"
- Engine commands: `measure start DB`, `measure`, `measure stop`, `corr CH BAND ON HZ DB Q`, `corroff 0|1`

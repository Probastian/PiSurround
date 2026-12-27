"""Demo: what a phone would record in an invented living room. The speakers stand a little differently than in the drawing,
the subwoofer is too loud, the room booms, and one cable is swapped, so there is something to find.
  simulate.py OFFLINE_TOOL CROSSOVER LEVEL SPOT ROOM_JSON > recording.wav"""
import json, subprocess, sys, tempfile
import numpy as np
import synthroom
tool, xover, level, spot, room = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4]), json.loads(sys.argv[5])
with tempfile.NamedTemporaryFile() as f:
    subprocess.run([tool, "measure", xover, f.name], check=True); signal = np.fromfile(f.name, "<f4").reshape(-1, 6)
rng = np.random.default_rng(7); w, d = room["width"], room["depth"]
def near(p, by): return [float(np.clip(p[0] + rng.uniform(-by, by), .1, w - .1)), float(np.clip(p[1] + rng.uniform(-by, by), .1, d - .1))]
speakers = {c: near(p, .18) for c, p in room["speakers"].items()}; seat = room["listener"] if spot == 0 else near(room["listener"], .1 + .3 * min(spot, 2))
y = synthroom.record(signal, {**room, "speakers": speakers, "listener": seat}, gains={"FR": -2, "LFE": 5}, reversed_=("RL",), mode=(52, 9, 5), drift_ppm=23, noise_db=-66, level=.35 * 10 ** ((level + 36) / 20), seed=11 + spot)
sys.stdout.buffer.write(synthroom.wav(y))

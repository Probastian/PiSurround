#!/usr/bin/env python3
"""Instead of arecord: a quiet room, and loud sound while the file FAKE_LOUD exists. Writes in real time, like a microphone."""
import array, os, random, sys, time
r = random.Random(1); open(os.environ["FAKE_ARGS"], "a").write(" ".join(sys.argv[1:]) + "\n")
while True:
    a = 8000 if os.path.exists(os.environ["FAKE_LOUD"]) else 20
    sys.stdout.buffer.write(array.array("h", (r.randint(-a, a) for _ in range(1600))).tobytes()); sys.stdout.buffer.flush(); time.sleep(.02)

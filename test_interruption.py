"""Interruptions en rafale, son nul. Un plantage natif donne un code de sortie non nul."""
import random, threading, time
import numpy as np
import jarvis as j
v = j.Voix.__new__(j.Voix)
v.file, v.parle, v.tour = j.queue.Queue(), False, 0
v.synthese = type("S", (), {"sample_rate": 44100})()
v.synthetiser = lambda t: np.zeros(44100, np.float32)
threading.Thread(target=v._lire, daemon=True).start()
def couper():
    for _ in range(60):
        time.sleep(random.random() * .1); v.taire()
fils = [threading.Thread(target=couper) for _ in range(4)]
[f.start() for f in fils]
for _ in range(60):
    v.dire("a. b."); time.sleep(random.random() * .1)
[f.join() for f in fils]
v.taire(); time.sleep(.5)
assert not v.parle
print("interruptions ok")

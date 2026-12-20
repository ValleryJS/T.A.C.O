"""Reproduce the original SENTINEL supplemental tone pack (not real aircraft audio)."""
import math, struct, wave
from pathlib import Path
folder=Path(__file__).resolve().parents[1]/'sounds'/'sentinel';folder.mkdir(exist_ok=True)
for name, freqs in {'hull_critical':[620,910,620], 'shield_critical':[890,650], 'oxygen_critical':[1200,850,1200], 'health_critical':[520,750,980]}.items():
    data=[];rate=24000
    for f in freqs:
        for i in range(int(rate*.19)):
            env=min(1,i/160,(rate*.19-i)/160)
            data.append(int(9500*env*math.sin(2*math.pi*f*i/rate)))
        data += [0]*int(rate*.10)
    with wave.open(str(folder/(name+'.wav')),'wb') as w:
        w.setparams((1,2,rate,0,'NONE','not compressed'));w.writeframes(struct.pack('<'+'h'*len(data),*data))

# Original, rising three-pulse avionics confirmation. Not sampled or copied from
# any aircraft or game. Short, lightly harmonic pulses with click-free envelopes.
rate = 24000
data = [0] * int(rate * .015)
for frequency, duration in [(485, .135), (655, .135), (865, .165)]:
    n = round(rate * duration)
    for i in range(n):
        envelope = min(1, i / (rate * .008), (n - 1 - i) / (rate * .018))
        phase = 2 * math.pi * frequency * i / rate
        signal = .84 * math.sin(phase) + .13 * math.sin(2 * phase) + .03 * math.sin(3 * phase)
        data.append(round(12000 * envelope * signal))
    data += [0] * round(rate * .075)
with wave.open(str(folder / 'pilot_online.wav'), 'wb') as w:
    w.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
    w.writeframes(struct.pack('<' + 'h' * len(data), *data))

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

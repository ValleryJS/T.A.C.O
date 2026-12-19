"""Build faster, tighter variants of the CC BY 4.0 TurboSock SC Betty WAVs.

Requires FFmpeg on PATH only when rebuilding these assets; the app plays the
prebuilt offline WAVs. Preserve pitch via atempo and leave the originals intact.
"""
from pathlib import Path
import subprocess
import wave
import numpy as np

ROOT = Path(__file__).resolve().parents[1] / 'sounds'
OUT = ROOT / 'sentinel' / 'urgent'
OUT.mkdir(parents=True, exist_ok=True)

for name, tempo in {'pull_up': 1.24, 'terrain': 1.14, 'sink_rate': 1.16,
                    'chaff_flares': 1.16, 'primary_drives_critical': 1.12}.items():
    # Trim trailing silence, preserve articulation/formants and keep the peak bounded.
    filters = (f'atempo={tempo},areverse,silenceremove=start_periods=1:'
               'start_duration=0.025:start_threshold=-42dB,areverse,'
               'acompressor=threshold=0.14:ratio=2:attack=4:release=45:makeup=1.4,'
               'alimiter=limit=0.89:level=false:latency=true,apad=pad_dur=0.035')
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i',
                    str(ROOT / (name + '.wav')), '-af', filters, '-ar', '24000',
                    '-ac', '1', '-c:a', 'pcm_s16le', str(OUT / (name + '.wav'))], check=True)
    # Match the original pack's 0.9 peak, rather than making urgent speech quieter.
    output = OUT / (name + '.wav')
    with wave.open(str(output), 'rb') as wav:
        params = wav.getparams()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2').astype(np.float64)
    peak = np.max(np.abs(samples))
    if peak:
        samples *= 0.9 * 32767 / peak
    with wave.open(str(output), 'wb') as wav:
        wav.setparams(params)
        wav.writeframes(np.rint(samples).astype('<i2').tobytes())

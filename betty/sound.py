"""Sound output.

TWO LAYERS (MixerPlayer, the normal one):
  background layer - the looping warnings (missile, lock). One at a time.
  voice layer      - the callouts ("PULL UP", "Chaff, flares", ...). One at a time.
  Both play together, so a callout talks OVER the missile warning instead of cutting it off.
  Uses the 'sounddevice' package (installed by Install.bat) and mixes the sound itself.

FALLBACK (WinsoundPlayer): if the mixer can't start (no audio device, package missing),
  SC Betty uses Windows' built-in player. It can only play one sound at a time, so a
  callout briefly stops the loop, and the loop restarts afterwards.

If a sound file is missing, a beep is played instead and the problem is logged once.
"""
from .personalization import bus
import logging
import math
import os
import struct
import threading
import wave
from collections import OrderedDict, deque

log = logging.getLogger("betty")

try:
    import winsound
except ImportError:          # not on Windows (e.g. someone runs the tests elsewhere)
    winsound = None


def wav_seconds(path):
    """Length of a WAV file in seconds (0.5 if it can't be read)."""
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return 0.5


def make_beep(path, freq=1000, seconds=0.35, rate=22050):
    """Write a simple beep WAV, used when an alert's own sound is missing."""
    n = int(seconds * rate)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            env = min(1.0, i / 200, (n - i) / 200)          # short fade so it doesn't click
            frames += struct.pack("<h", int(12000 * env * math.sin(2 * math.pi * freq * i / rate)))
        frames += b"\x00\x00" * int(0.15 * rate)           # gap, so a looping beep is beep-beep-beep
        w.writeframes(bytes(frames))


class BasePlayer:
    """What the engine sees:
        loop_name   - the background loop playing now (or None)
        voice_name  - the last callout started (or None)
        voice_busy(now) - is a callout still talking?
    """

    def __init__(self):
        self.loop_name = None
        self.voice_name = None
        self.voice_until = 0.0
        self.volumes = {}          # alert -> 1.0 = normal, 2.0 = twice as loud (set by the UI)
        self.mutes = set()         # muted alerts: silent, and they don't block other callouts
        self.bus_gains = {}
        self.profile_gains = {}
        self.master = 1.0          # master volume for everything (the window's Master slider)

    def set_volume(self, name, volume):
        self.volumes[name] = max(0.0, float(volume))

    def set_mute(self, name, muted):
        if muted:
            self.mutes.add(name)
        else:
            self.mutes.discard(name)

    def set_master(self, volume):
        self.master = max(0.0, float(volume))

    def gain(self, name):
        return 0.0 if name in self.mutes else (self.volumes.get(name, 1.0) * self.master *
            self.bus_gains.get(bus(name),1.0) * self.profile_gains.get(bus(name),1.0))

    def voice_busy(self, now):
        return self.voice_name is not None and now < self.voice_until

    def stop_voice(self):
        """Clear only the spoken callout, leaving the background warning intact."""
        self.voice_name, self.voice_until = None, 0.0

    def update(self, now):
        """Called every engine tick. Only the single-channel fallback needs it."""


class FakePlayer(BasePlayer):
    """Plays nothing; remembers what it was asked to do. Used by tests and silent replays."""

    def __init__(self, seconds=1.0, history_limit=None):
        super().__init__()
        self.seconds = seconds
        self.calls = [] if history_limit is None else deque(maxlen=history_limit)
        self.files = [] if history_limit is None else deque(maxlen=history_limit)                       # what each "play" would have said

    def play_once(self, name, filename, now):
        if self.gain(name)<=0:
            return
        self.calls.append((now, "play", name))
        self.files = getattr(self, "files", [])
        self.files.append(filename)
        self.voice_name, self.voice_until = name, now + self.seconds

    def loop(self, name, filename, now):
        self.calls.append((now, "loop", name))
        self.loop_name = name

    def stop_loop(self):
        self.calls.append((None, "stop", self.loop_name))
        self.loop_name = None

    def stop(self):
        self.calls.append((None, "stop", self.loop_name))
        self.loop_name = self.voice_name = None


class _FilePlayer(BasePlayer):
    """Shared: find the sound file (or the beep), remember clip lengths."""

    def __init__(self, folder, cache_folder):
        super().__init__()
        self.folder = folder
        os.makedirs(cache_folder, exist_ok=True)
        self.beep = os.path.join(cache_folder, "fallback_beep.wav")
        if not os.path.exists(self.beep):
            make_beep(self.beep)
        self.warned = set()
        self.lengths = {}

    def _file(self, filename):
        path = os.path.join(self.folder, filename)
        if os.path.isfile(path):
            return path
        if filename not in self.warned:
            self.warned.add(filename)
            log.warning("sound file missing: %s - playing a beep instead", path)
        return self.beep

    def _length(self, path):
        if path not in self.lengths:
            self.lengths[path] = wav_seconds(path)
        return self.lengths[path]


# ----------------------------------------------------------------------------- mixer
def load_clip(path, rate):
    """Read a WAV (8/16/24/32-bit PCM) into a float array of shape (frames, 2) at `rate` Hz."""
    import numpy as np
    with wave.open(path, "rb") as w:
        ch, sw, src_rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 2:
        a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        a = v.astype(np.float32) / (1 << 23)
    elif sw == 4:
        a = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    else:
        raise ValueError(f"unsupported sample width {sw}")
    a = a.reshape(-1, ch)
    if ch == 1:
        a = np.repeat(a, 2, axis=1)                    # mono -> both ears
    elif ch > 2:
        a = a[:, :2]
    if src_rate != rate and len(a) > 1:                # simple resample to the device's rate
        n_out = int(round(len(a) * rate / src_rate))
        x_old = np.arange(len(a))
        x_new = np.linspace(0, len(a) - 1, n_out)
        a = np.stack([np.interp(x_new, x_old, a[:, c]) for c in range(2)], axis=1)
    return np.ascontiguousarray(a, dtype=np.float32)


def _fastest_output(sd):
    """Windows' default speakers/headset, through WASAPI if possible.
    WASAPI is the low-delay route (measured 22 ms vs 91 ms for the default MME route
    on the RODECaster, 2026-11-28). Falls back to the plain default device."""
    for api in sd.query_hostapis():
        if "WASAPI" in api["name"] and api["default_output_device"] >= 0:
            return api["default_output_device"]
    return None


def output_devices(sd=None):
    """Stable display key (host API + device name), only stereo-capable output endpoints."""
    if sd is None:
        import sounddevice as sd
    apis=sd.query_hostapis()
    result={}
    duplicates=set()
    for i,dev in enumerate(sd.query_devices()):
        if dev['max_output_channels']<2:continue
        key=f"{apis[dev['hostapi']]['name']} | {dev['name']}"
        if key in result:duplicates.add(key)
        result[key]=i
    for key in duplicates:result.pop(key) # ambiguous names: do not silently select wrong device
    return result


def resolve_output(sd,key):
    if key=='System default':return _fastest_output(sd)
    devices=output_devices(sd)
    if key not in devices:raise ValueError('Selected playback device is not available. Refresh the list or choose System default.')
    return devices[key]


class MixerPlayer(_FilePlayer):
    """Two-layer player: background loop + voice on top. start_stream=False = no audio device
    (used by the tests, which call render() directly)."""

    def __init__(self, folder, cache_folder, loop_volume=1.0, voice_volume=1.0, start_stream=True,
                 rate=None, output="System default", cache_limit_bytes=24*1024*1024):
        super().__init__(folder, cache_folder)
        import numpy as np
        self.np = np
        self.loop_volume = loop_volume
        self.voice_volume = voice_volume
        self.clips = OrderedDict()  # filename -> (resolved path, clip)
        self.cache_limit_bytes=max(0,int(cache_limit_bytes))
        self.cache_bytes=0
        self.pinned=set()
        self.underflows=0
        self.lock = threading.Lock()
        self.loop_clip = None
        self.loop_pos = 0
        self.voice_clip = None
        self.voice_pos = 0
        self.stream = None
        if start_stream:
            import sounddevice as sd
            device = resolve_output(sd,output)
            info = sd.query_devices(device)
            self.rate = int(rate or info["default_samplerate"])
            self.stream = sd.OutputStream(device=device, samplerate=self.rate, channels=2, dtype="float32",
                                          latency="low", callback=self._callback)
            try:self.stream.start()
            except Exception:
                self.stream.close();raise
            log.info("sound: two-layer mixer on '%s' (%s) at %d Hz, %.0f ms output delay",
                     info["name"], sd.query_hostapis(info["hostapi"])["name"], self.rate,
                     self.stream.latency * 1000)
        else:
            self.rate = int(rate or 48000)

    def _clip(self, filename):
        if filename in self.clips:
            self.clips.move_to_end(filename)
            return self.clips[filename]
        path = self._file(filename)
        clip = load_clip(path, self.rate)
        # Never evict active buffers (the mixer owns references even after eviction).
        # Pin the warmed critical set; cache other clips only within the byte budget.
        if clip.nbytes <= self.cache_limit_bytes:
            while self.cache_bytes + clip.nbytes > self.cache_limit_bytes:
                victim=next((key for key in self.clips if key not in self.pinned),None)
                if victim is None:break
                self.cache_bytes -= self.clips.pop(victim)[1].nbytes
            if self.cache_bytes + clip.nbytes <= self.cache_limit_bytes:
                self.clips[filename]=(path,clip);self.cache_bytes+=clip.nbytes
        return path, clip

    def preload(self, filenames):
        """Warm short, critical warnings before live telemetry; retain them within the cap."""
        for filename in filenames:
            try:
                self._clip(filename)
                if filename in self.clips:self.pinned.add(filename)
            except (OSError,ValueError,EOFError,wave.Error):
                log.warning("could not preload a warning sound: %s",filename)

    # ---- engine-facing
    def loop(self, name, filename, now):
        _, clip = self._clip(filename)
        with self.lock:
            self.loop_clip, self.loop_pos = clip, 0
            self.loop_name = name

    def stop_loop(self):
        with self.lock:
            self.loop_clip = None
            self.loop_name = None

    def play_once(self, name, filename, now):
        if self.gain(name)<=0:
            return                     # muted: say nothing, and don't block other callouts
        if isinstance(filename, (list, tuple)):          # a sentence: clips back to back
            clip = self.sentence(filename)
        else:
            _, clip = self._clip(filename)
        with self.lock:
            self.voice_clip, self.voice_pos = clip, 0
            self.voice_name, self.voice_until = name, now + len(clip) / self.rate

    def stop_voice(self):
        with self.lock:
            self.voice_clip = None
        super().stop_voice()

    def stop(self):
        with self.lock:
            self.loop_clip = self.voice_clip = None
        self.loop_name = self.voice_name = None

    def close(self):
        # Detach under the mixer lock so recovery and app shutdown cannot close
        # the same PortAudio stream concurrently. Do not hold it across driver I/O.
        with self.lock:
            stream,self.stream=self.stream,None
            self.loop_clip=self.voice_clip=None
            self.loop_name=self.voice_name=None
        if stream is not None:
            try:stream.stop()
            finally:stream.close()

    def sentence(self, filenames, gap_s=0.08):
        """Join several clips with a short pause: 'Size 2' + 'Tarantula' + 'INOP'."""
        np = self.np
        gap = np.zeros((int(gap_s * self.rate), 2), np.float32)
        parts = []
        for f in filenames:
            parts += [self._clip(f)[1], gap]
        return np.concatenate(parts[:-1]) if parts else gap

    # ---- the actual mixing (runs on the audio thread)
    def render(self, frames):
        out = self.np.empty((frames, 2), self.np.float32)
        self.render_into(out)
        return out

    def render_into(self, out):
        """Write directly into the PortAudio buffer; no extra per-callback array or copy."""
        np=self.np;frames=len(out)
        out.fill(0)
        with self.lock:
            if self.loop_clip is None and self.voice_clip is None:
                return  # silent callback avoids clipping and allocating
            if self.loop_clip is not None and len(self.loop_clip):
                clip, pos, filled = self.loop_clip, self.loop_pos, 0
                while filled < frames:                   # wrap around to the start
                    take = min(frames - filled, len(clip) - pos)
                    np.multiply(clip[pos:pos + take], self.loop_volume * self.gain(self.loop_name), out=out[filled:filled + take])
                    filled += take
                    pos = (pos + take) % len(clip)
                self.loop_pos = pos
            if self.voice_clip is not None:
                clip, pos = self.voice_clip, self.voice_pos
                take = min(frames, len(clip) - pos)
                out[:take] += clip[pos:pos + take] * (self.voice_volume * self.gain(self.voice_name))
                self.voice_pos = pos + take
                if self.voice_pos >= len(clip):
                    self.voice_clip = None
        np.clip(out, -1.0, 1.0, out=out)               # never overload the output

    def _callback(self, outdata, frames, time_info, status):
        if status is not None and getattr(status,"output_underflow",False):self.underflows+=1
        self.render_into(outdata)


# ----------------------------------------------------------------------------- fallback
class WinsoundPlayer(_FilePlayer):
    """Windows' built-in player: ONE sound at a time. A callout interrupts the loop, which
    restarts when the callout has finished (see update())."""

    def __init__(self, folder, cache_folder):
        super().__init__(folder, cache_folder)
        self._loop_file = None
        self._loop_sounding = False

    def play_once(self, name, filename, now):
        if self.gain(name)<=0:
            return
        if isinstance(filename, (list, tuple)):          # a sentence: join into one temporary WAV
            path = self._sentence_file(filename)
        else:
            path = self._file(filename)
        if winsound:
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        self._loop_sounding = False
        self.voice_name, self.voice_until = name, now + self._length(path)

    def _sentence_file(self, filenames):
        import numpy as np
        rate = 22050
        gap = np.zeros((int(0.08 * rate), 2), np.float32)
        parts = []
        for f in filenames:
            parts += [load_clip(self._file(f), rate), gap]
        data = np.clip(np.concatenate(parts[:-1]), -1, 1)
        out = os.path.join(os.path.dirname(self.beep), "sentence.wav")
        with wave.open(out, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((data * 32767).astype("<i2").tobytes())
        self.lengths.pop(out, None)
        return out

    def loop(self, name, filename, now):
        self.loop_name, self._loop_file = name, self._file(filename)
        self._loop_sounding = False
        self.update(now)

    def stop_loop(self):
        if self._loop_sounding and winsound:
            winsound.PlaySound(None, 0)
        self.loop_name, self._loop_file, self._loop_sounding = None, None, False

    def update(self, now):
        if self.loop_name in self.mutes:
            if self._loop_sounding and winsound:
                winsound.PlaySound(None, 0)
            self._loop_sounding = False
            return
        if self.loop_name and not self._loop_sounding and not self.voice_busy(now):
            if winsound:
                winsound.PlaySound(self._loop_file, winsound.SND_FILENAME | winsound.SND_ASYNC
                                   | winsound.SND_LOOP | winsound.SND_NODEFAULT)
            self._loop_sounding = True

    def stop_voice(self):
        if not self._loop_sounding and winsound:
            winsound.PlaySound(None, 0)
        super().stop_voice()

    def stop(self):
        if winsound:
            winsound.PlaySound(None, 0)        # stops whatever winsound is playing
        self.loop_name = self.voice_name = self._loop_file = None
        self._loop_sounding = False


def check_sounds(folder, settings):
    """List which alert sound files are missing - printed at start-up."""
    missing = [a["sound"] for a in settings["alerts"].values()
               if a.get("enabled", True) and not os.path.isfile(os.path.join(folder, a["sound"]))]
    return missing

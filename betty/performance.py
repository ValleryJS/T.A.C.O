"""Local-only lightweight process and telemetry diagnostics, sampled on demand."""
import math
import time


class Metrics:
    def __init__(self):
        self.previous=None
        self.process=None

    def sample(self,c):
        now=time.monotonic();cpu=time.process_time();percent=None
        if self.previous is not None:
            wall=now-self.previous[0]
            if wall>0:percent=max(0.0,100*(cpu-self.previous[1])/wall)
        self.previous=(now,cpu)
        ram=None
        try:
            if self.process is None:
                import psutil
                self.process=psutil.Process()
            ram=self.process.memory_info().rss/(1024*1024)
        except Exception:pass
        conn=c.conn;stream=getattr(c.player,'stream',None);latency=None
        try:
            if stream is not None and stream.active:
                value=float(stream.latency)*1000
                if math.isfinite(value) and value>=0:latency=value
        except Exception:pass
        return {'cpu_percent':percent,'ram_mib':ram,'mode':c.mode,
            'telemetry_hz':conn.fps() if conn else None,
            'received':conn.frame_count if conn else 0,'dropped':conn.dropped if conn else 0,
            'queued':conn.frames.qsize() if conn else 0,'processed':getattr(c,'processed_frames',0),
            'stale':getattr(c,'stale_frames',0),'processing_lag_ms':getattr(c,'processing_lag_ms',None) if conn else None,
            'audio_latency_ms':latency,'audio_underflows':getattr(c.player,'underflows',None),
            'cache_mib':getattr(c.player,'cache_bytes',0)/(1024*1024)}

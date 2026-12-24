"""Read-only localhost gRPC connector; no game commands or memory access."""
import logging
import queue
import threading
import time
from collections import deque
import grpc
from google.protobuf.json_format import MessageToDict
from .config import LOCAL_HOSTS
from .schema import SERVICE

log = logging.getLogger('betty')


def frame_to_dict(msg):
    return MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)


class TelemetryConnection:
    def __init__(self, schema, host='127.0.0.1', port=2942, retry_s=3.0, passphrase='', require_auth=False):
        if host not in LOCAL_HOSTS:
            raise ValueError('SENTINEL only connects to this PC (127.0.0.1)')
        if schema.method_path != f'/{SERVICE}/TelemetryStream':
            raise RuntimeError('SENTINEL is read-only')
        if not 1 <= int(port) <= 65535:
            raise ValueError('Invalid port')
        if require_auth and not passphrase.strip():
            raise ValueError('Enter the telemetry passphrase from Options > Comms.')
        if any(ord(c) < 32 or ord(c) > 126 for c in passphrase):
            raise ValueError('Passphrase must contain printable ASCII characters.')
        self.schema, self.target = schema, f'{"[::1]" if host == "::1" else host}:{port}'
        self.retry_s = max(1.0, float(retry_s))
        self._metadata = (('authorization', 'Bearer '+passphrase.strip()),) if passphrase.strip() else ()
        self.frames = queue.Queue(maxsize=40)
        self.status, self.detail = 'WAITING', 'Waiting for local game telemetry'
        self.frame_count, self.dropped = 0, 0
        self._times = deque(maxlen=400)
        self._times_lock = threading.Lock()
        self._stop = threading.Event()
        self._channel = None
        self._stream = None
        self._stream_activity = 0.0
        self._thread = threading.Thread(target=self._run, name='telemetry', daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._channel is not None:
            self._channel.close()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)
        self._metadata = ()
        self.status = 'STOPPED'

    def check_stalled(self,now=None):
        # A silent but open gRPC stream may never raise an error. Cancel only
        # that call after a generous quiet interval; the existing worker retries.
        now=time.monotonic() if now is None else now
        call=self._stream
        if call is not None and not self._stop.is_set() and now-self._stream_activity>=20:
            self._stream_activity=now
            self.status,self.detail='RECONNECTING','Telemetry stream silent; reconnecting automatically'
            call.cancel()
            return True
        return False

    def fps(self, now=None):
        now = time.time() if now is None else now
        with self._times_lock:
            while self._times and now-self._times[0] > 3:
                self._times.popleft()
            return len(self._times)/3.0

    def get(self, timeout):
        try:
            return self.frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def _run(self):
        while not self._stop.is_set():
            self.status, self.detail = 'WAITING', 'Waiting for local game telemetry'
            channel = grpc.insecure_channel(self.target, options=(('grpc.enable_http_proxy', 0),))
            self._channel = channel
            try:
                grpc.channel_ready_future(channel).result(timeout=2)
                if self._stop.is_set():
                    break
                self.status, self.detail = 'CONNECTING', 'Opening telemetry stream'
                stream = channel.unary_stream(self.schema.method_path, request_serializer=self.schema.Request.SerializeToString, response_deserializer=self.schema.Response.FromString)
                call=stream(self.schema.Request(), metadata=self._metadata)
                self._stream_activity=time.monotonic();self._stream=call
                for msg in call:
                    if self._stop.is_set():
                        break
                    t = time.time();self._stream_activity=time.monotonic()
                    self.status, self.detail = 'CONNECTED', 'Receiving telemetry frames'
                    self.frame_count += 1
                    with self._times_lock:
                        self._times.append(t)
                    item = (t, frame_to_dict(msg))
                    try:
                        self.frames.put_nowait(item)
                    except queue.Full:
                        try:
                            self.frames.get_nowait()
                            self.dropped += 1
                        except queue.Empty: pass
                        self.frames.put_nowait(item)
            except grpc.FutureTimeoutError:
                pass
            except grpc.RpcError as e:
                if self._stop.is_set():
                    break
                if e.code() in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.PERMISSION_DENIED):
                    self.status, self.detail = 'AUTH REQUIRED', 'Passphrase rejected. Copy a fresh passphrase from Options > Comms and reconnect.'
                    log.warning('Telemetry authentication rejected')
                    return  # do not repeatedly retry a wrong secret
                if e.code() == grpc.StatusCode.UNIMPLEMENTED:
                    self.status, self.detail = 'INCOMPATIBLE', 'Telemetry method unsupported. Check the game version and profile.'
                    return
                log.info('Telemetry stream ended: %s', e.code().name)
            except Exception:
                log.exception('Telemetry connection failed')
                self.status, self.detail = 'ERROR', 'Telemetry decoding failed. See logs.'
                return
            finally:
                self._stream=None
                channel.close()
            if not self._stop.is_set():
                self.status,self.detail='RECONNECTING','Telemetry disconnected; retrying automatically'
                self._stop.wait(self.retry_s)
        self.status = 'STOPPED'

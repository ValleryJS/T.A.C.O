"""Current Windows user DPAPI credential storage. No plaintext fallback."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import tempfile


class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]


def _crypt(data, protect):
    if os.name != 'nt':
        raise OSError('Windows credential protection is not available.')
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    func = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    func.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR if protect else ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                     ctypes.POINTER(_Blob)]
    func.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming, outgoing = _Blob(len(data), buf), _Blob()
    try:
        if not func(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
            raise OSError('Windows could not protect or recover the credential.')
        try:
            return ctypes.string_at(outgoing.pbData, outgoing.cbData)
        finally:
            if outgoing.pbData:
                ctypes.memset(outgoing.pbData, 0, outgoing.cbData)
                kernel.LocalFree(outgoing.pbData)
    finally:
        ctypes.memset(buf, 0, len(data))


class CredentialStore:
    def __init__(self, path=None, filename='telemetry.dpapi'):
        local = os.environ.get('LOCALAPPDATA')
        self.path = Path(path) if path is not None else (Path(local)/'REDLINE'/'SENTINEL'/filename if local else None)
        self.available = os.name == 'nt' and self.path is not None

    def load(self):
        if not self.available:
            return ''
        try:
            if self.path.stat().st_size > 65536:
                return ''
            value = _crypt(self.path.read_bytes(), False).decode('utf-8')
            return value if value and all(32 <= ord(c) <= 126 for c in value) else ''
        except (OSError, UnicodeError, ValueError):
            return ''  # corrupted or transferred from another user/PC; enter a new secret

    def save(self, passphrase):
        if not self.available:
            raise OSError('Windows credential protection is unavailable.')
        secret = passphrase.strip()
        if not secret or len(secret) > 4096 or any(not 32 <= ord(c) <= 126 for c in secret):
            raise ValueError('Enter a valid telemetry passphrase.')
        encrypted = _crypt(secret.encode('utf-8'), True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix='credential-', delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(encrypted)
                f.flush(); os.fsync(f.fileno())
            except BaseException:
                f.close(); tmp.unlink(missing_ok=True); raise
        try:
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)

    def forget(self):
        if self.available:
            self.path.unlink(missing_ok=True)

class ReportingKeyStore:
    """Encrypt the issued key with its API origin in a separate DPAPI file."""
    def __init__(self,path=None):
        self.store=CredentialStore(path,filename='reporting.dpapi')

    @property
    def available(self):
        return self.store.available

    def load(self,origin):
        from .intel_network import KEY
        value=self.store.load()
        saved_origin,sep,key=value.partition(' ')
        return key if sep and saved_origin==origin and KEY.fullmatch(key) else ''

    def save(self,origin,key):
        from .intel_network import KEY,endpoint
        key=key.strip()
        if not KEY.fullmatch(key):
            raise ValueError('Enter an issued 43-character reporting key.')
        self.store.save(endpoint(origin)+' '+key)

    def forget(self):
        self.store.forget()

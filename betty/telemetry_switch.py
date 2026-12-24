"""The game's telemetry switch: the Windows user variable GRPC_CLIENT_SERVER_ENABLED=true.

Star Citizen (LIVE 4.10) only opens its local telemetry port (127.0.0.1:2942) when this variable
is set. The RSI Launcher passes it to the game, so after switching it on the launcher has to be
restarted (quit it from the tray icon too). This only sets a variable for your Windows user -
it doesn't touch the game files.
"""
import os

NAME = "GRPC_CLIENT_SERVER_ENABLED"


def _key(write=False):
    import winreg
    access = winreg.KEY_READ | (winreg.KEY_SET_VALUE if write else 0)
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, access)


def is_on():
    try:
        import winreg
        with _key() as k:
            value, _ = winreg.QueryValueEx(k, NAME)
        return str(value).strip().lower() in ("true", "1")
    except OSError:
        return os.environ.get(NAME, "").strip().lower() in ("true", "1")


def _broadcast():
    """Tell Windows the environment changed (so newly started programs see it)."""
    try:
        import ctypes
        HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x1A, 0x2
        ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment",
                                                 SMTO_ABORTIFHUNG, 3000, ctypes.byref(ctypes.c_ulong()))
    except Exception:
        pass


def switch_on():
    import winreg
    with _key(write=True) as k:
        winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, "true")
    _broadcast()


def switch_off():
    import winreg
    try:
        with _key(write=True) as k:
            winreg.DeleteValue(k, NAME)
    except FileNotFoundError:
        pass
    _broadcast()

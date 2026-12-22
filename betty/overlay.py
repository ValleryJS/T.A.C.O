"""Non-injected native Windows overlay. No hooks, input capture, or game memory.

The panel is a separate layered WS_POPUP with no activation, no taskbar entry,
and full mouse transparency. Only the foreground StarCitizen.exe client
rectangle is inspected; other applications never act as a live target.
"""
import ctypes
from ctypes import wintypes as W
import os
import sys
import time

from .intel import preview_content, content_for

AVAILABLE = sys.platform == 'win32'
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x08000000
EXTENDED = WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
CORNERS = ('Top right', 'Top left', 'Bottom right', 'Bottom left')


def placement(rect, corner='Top right', scale=100):
    left, top, right, bottom = rect
    width, height = right-left, bottom-top
    if width < 280 or height < 220:
        return None
    # Fit the whole card inside the game client, also on smaller windows/monitors.
    factor = min(scale / 100, (width-24)/365, (height-24)/302)
    w, h = int(365*factor), int(302*factor)
    return (left+12 if 'left' in corner else right-w-12,
            top+12 if 'Top' in corner else bottom-h-12, w, h)


if AVAILABLE:
    LRESULT = ctypes.c_ssize_t
    WPARAM = ctypes.c_size_t
    LPARAM = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, WPARAM, LPARAM)
    HANDLE = W.HANDLE
    class WNDCLASS(ctypes.Structure):
        _fields_ = [('style', W.UINT), ('lpfnWndProc', WNDPROC), ('cbClsExtra', ctypes.c_int),
                    ('cbWndExtra', ctypes.c_int), ('hInstance', HANDLE), ('hIcon', HANDLE),
                    ('hCursor', HANDLE), ('hbrBackground', HANDLE), ('lpszMenuName', W.LPCWSTR),
                    ('lpszClassName', W.LPCWSTR)]
    class PAINTSTRUCT(ctypes.Structure):
        _fields_ = [('hdc', W.HDC), ('fErase', W.BOOL), ('rcPaint', W.RECT),
                    ('fRestore', W.BOOL), ('fIncUpdate', W.BOOL), ('rgbReserved', W.BYTE * 32)]

    user = ctypes.WinDLL('user32', use_last_error=True)
    gdi = ctypes.WinDLL('gdi32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)

    def bind(dll, name, result, *args):
        f = getattr(dll, name)
        f.restype = result
        f.argtypes = args
        return f

    GetModuleHandle = bind(kernel, 'GetModuleHandleW', HANDLE, W.LPCWSTR)
    RegisterClass = bind(user, 'RegisterClassW', W.ATOM, ctypes.POINTER(WNDCLASS))
    UnregisterClass = bind(user, 'UnregisterClassW', W.BOOL, W.LPCWSTR, HANDLE)
    CreateWindowEx = bind(user, 'CreateWindowExW', W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR,
                          W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                          W.HWND, HANDLE, HANDLE, W.LPVOID)
    DestroyWindow = bind(user, 'DestroyWindow', W.BOOL, W.HWND)
    DefWindowProc = bind(user, 'DefWindowProcW', LRESULT, W.HWND, W.UINT, WPARAM, LPARAM)
    SetLayeredWindowAttributes = bind(user, 'SetLayeredWindowAttributes', W.BOOL, W.HWND, W.DWORD, W.BYTE, W.DWORD)
    SetWindowPos = bind(user, 'SetWindowPos', W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
    ShowWindow = bind(user, 'ShowWindow', W.BOOL, W.HWND, ctypes.c_int)
    GetForegroundWindow = bind(user, 'GetForegroundWindow', W.HWND)
    GetWindowThreadProcessId = bind(user, 'GetWindowThreadProcessId', W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
    IsIconic = bind(user, 'IsIconic', W.BOOL, W.HWND)
    IsWindowVisible = bind(user, 'IsWindowVisible', W.BOOL, W.HWND)
    GetClientRect = bind(user, 'GetClientRect', W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
    GetWindowRect = bind(user, 'GetWindowRect', W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
    ClientToScreen = bind(user, 'ClientToScreen', W.BOOL, W.HWND, ctypes.POINTER(W.POINT))
    GetAncestor = bind(user, 'GetAncestor', W.HWND, W.HWND, W.UINT)
    GetWindowLong = bind(user, 'GetWindowLongW', W.LONG, W.HWND, ctypes.c_int)
    WindowFromPoint = bind(user, 'WindowFromPoint', W.HWND, W.POINT)
    InvalidateRect = bind(user, 'InvalidateRect', W.BOOL, W.HWND, ctypes.POINTER(W.RECT), W.BOOL)
    UpdateWindow = bind(user, 'UpdateWindow', W.BOOL, W.HWND)
    BeginPaint = bind(user, 'BeginPaint', W.HDC, W.HWND, ctypes.POINTER(PAINTSTRUCT))
    EndPaint = bind(user, 'EndPaint', W.BOOL, W.HWND, ctypes.POINTER(PAINTSTRUCT))
    FillRect = bind(user, 'FillRect', ctypes.c_int, W.HDC, ctypes.POINTER(W.RECT), HANDLE)
    DrawText = bind(user, 'DrawTextW', ctypes.c_int, W.HDC, W.LPCWSTR, ctypes.c_int,
                    ctypes.POINTER(W.RECT), W.UINT)
    CreateSolidBrush = bind(gdi, 'CreateSolidBrush', HANDLE, W.DWORD)
    CreateCompatibleDC = bind(gdi, 'CreateCompatibleDC', W.HDC, W.HDC)
    CreateCompatibleBitmap = bind(gdi, 'CreateCompatibleBitmap', HANDLE, W.HDC, ctypes.c_int, ctypes.c_int)
    SelectObject = bind(gdi, 'SelectObject', HANDLE, W.HDC, HANDLE)
    DeleteObject = bind(gdi, 'DeleteObject', W.BOOL, HANDLE)
    DeleteDC = bind(gdi, 'DeleteDC', W.BOOL, W.HDC)
    BitBlt = bind(gdi, 'BitBlt', W.BOOL, W.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                 ctypes.c_int, W.HDC, ctypes.c_int, ctypes.c_int, W.DWORD)
    SetBkMode = bind(gdi, 'SetBkMode', ctypes.c_int, W.HDC, ctypes.c_int)
    SetTextColor = bind(gdi, 'SetTextColor', W.DWORD, W.HDC, W.DWORD)
    CreateFont = bind(gdi, 'CreateFontW', HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, W.DWORD, W.DWORD, W.DWORD, W.DWORD,
                      W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.LPCWSTR)


def rgb(hex_value):
    return int(hex_value[0:2], 16) | (int(hex_value[2:4], 16) << 8) | (int(hex_value[4:6], 16) << 16)


class NativeOverlay:
    def __init__(self):
        if not AVAILABLE:
            raise OSError('Native overlay requires Windows')
        self.content = None
        self.bounds = None
        self.opacity = None
        self.visible = False
        self.paint_count = 0
        self.paint_error = False
        self.name = f'RedlineSentinelIntel_{os.getpid()}_{id(self)}'
        self.instance = GetModuleHandle(None)
        self.callback = WNDPROC(self._wndproc)
        wc = WNDCLASS(0, self.callback, 0, 0, self.instance, None, None, None, None, self.name)
        if not RegisterClass(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = CreateWindowEx(EXTENDED, self.name, 'REDLINE SENTINEL INTEL', 0x80000000,
                                    0, 0, 365, 302, None, None, self.instance, None)
        if not self.hwnd:
            UnregisterClass(self.name, self.instance)
            raise ctypes.WinError(ctypes.get_last_error())

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == 0x84:  # WM_NCHITTEST
            return -1  # HTTRANSPARENT
        if msg == 0x21:  # WM_MOUSEACTIVATE
            return 3  # MA_NOACTIVATE
        if msg == 0x14:
            return 1  # WM_ERASEBKGND; paint entire buffer
        if msg == 0x0F:
            ps = PAINTSTRUCT()
            dc = BeginPaint(hwnd, ctypes.byref(ps))
            try:
                if dc and self.content and self.bounds:
                    self._paint(dc, self.bounds[2], self.bounds[3])
                    self.paint_count += 1
            except Exception:
                self.paint_error = True
            finally:
                EndPaint(hwnd, ctypes.byref(ps))
            return 0
        return DefWindowProc(hwnd, msg, wparam, lparam)

    def _paint(self, dc, w, h):
        mem = CreateCompatibleDC(dc)
        bm = CreateCompatibleBitmap(dc, w, h) if mem else None
        if not mem or not bm:
            if mem: DeleteDC(mem)
            raise OSError('Overlay drawing buffer unavailable')
        previous = SelectObject(mem, bm)
        scale = w / 365
        def rect(x,y,x2,y2):
            return W.RECT(round(x*scale), round(y*scale), round(x2*scale), round(y2*scale))
        def fill(x,y,x2,y2,color):
            brush = CreateSolidBrush(rgb(color))
            if brush:
                r=rect(x,y,x2,y2)
                try: FillRect(mem, ctypes.byref(r), brush)
                finally: DeleteObject(brush)
        def line(x,y,x2,y2,value,size=12,color='dce2e6',bold=False):
            font = CreateFont(-max(9,round(size*scale)),0,0,0,700 if bold else 400,0,0,0,1,0,0,5,0,'Segoe UI')
            old = SelectObject(mem,font) if font else None
            try:
                SetTextColor(mem,rgb(color))
                r=rect(x,y,x2,y2)
                DrawText(mem,value,-1,ctypes.byref(r),0x8000|0x800|0x20|0x4)  # ellipsis, no prefix, single-line, centered vertically
            finally:
                if font:
                    SelectObject(mem,old)
                    DeleteObject(font)
        try:
            SetBkMode(mem,1)
            c=self.content
            fill(0,0,365,302,'0d1116')
            fill(0,0,365,3,'d95151')
            fill(0,3,1,302,'39444d');fill(364,3,365,302,'39444d');fill(0,301,365,302,'39444d')
            line(14,9,220,30,'REDLINE / SENTINEL INTEL',12,'f17171',True)
            line(246,9,352,30,'PREVIEW' if c.preview else c.phase,11,'a8b4bf',True)
            line(14,34,351,62,c.name,24,'edf2f4',True)
            line(14,63,351,83,c.location,12,'a8b4bf')
            fill(14,90,351,118,'26231c')
            line(24,92,343,116,'THREAT UNKNOWN  •  NO LIVE INTEL',12,'f1ba6d',True)
            line(14,124,94,144,'SECURITY',10,'a8b4bf',True)
            line(97,124,351,144,c.security,12)
            line(14,145,94,165,'AUTHORITY',10,'a8b4bf',True)
            line(97,145,351,165,c.jurisdiction,12)
            line(14,166,94,186,'SERVICES',10,'a8b4bf',True)
            line(97,166,351,186,c.services,12)
            line(14,187,94,207,'SHARD',10,'a8b4bf',True)
            line(97,187,351,207,c.shard,12)
            fill(14,215,351,216,'39444d')
            line(14,222,174,238,'DISTANCE REMAINING',10,'a8b4bf',True)
            line(202,222,351,238,'ESTIMATED ARRIVAL',10,'a8b4bf',True)
            line(14,241,174,271,c.distance,23,'edf2f4',True)
            line(202,241,351,271,c.eta,23,'edf2f4',True)
            line(14,278,351,295,('SIMULATED EXAMPLE' if c.preview else c.source),11,'a8b4bf')
            BitBlt(dc,0,0,w,h,mem,0,0,0x00CC0020)
        finally:
            SelectObject(mem,previous)
            DeleteObject(bm)
            DeleteDC(mem)

    def show(self, content, rect, corner, scale, opacity):
        bounds = placement(rect, corner, scale)
        if not bounds:
            self.hide()
            return
        if opacity != self.opacity:
            if not SetLayeredWindowAttributes(self.hwnd, 0, round(opacity*255/100), 0x2):
                raise ctypes.WinError(ctypes.get_last_error())
            self.opacity = opacity
        redraw = content != self.content or bounds != self.bounds or not self.visible
        self.content = content
        if bounds != self.bounds or not self.visible:
            self.bounds = bounds
            if not SetWindowPos(self.hwnd, W.HWND(-1), *bounds, 0x0010 | 0x0040):  # NOACTIVATE | SHOWWINDOW
                raise ctypes.WinError(ctypes.get_last_error())
            self.visible = True
        if redraw:
            InvalidateRect(self.hwnd, None, False)
            UpdateWindow(self.hwnd)
            if self.paint_error:
                raise RuntimeError('Overlay paint failed')

    def hide(self):
        if self.visible:
            ShowWindow(self.hwnd,0)
            self.visible = False
            self.content = None

    def close(self):
        if self.hwnd:
            self.hide()
            DestroyWindow(self.hwnd)
            self.hwnd = None
            UnregisterClass(self.name, self.instance)


def client_rect(hwnd):
    if not hwnd or IsIconic(hwnd) or not IsWindowVisible(hwnd):
        return None
    r = W.RECT()
    origin = W.POINT()
    if not GetClientRect(hwnd, ctypes.byref(r)) or not ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    return (origin.x,origin.y,origin.x+r.right,origin.y+r.bottom)


class Foreground:
    def __init__(self):
        self.last = None
        self.game = False
        self.checked = 0

    def target(self, preview=False):
        if not AVAILABLE:
            return None
        hwnd = GetForegroundWindow()
        if not hwnd:
            return None
        pid = W.DWORD()
        GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        if preview and pid.value == os.getpid():
            return client_rect(hwnd)
        now=time.monotonic()
        if (hwnd,pid.value)!=self.last or now-self.checked>=2:
            self.last=(hwnd,pid.value)
            self.checked=now
            try:
                import psutil
                self.game=psutil.Process(pid.value).name().casefold()=='starcitizen.exe'
            except (OSError,psutil.Error):
                self.game=False
        return client_rect(hwnd) if self.game else None


class OverlayManager:
    """Driven on its own low-rate schedule by the desktop heartbeat (even in tray)."""
    def __init__(self):
        self.native = None
        self.foreground = Foreground()
        self.preview_until = 0
        self.error = ''
        self.example=preview_content()

    def preview(self):
        self.preview_until=time.monotonic()+15
        self.error=''

    def stop_preview(self):
        self.preview_until=0
        self.hide()

    def hide(self):
        if self.native:
            self.native.hide()

    def tick(self, destination, catalogue, prefs):
        if not AVAILABLE:
            return
        preview=time.monotonic()<self.preview_until
        if not preview and (not prefs['intel_overlay'] or destination is None):
            self.hide()
            return
        if self.error:
            self.hide()
            return
        try:
            rect=self.foreground.target(preview)
            if not rect:
                self.hide()
                return
            if self.native is None:
                self.native=NativeOverlay()
            view=self.example if preview else content_for(destination,catalogue)
            self.native.show(view,rect,prefs['intel_corner'],prefs['intel_scale'],prefs['intel_opacity'])
        except Exception:
            self.error='Overlay could not initialize. Use Preview overlay to retry.'
            self.close()

    def close(self):
        if self.native:
            self.native.close()
            self.native=None

def native_smoke():
    """Verify native overlay above a real surrogate desktop window (no game)."""
    panel=NativeOverlay()
    target=None
    name=panel.name+'_target'
    callback=WNDPROC(lambda hwnd,msg,wp,lp:DefWindowProc(hwnd,msg,wp,lp))
    wc=WNDCLASS(0,callback,0,0,panel.instance,None,None,None,None,name)
    registered=False
    try:
        # A normal-hit-test, topmost test surface stands in for borderless SC.
        # Showing the panel above it must not activate anything or intercept input.
        get_metrics=bind(user,'GetSystemMetrics',ctypes.c_int,ctypes.c_int)
        get_next=bind(user,'GetWindow',W.HWND,W.HWND,W.UINT)
        width,height=get_metrics(0),get_metrics(1)
        rect=(0,0,min(800,width),min(600,height))
        if not RegisterClass(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        registered=True
        target=CreateWindowEx(WS_EX_TOOLWINDOW|WS_EX_NOACTIVATE,name,'SENTINEL test target',
                            0x80000000,0,0,rect[2],rect[3],None,None,panel.instance,None)
        if not target or not SetWindowPos(target,W.HWND(-1),0,0,rect[2],rect[3],0x0010|0x0040):
            raise RuntimeError('Could not show test target')
        before=GetForegroundWindow()
        panel.show(preview_content(),rect,'Top right',100,92)
        assert IsWindowVisible(panel.hwnd)
        assert GetWindowLong(panel.hwnd,-20)&EXTENDED==EXTENDED
        assert GetForegroundWindow()==before, 'Overlay stole focus'
        assert panel.paint_count>0 and not panel.paint_error, 'Native overlay did not paint'
        r=W.RECT();assert GetWindowRect(panel.hwnd,ctypes.byref(r))
        assert (r.left,r.top,r.right-r.left,r.bottom-r.top)==panel.bounds
        hwnd=get_next(panel.hwnd,2)  # GW_HWNDNEXT: downward in Z order
        for _ in range(500):
            if not hwnd or hwnd==target:break
            hwnd=get_next(hwnd,2)
        assert hwnd==target, 'Overlay did not appear above target'
        point=W.POINT(r.left+10,r.top+10)
        assert WindowFromPoint(point)==target, 'Overlay intercepted pointer hit-test'
        panel.hide()
        assert not IsWindowVisible(panel.hwnd), 'Overlay did not hide'
    finally:
        panel.close()
        if target:DestroyWindow(target)
        if registered:UnregisterClass(name,panel.instance)

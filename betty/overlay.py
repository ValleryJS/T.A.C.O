"""Non-injected native Windows overlay. No hooks, input capture, or game memory.

The shared Intel / Alert panel is a separate layered WS_POPUP with no activation, no taskbar entry,
and full mouse transparency. Only the foreground StarCitizen.exe client
rectangle is inspected; other applications never act as a live target.
"""
import ctypes
from ctypes import wintypes as W
import os
import re
import logging
import sys
import time

from .intel import preview_content, preview_gateway_content, content_for, minimum_label
from .preferences import INTEL_PLACEMENTS
from .alerting import AlertView, LEVEL_NAMES, COLORS, ADVISORY, example_view

log = logging.getLogger('betty')

AVAILABLE = sys.platform == 'win32'
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x08000000
EXTENDED = WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
CORNERS = INTEL_PLACEMENTS
PREVIEW_SECONDS = 30


def placement(rect, corner='Top right', scale=100, logical_height=350):
    left, top, right, bottom = rect
    width, height = right-left, bottom-top
    if width < 280 or height < 220:
        return None
    # Fit the whole card inside the game client, also on smaller windows/monitors.
    factor = min(scale / 100, (width-24)/365, (height-24)/logical_height)
    w, h = int(365*factor), int(logical_height*factor)
    if isinstance(corner,(tuple,list)):
        x,y=corner
        return (left+12+round((width-w-24)*x/1000),top+12+round((height-h-24)*y/1000),w,h)
    anchor=corner.casefold()
    y=top+12 if anchor.startswith('top') else top+(height-h)//2 if anchor.startswith('mid') else bottom-h-12
    return (left+12 if 'left' in anchor else right-w-12, y, w, h)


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
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_=[('size',W.DWORD),('width',W.LONG),('height',W.LONG),
                  ('planes',W.WORD),('bit_count',W.WORD),('compression',W.DWORD),
                  ('image_size',W.DWORD),('xppm',W.LONG),('yppm',W.LONG),
                  ('used',W.DWORD),('important',W.DWORD)]
    class BITMAPINFO(ctypes.Structure):
        _fields_=[('header',BITMAPINFOHEADER),('colors',W.DWORD*1)]
    class BLENDFUNCTION(ctypes.Structure):
        _fields_=[('operation',ctypes.c_ubyte),('flags',ctypes.c_ubyte),
                  ('alpha',ctypes.c_ubyte),('format',ctypes.c_ubyte)]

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
    UpdateLayeredWindow = bind(user, 'UpdateLayeredWindow', W.BOOL, W.HWND,W.HDC,
                               ctypes.POINTER(W.POINT),ctypes.POINTER(W.SIZE),W.HDC,
                               ctypes.POINTER(W.POINT),W.DWORD,ctypes.POINTER(BLENDFUNCTION),W.DWORD)
    SendMessage = bind(user,'SendMessageW',LRESULT,W.HWND,W.UINT,WPARAM,LPARAM)
    SetWindowPos = bind(user, 'SetWindowPos', W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
    ShowWindow = bind(user, 'ShowWindow', W.BOOL, W.HWND, ctypes.c_int)
    class MONITORINFOEX(ctypes.Structure):
        _fields_=[('size',W.DWORD),('monitor',W.RECT),('work',W.RECT),('flags',W.DWORD),('device',W.WCHAR*32)]
    MONITORPROC=ctypes.WINFUNCTYPE(W.BOOL,HANDLE,W.HDC,ctypes.POINTER(W.RECT),LPARAM)
    EnumDisplayMonitors=bind(user,'EnumDisplayMonitors',W.BOOL,W.HDC,ctypes.POINTER(W.RECT),MONITORPROC,LPARAM)
    GetMonitorInfo=bind(user,'GetMonitorInfoW',W.BOOL,HANDLE,ctypes.POINTER(MONITORINFOEX))
    GetForegroundWindow = bind(user, 'GetForegroundWindow', W.HWND)
    GetWindowThreadProcessId = bind(user, 'GetWindowThreadProcessId', W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
    IsIconic = bind(user, 'IsIconic', W.BOOL, W.HWND)
    IsWindowVisible = bind(user, 'IsWindowVisible', W.BOOL, W.HWND)
    GetClientRect = bind(user, 'GetClientRect', W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
    GetWindowRect = bind(user, 'GetWindowRect', W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
    ClientToScreen = bind(user, 'ClientToScreen', W.BOOL, W.HWND, ctypes.POINTER(W.POINT))
    GetAncestor = bind(user, 'GetAncestor', W.HWND, W.HWND, W.UINT)
    GetWindowText = bind(user, 'GetWindowTextW', ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
    GetWindowLong = bind(user, 'GetWindowLongW', W.LONG, W.HWND, ctypes.c_int)
    WindowFromPoint = bind(user, 'WindowFromPoint', W.HWND, W.POINT)
    FillRect = bind(user, 'FillRect', ctypes.c_int, W.HDC, ctypes.POINTER(W.RECT), HANDLE)
    DrawText = bind(user, 'DrawTextW', ctypes.c_int, W.HDC, W.LPCWSTR, ctypes.c_int,
                    ctypes.POINTER(W.RECT), W.UINT)
    CreateSolidBrush = bind(gdi, 'CreateSolidBrush', HANDLE, W.DWORD)
    CreateCompatibleDC = bind(gdi, 'CreateCompatibleDC', W.HDC, W.HDC)
    CreateDIBSection = bind(gdi,'CreateDIBSection',HANDLE,W.HDC,ctypes.POINTER(BITMAPINFO),
                            W.UINT,ctypes.POINTER(ctypes.c_void_p),HANDLE,W.DWORD)
    GdiFlush = bind(gdi,'GdiFlush',W.BOOL)
    SelectObject = bind(gdi, 'SelectObject', HANDLE, W.HDC, HANDLE)
    DeleteObject = bind(gdi, 'DeleteObject', W.BOOL, HANDLE)
    DeleteDC = bind(gdi, 'DeleteDC', W.BOOL, W.HDC)
    SetBkMode = bind(gdi, 'SetBkMode', ctypes.c_int, W.HDC, ctypes.c_int)
    SetTextColor = bind(gdi, 'SetTextColor', W.DWORD, W.HDC, W.DWORD)
    CreateFont = bind(gdi, 'CreateFontW', HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, W.DWORD, W.DWORD, W.DWORD, W.DWORD,
                      W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.LPCWSTR)


def monitors():
    """Enumerate Windows display bounds, including negative desktop coordinates."""
    result={}
    if AVAILABLE:
        @MONITORPROC
        def visit(handle,dc,rect,param):
            info=MONITORINFOEX();info.size=ctypes.sizeof(info)
            if GetMonitorInfo(handle,ctypes.byref(info)):
                r=info.work
                result[info.device.rsplit('\\',1)[-1].upper()]=(r.left,r.top,r.right,r.bottom)
            return True
        EnumDisplayMonitors(None,None,visit,0)
    return result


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
        self.raise_next = 0.0
        self.paint_count = 0
        self.last_render_sample = None
        self.name = f'RedlineSentinelOverlay_{os.getpid()}_{id(self)}'
        self.instance = GetModuleHandle(None)
        self.callback = WNDPROC(self._wndproc)
        wc = WNDCLASS(0, self.callback, 0, 0, self.instance, None, None, None, None, self.name)
        if not RegisterClass(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = CreateWindowEx(EXTENDED, self.name, 'REDLINE SENTINEL OVERLAY', 0x80000000,
                                    0, 0, 365, 350, None, None, self.instance, None)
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
        return DefWindowProc(hwnd, msg, wparam, lparam)

    def _render_layer(self, bounds, opacity):
        x,y,w,h=bounds
        # The compositor receives a complete 32-bit DIB directly: no asynchronous
        # WM_PAINT or redirected DC is required, including on CI desktops.
        mem = CreateCompatibleDC(None)
        bmi=BITMAPINFO()
        bmi.header=BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER),w,-h,1,32,0,0,0,0,0,0)
        bits=ctypes.c_void_p()
        bm=CreateDIBSection(mem,ctypes.byref(bmi),0,ctypes.byref(bits),None,0) if mem else None
        if not mem or not bm:
            if mem:DeleteDC(mem)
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
            if isinstance(c,AlertView):
                # Compact, independently sized stack. Paint the full opaque DIB
                # every change; the compositor applies the configured opacity.
                accent=COLORS[c.severity]
                fill(0,0,365,c.height,'10171c')
                fill(0,0,365,3,accent)
                line(13,8,246,31,'SENTINEL ALERT',13,accent,True)
                line(255,8,352,31,'PREVIEW' if c.preview else 'LIVE',11,'a8b4bf',True)
                for i,row in enumerate(c.rows):
                    y=36+i*65;color=COLORS[row.severity]
                    fill(8,y,357,y+61,{'critical':'321b20','caution':'292319','advisory':'17292f'}[row.severity])
                    fill(8,y,12,y+61,color)
                    line(20,y+3,346,y+18,LEVEL_NAMES[row.severity],11,color,True)
                    line(20,y+18,346,y+39,row.title,19,'edf2f4',True)
                    detail=row.detail
                    if row.approximate and 'inferred' not in detail and 'experimental' not in detail:detail+=' (approx.)'
                    line(20,y+39,346,y+57,detail,10,'b8c2c9')
                footer='SIMULATED EXAMPLE' if c.preview else ('+'+str(c.extra)+' ADDITIONAL ALERTS' if c.extra else 'CONFIRMED ALERTS / READ ONLY')
                line(13,c.height-22,352,c.height-3,footer,10,'a8b4bf')
            else:
                accent='d95151'
                fill(0,0,365,350,'0d1116')
                fill(0,0,365,3,'d95151')
                fill(0,3,1,350,'39444d');fill(364,3,365,350,'39444d');fill(0,349,365,350,'39444d')
                line(14,9,220,30,'REDLINE / SENTINEL INTEL',12,'f17171',True)
                line(246,9,352,30,'PREVIEW' if c.preview else c.phase,11,'a8b4bf',True)
                line(14,34,351,62,c.name,24,'edf2f4',True)
                line(14,63,351,83,c.location,12,'a8b4bf')
                colors={'UNKNOWN':'f1ba6d','LOW':'a8b4bf','ELEVATED':'f1ba6d','HIGH':'ff966b','CRITICAL':'ff6969'}
                if c.interstellar:
                    fill(14,90,351,120,'26231c')
                    line(24,92,343,118,'SYSTEM RISK: '+minimum_label(c.system_threat,c.system_minimum),14,colors[c.system_threat],True)
                    line(14,125,111,149,'EXIT GATE',10,'a8b4bf',True)
                    line(115,125,351,149,c.services,12)
                    line(14,150,111,174,'EXIT RISK',10,'a8b4bf',True)
                    line(115,150,351,174,minimum_label(c.threat,c.minimum),14,colors[c.threat],True)
                    line(14,175,111,199,'SYSTEM INTEL',10,'a8b4bf',True)
                    line(115,175,351,199,c.system_reports,12)
                    line(14,200,111,224,'EXIT INTEL',10,'a8b4bf',True)
                    line(115,200,351,224,c.reports,12)
                    line(14,225,111,249,'SYS COVERAGE',10,'a8b4bf',True)
                    line(115,225,351,249,c.coverage,12)
                    fill(14,255,351,256,'39444d')
                    line(14,262,111,286,'LAST REPORT',10,'a8b4bf',True)
                    line(115,262,351,286,c.last_report,14)
                    line(14,289,111,313,'SHARD',10,'a8b4bf',True)
                    line(115,289,351,313,c.shard,12)
                else:
                    fill(14,90,351,120,'26231c')
                    shown=c.system_threat if c.system_only else c.threat
                    floor=c.system_minimum if c.system_only else c.minimum
                    line(24,92,343,118,('SYSTEM RISK: ' if c.system_only else 'LOCATION RISK: ')+minimum_label(shown,floor),14,colors[shown],True)
                    line(14,124,111,144,'SYSTEM INTEL' if c.system_only else 'LOCAL INTEL',10,'a8b4bf',True)
                    line(115,124,351,144,c.system_reports if c.system_only else c.reports,11)
                    line(14,145,111,165,'SYS COVERAGE',10,'a8b4bf',True)
                    line(115,145,351,165,c.coverage,12)
                    line(14,166,111,186,'SECURITY',10,'a8b4bf',True)
                    line(115,166,351,186,c.security,12)
                    line(14,187,111,207,'AUTHORITY',10,'a8b4bf',True)
                    line(115,187,351,207,c.jurisdiction,12)
                    line(14,208,111,228,'SERVICES',10,'a8b4bf',True)
                    line(115,208,351,228,c.services,12)
                    line(14,229,111,249,'SHARD',10,'a8b4bf',True)
                    line(115,229,351,249,c.shard,12)
                    fill(14,255,351,256,'39444d')
                    line(14,262,174,278,'DISTANCE REMAINING',10,'a8b4bf',True)
                    line(202,262,351,278,'ESTIMATED ARRIVAL',10,'a8b4bf',True)
                    line(14,280,174,310,c.distance,23,'edf2f4',True)
                    line(202,280,351,310,c.eta,23,'edf2f4',True)
                    line(14,310,351,326,('LAST SYSTEM REPORT: ' if c.system_only else 'LAST LOCAL REPORT: ')+c.last_report,10,'a8b4bf')
                line(14,327,351,345,('SIMULATED EXAMPLE' if c.preview else c.source),11,'a8b4bf')
            # With AlphaFormat=0 the RGB bitmap is treated as opaque and only the
            # constant opacity is applied. GDI text does not need per-pixel alpha.
            GdiFlush()
            # Verify the painted accent header in the actual top-down BGRA surface.
            self.last_render_sample=ctypes.string_at(bits.value+4*(w//2),3)
            if self.last_render_sample!=bytes.fromhex(accent)[::-1]:
                raise RuntimeError('Overlay bitmap failed to draw')
            point=W.POINT(x,y);size=W.SIZE(w,h);origin=W.POINT(0,0)
            blend=BLENDFUNCTION(0,0,round(opacity*255/100),0)
            if not UpdateLayeredWindow(self.hwnd,None,ctypes.byref(point),ctypes.byref(size),
                                       mem,ctypes.byref(origin),0,ctypes.byref(blend),2):
                raise ctypes.WinError(ctypes.get_last_error())
            self.paint_count+=1
        finally:
            SelectObject(mem,previous)
            DeleteObject(bm)
            DeleteDC(mem)

    def show(self, content, rect, corner, scale, opacity):
        bounds = placement(rect, corner, scale,content.height if isinstance(content,AlertView) else 350)
        if not bounds:
            self.hide()
            return
        redraw = content != self.content or bounds != self.bounds or opacity != self.opacity or not self.visible
        self.content = content
        if redraw:
            self._render_layer(bounds,opacity)
            self.bounds=bounds
            self.opacity=opacity
        now=time.monotonic()
        if not self.visible or now>=self.raise_next or not IsWindowVisible(self.hwnd):
            # Some borderless game windows reassert their topmost z-order when
            # switching display/flight modes. Keep the panel above them without
            # changing foreground focus or moving/resizing an existing bitmap.
            flags=0x0010|0x0040|0x0001|0x0002  # NOACTIVATE | SHOWWINDOW | NOSIZE | NOMOVE
            if not SetWindowPos(self.hwnd,W.HWND(-1),0,0,0,0,flags):
                raise ctypes.WinError(ctypes.get_last_error())
            self.visible=True
            self.raise_next=now+0.5

    def hide(self):
        if self.visible:
            ShowWindow(self.hwnd,0)
            self.visible = False
            self.content = None
            self.raise_next=0.0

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


def recognized_game(process_name, caption=''):
    """Only trust game executable names, or a narrow caption fallback when
    process identification is blocked. Never match arbitrary browser titles."""
    if process_name:
        return 'game process' if process_name.casefold() in ('starcitizen.exe','starcitizen') else ''
    title=' '.join(caption.casefold().split())
    if re.fullmatch(r'(?:star citizen|starcitizen)(?:\s*(?:-\s*(?:live|ptu|eptu|tech-preview)|\((?:live|ptu|eptu|tech-preview)\)))?',title):
        return 'game window caption'
    return ''


class Foreground:
    def __init__(self):
        self.last = None
        self.game = False
        self.checked = 0
        self.status = 'Waiting for game focus'
        self.match = ''

    def target(self, preview=False):
        if not AVAILABLE:
            return None
        hwnd = GetForegroundWindow()
        if not hwnd:
            self.status='No foreground window'
            return None
        hwnd=GetAncestor(hwnd,2) or hwnd  # GA_ROOT, not any unrelated owner
        pid = W.DWORD()
        GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        if preview and pid.value == os.getpid():
            self.status='SENTINEL preview window'
            return client_rect(hwnd)
        now=time.monotonic()
        if (hwnd,pid.value)!=self.last or now-self.checked>=2:
            self.last=(hwnd,pid.value)
            self.checked=now
            process_name=''
            try:
                import psutil
                process_name=psutil.Process(pid.value).name()
            except Exception:
                # A protected game process may deny access. The only fallback
                # is a narrow recognized window caption, not an arbitrary app.
                pass
            caption=''
            if not process_name:
                buf=ctypes.create_unicode_buffer(256)
                GetWindowText(hwnd,buf,len(buf))
                caption=buf.value
            self.match=recognized_game(process_name,caption)
            self.game=bool(self.match)
        if not self.game:
            self.status='Foreground window is not recognized as Star Citizen'
            return None
        rect=client_rect(hwnd)
        self.status=f'Star Citizen recognized ({self.match})' if rect else 'Star Citizen window has no visible client area'
        return rect


class OverlayManager:
    """Driven on its own low-rate schedule by the desktop heartbeat (even in tray)."""
    def __init__(self):
        self.native = None
        self.foreground = Foreground()
        self.preview_until = 0
        self.alert_preview_until=0
        self.alert_example=example_view()
        self.alert_error=''
        self.alert_status='Warning overlay disabled'
        self.error = ''
        self.example=preview_content()
        self.status='Waiting for quantum travel'
        self.last_live='No quantum activity seen this session'
        self.last_preview='No preview attempted'
        self._active=False
        self._active_key=None
        self._live_submitted=False
        self._last_log=None
        self._monitor_at=0;self._monitors={}

    def _target(self,preview,prefs,prefix):
        rect=self.foreground.target(preview)
        if not rect:return None
        monitor=prefs.get(prefix+'_monitor','Game window')
        if monitor=='Game window':return rect
        now=time.monotonic()
        if now>=self._monitor_at:
            self._monitors=monitors();self._monitor_at=now+2
        return self._monitors.get(monitor,rect)

    def preview(self, gateway=False):
        self.alert_preview_until=0
        self.example=preview_gateway_content() if gateway else preview_content()
        self.preview_until=time.monotonic()+PREVIEW_SECONDS
        self.error=''
        self.last_preview='Waiting for preview window (Alt-Tab into Star Citizen)'

    def stop_preview(self):
        self.preview_until=0
        self.hide()

    def preview_alert(self,level):
        self.preview_until=0
        self.alert_example=example_view(level)
        self.alert_preview_until=time.monotonic()+PREVIEW_SECONDS
        self.alert_error=''
        self.alert_status='Preview waiting for SENTINEL or game focus'

    def stop_alert_preview(self):
        self.alert_preview_until=0
        self.hide()

    def _show_alert(self,view,prefs,destination,preview=False):
        if self.alert_error:
            self.alert_status=self.alert_error
            return False
        try:
            rect=self._target(preview,prefs,'alert')
            if not rect:
                self.alert_status=self.foreground.status
                self.hide()
                return True
            if not placement(rect,(prefs.get('alert_position') or prefs['alert_corner']),prefs['alert_scale'],view.height):
                self.alert_status='Game client area is too small for the warning overlay'
                self.hide()
                return True
            if self.native is None:self.native=NativeOverlay()
            self.native.show(view,rect,(prefs.get('alert_position') or prefs['alert_corner']),prefs['alert_scale'],prefs['alert_opacity'])
            self.alert_status='Preview submitted to Windows' if preview else 'Live warnings submitted to Windows'
            return True
        except Exception as exc:
            self.alert_error='Warning overlay could not render. Use Preview overlay to retry.'
            self.alert_status=self.alert_error
            log.warning('Warning overlay Windows error: %s',type(exc).__name__)
            self.close()
            return False


    def hide(self):
        if self.native:
            self.native.hide()

    def _record_live(self, destination, result, submitted=False):
        if not destination:return
        if submitted:self._live_submitted=True
        marker=(destination.phase,destination.target_source,self._live_submitted,result)
        # Keep a successful attempt visible when a player Alt-Tabs back to the app.
        self.last_live=f'{destination.phase} / target {destination.target_source} / '+(
            ('Windows overlay submitted at this gateway' if destination.gateway else 'Windows overlay submitted during this jump') if self._live_submitted else result)
        if marker!=self._last_log:
            log.info('Intel quantum: %s / target %s / %s',destination.phase,destination.target_source,result)
            self._last_log=marker

    def tick(self, destination, catalogue, prefs, live_intel=None, warning=None, alert_preview_allowed=True):
        if not AVAILABLE:
            return
        active_key=(destination.id,destination.gateway.gate_id if destination.gateway else None) if destination else None
        if destination and (not self._active or active_key!=self._active_key and destination.gateway):
            self._live_submitted=False
            self._last_log=None
        self._active=destination is not None
        self._active_key=active_key
        # One native panel, two presentations. Critical/caution alerts replace
        # Intel temporarily; clearing the last warning restores the same jump.
        # Advisory notices never replace active destination intelligence.
        alert_enabled=prefs.get('alert_overlay',False)
        intel_active=destination is not None and prefs['intel_overlay']
        self.alert_status=self.alert_error or ('Waiting for confirmed warnings' if alert_enabled else 'Warning overlay disabled')
        if alert_enabled and warning is not None and (warning.severity!=ADVISORY or not intel_active):
            if self._show_alert(warning,prefs,destination):
                self.status='Intel paused by SENTINEL ALERT' if intel_active else 'Waiting for quantum travel or known gateway'
                if intel_active:self._record_live(destination,self.status)
                return
        if alert_preview_allowed and time.monotonic()<self.alert_preview_until and warning is None and not intel_active:
            if self._show_alert(self.alert_example,prefs,destination,preview=True):
                return
        # A real quantum event has priority over the synthetic Intel preview.
        preview=time.monotonic()<self.preview_until and destination is None
        if not preview and not prefs['intel_overlay']:
            self.status='Overlay disabled'
            self.hide()
            self._record_live(destination,self.status)
            return
        if not preview and destination is None:
            self.status='Waiting for quantum travel or known gateway'
            self.hide()
            return
        if self.error:
            self.status=self.error
            self.hide()
            self._record_live(destination,self.status)
            return
        try:
            rect=self._target(preview,prefs,'intel')
            if not rect:
                self.status=self.foreground.status
                if preview and 'recognized Star Citizen' not in self.last_preview:
                    self.last_preview='Preview waiting: '+self.status
                self.hide()
                self._record_live(destination,self.status)
                return
            if not placement(rect,(prefs.get('intel_position') or prefs['intel_corner']),prefs['intel_scale']):
                self.status='Game client area is too small for the overlay'
                self.hide()
                self._record_live(destination,self.status)
                return
            if self.native is None:
                self.native=NativeOverlay()
            view=self.example if preview else content_for(destination,catalogue,live=live_intel)
            self.native.show(view,rect,(prefs.get('intel_position') or prefs['intel_corner']),prefs['intel_scale'],prefs['intel_opacity'])
            self.status='Preview submitted to Windows' if preview else 'Live overlay submitted to Windows'
            if preview:
                # Do not let a later app preview overwrite successful game preview.
                if self.foreground.status.startswith('Star Citizen'):
                    self.last_preview='Preview submitted over recognized Star Citizen window'
                elif 'recognized Star Citizen' not in self.last_preview:
                    self.last_preview='Preview submitted over SENTINEL; Alt-Tab into game'
            self._record_live(destination,self.status,submitted=True)
        except Exception as exc:
            self.error='Windows overlay could not render. Use Preview overlay to retry.'
            self.status=self.error
            self._record_live(destination,self.status)
            log.warning('Intel overlay Windows error: %s',type(exc).__name__)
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
        expected=placement(rect,'Top right',100)
        test_point=W.POINT(expected[0]+10,expected[1]+10)
        underlying=WindowFromPoint(test_point)
        panel.show(preview_content(),rect,'Top right',100,92)
        assert IsWindowVisible(panel.hwnd)
        assert GetWindowLong(panel.hwnd,-20)&EXTENDED==EXTENDED
        assert GetForegroundWindow()==before, 'Overlay stole focus'
        assert panel.paint_count>0 and panel.last_render_sample==bytes((0x51,0x51,0xd9)), 'Native layered bitmap did not draw/upload'
        r=W.RECT();assert GetWindowRect(panel.hwnd,ctypes.byref(r))
        assert (r.left,r.top,r.right-r.left,r.bottom-r.top)==panel.bounds
        # Reproduce a game reasserting topmost during a flight-mode switch.
        assert SetWindowPos(target,W.HWND(-1),0,0,0,0,0x0010|0x0001|0x0002)
        panel.raise_next=0
        panel.show(preview_content(),rect,'Top right',100,92)
        assert GetForegroundWindow()==before, 'Topmost reassertion stole focus'
        hwnd=get_next(panel.hwnd,2)  # GW_HWNDNEXT: downward in Z order
        for _ in range(500):
            if not hwnd or hwnd==target:break
            hwnd=get_next(hwnd,2)
        assert hwnd==target, 'Overlay did not appear above target'
        point=W.POINT(r.left+10,r.top+10)
        assert SendMessage(panel.hwnd,0x84,0,0)==-1, 'Overlay hit test is not transparent'
        # Headless runners can report no WindowFromPoint on their inactive
        # desktop. If input hit testing works, the underlying HWND must remain
        # unchanged; never claim an actual physical click was tested.
        hit=WindowFromPoint(point)
        assert hit!=panel.hwnd, 'Overlay intercepted pointer hit-test'
        if underlying==target:assert hit==target, 'Overlay blocked target'
        else:print('Input desktop hit-test target unavailable; verified layered transparency and HTTRANSPARENT message.')

        previous_paints=panel.paint_count
        for level in COLORS:
            alert=example_view(level)
            panel.show(alert,rect,'Mid-Left',100,95)
            assert panel.content==alert and panel.paint_count>previous_paints
            assert panel.bounds==placement(rect,'Mid-Left',100,alert.height)
            assert panel.last_render_sample==bytes.fromhex(COLORS[level])[::-1]
            assert GetForegroundWindow()==before
            assert SendMessage(panel.hwnd,0x84,0,0)==-1
            previous_paints=panel.paint_count
        panel.show(preview_gateway_content(),rect,(250,750),100,92)
        assert panel.bounds==placement(rect,(250,750),100)
        displays=monitors()
        assert all(k.startswith('DISPLAY') and r[2]>r[0] and r[3]>r[1] for k,r in displays.items()), 'Invalid monitor enumeration'
        assert panel.paint_count>previous_paints and panel.content.interstellar, 'Gateway overlay did not paint'
        assert GetForegroundWindow()==before, 'Gateway overlay stole focus'
        panel.hide()
        assert not IsWindowVisible(panel.hwnd), 'Overlay did not hide'
    finally:
        panel.close()
        if target:DestroyWindow(target)
        if registered:UnregisterClass(name,panel.instance)

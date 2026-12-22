"""Per-user Windows installation and uninstall. No elevation or arbitrary install paths."""
from contextlib import contextmanager, nullcontext
import ctypes
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

from .updater import APP, HELPER, MARKER, _check_install
from .version import VERSION

INSTALL_MARKER='sentinel-installed.json'
PORTABLE_MARKER='sentinel-portable.txt'
PRODUCT='REDLINE SENTINEL'
REGISTRY=r'Software\Microsoft\Windows\CurrentVersion\Uninstall\REDLINE.SENTINEL'
FILES=(APP,HELPER,MARKER,'settings.toml','field_map.toml','ship_classes.toml','weapon_names.toml',
       'README.md','LICENSE','CREDITS.md','PRIVACY.md','ui_state.json','preferences.json',
       'intel_catalogue.json','my_fleet.txt')
DIRS=('_internal','defaults','sounds','schema','data','third_party','Recorder','logs')
RUNTIME={APP.casefold(),HELPER.casefold(),MARKER.casefold(),INSTALL_MARKER.casefold(),
         PORTABLE_MARKER.casefold(),'_internal','cache','readme.md','license','credits.md','privacy.md'}


@dataclass(frozen=True)
class InstallPaths:
    root: Path
    data: Path
    start: Path
    desktop: Path
    registry: str=REGISTRY


def _known_folder(guid):
    if os.name!='nt':raise OSError('Windows known folders are unavailable.')
    from ctypes import wintypes
    folder=(ctypes.c_ubyte*16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    result=ctypes.c_wchar_p()
    shell=ctypes.WinDLL('shell32',use_last_error=True)
    ole=ctypes.WinDLL('ole32')
    shell.SHGetKnownFolderPath.argtypes=[ctypes.c_void_p,wintypes.DWORD,wintypes.HANDLE,ctypes.POINTER(ctypes.c_wchar_p)]
    shell.SHGetKnownFolderPath.restype=ctypes.c_long
    ole.CoTaskMemFree.argtypes=[ctypes.c_void_p];ole.CoTaskMemFree.restype=None
    if shell.SHGetKnownFolderPath(ctypes.byref(folder),0x4000,None,ctypes.byref(result))!=0:
        raise OSError('Could not locate a Windows known folder.')
    try:return Path(result.value)
    finally:ole.CoTaskMemFree(ctypes.cast(result,ctypes.c_void_p))


def windows_paths():
    local=_known_folder('F1B32785-6FBA-4FCF-9D55-7B8E7F157091').resolve()
    programs=_known_folder('A77F5D77-2E2B-44C3-A6A2-ABA601054A51')
    desktop=_known_folder('B4BFCC3A-DB2C-424C-B029-7FE99A87C641')
    return InstallPaths(local/'Programs'/PRODUCT,local/'REDLINE'/'SENTINEL',
                        programs/(PRODUCT+'.lnk'),desktop/(PRODUCT+'.lnk'))


def _same(a,b):
    return os.path.normcase(os.path.abspath(a))==os.path.normcase(os.path.abspath(b))


def _plain(path):
    info=path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
        raise ValueError('Links and junctions are not supported in installation data.')
    return info


def _copy(path,target):
    info=_plain(path)
    if stat.S_ISDIR(info.st_mode):
        target.mkdir()
        for child in path.iterdir():_copy(child,target/child.name)
    elif stat.S_ISREG(info.st_mode):shutil.copy2(path,target)
    else:raise ValueError('Unsupported file in installation data.')


def _assert_plain_tree(path):
    info=_plain(path)
    if stat.S_ISDIR(info.st_mode):
        for child in path.iterdir():_assert_plain_tree(child)
    elif not stat.S_ISREG(info.st_mode):raise ValueError('Unsupported file in installation data.')


def read_marker(root):
    try:
        root=Path(root);_plain(root);p=root/INSTALL_MARKER;_plain(p)
        if p.stat().st_size>2048:return None
        obj=json.loads(p.read_text(encoding='utf-8'))
        if (obj.get('format')==1 and isinstance(obj.get('id'),str) and
                re.fullmatch('[a-f0-9]{32}',obj['id']) and type(obj.get('desktop')) is bool):
            return obj
    except (OSError,ValueError,TypeError,AttributeError):pass
    return None


class WindowsRegistration:
    """HKCU Programs & Features plus real Windows shell links (no shell scripting)."""
    def __init__(self,paths):
        self.paths=paths

    def _values(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.paths.registry) as key:
                return {name:winreg.QueryValueEx(key,name)[0] for name in ('SentinelInstallId','InstallLocation')}
        except FileNotFoundError:return None

    def exists(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.paths.registry):return True
        except FileNotFoundError:return False

    def matches(self,marker):
        values=self._values()
        return bool(marker and values and values['SentinelInstallId']==marker['id'] and
                    isinstance(values['InstallLocation'],str) and _same(values['InstallLocation'],self.paths.root))

    @contextmanager
    def _shell(self):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:yield win32com.client.Dispatch('WScript.Shell')
        finally:pythoncom.CoUninitialize()

    def shortcut_matches(self,path):
        if not path.is_file():return False
        _plain(path)
        with self._shell() as shell:
            return _same(shell.CreateShortcut(str(path)).TargetPath,self.paths.root/APP)

    def check_available(self,desktop):
        if self.exists():raise FileExistsError('An existing SENTINEL registration must be removed or repaired first.')
        for link in (self.paths.start, self.paths.desktop) if desktop else (self.paths.start,):
            if os.path.lexists(link):raise FileExistsError('A Start menu or desktop shortcut already exists.')

    def _shortcut(self,path):
        if os.path.lexists(path):
            if self.shortcut_matches(path):return
            raise FileExistsError('A conflicting Windows shortcut exists.')
        path.parent.mkdir(parents=True,exist_ok=True)
        with self._shell() as shell:
            link=shell.CreateShortcut(str(path))
            link.TargetPath=str(self.paths.root/APP)
            link.WorkingDirectory=str(self.paths.root)
            link.Description='REDLINE SENTINEL'
            link.IconLocation=str(self.paths.root/APP)+',0'
            link.Save()

    def register(self,marker,version,repair=False):
        import winreg
        existed=self.exists()
        if existed and not (repair and self.matches(marker)):
            raise FileExistsError('An existing SENTINEL registration must be removed or repaired first.')
        p=self.paths
        links=(p.start,p.desktop) if marker['desktop'] else (p.start,)
        created_links=[link for link in links if not os.path.lexists(link)]
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,p.registry,0,winreg.KEY_WRITE) as key:
                strings={'SentinelInstallId':marker['id'],'InstallLocation':str(p.root),'DisplayName':PRODUCT,
                         'DisplayVersion':version,'Publisher':'REDLINE','DisplayIcon':str(p.root/APP)+',0',
                         'UninstallString':subprocess.list2cmdline([str(p.root/HELPER),'--uninstall']),
                         'URLInfoAbout':'https://github.com/ValleryJS/T.A.C.O'}
                for name,value in strings.items():winreg.SetValueEx(key,name,0,winreg.REG_SZ,value)
                for name in ('NoModify','NoRepair'):winreg.SetValueEx(key,name,0,winreg.REG_DWORD,1)
            for link in links:self._shortcut(link)
        except Exception:
            if not existed:
                for link in created_links:
                    try:
                        if self.shortcut_matches(link):link.unlink()
                    except Exception:pass
                try:winreg.DeleteKey(winreg.HKEY_CURRENT_USER,p.registry)
                except OSError:pass
            raise

    def refresh(self,marker,version):
        import winreg
        if not self.matches(marker):raise ValueError('Installation registration does not match.')
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.paths.registry,0,winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key,'DisplayVersion',0,winreg.REG_SZ,version)
        if not self.paths.start.exists():self._shortcut(self.paths.start)
        if marker['desktop'] and not self.paths.desktop.exists():self._shortcut(self.paths.desktop)

    def remove(self,marker):
        import winreg
        if not self.matches(marker):return False
        for link in (self.paths.start,self.paths.desktop):
            if self.shortcut_matches(link):link.unlink()
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,self.paths.registry)
        return True

    def display_version(self):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.paths.registry) as key:
            return winreg.QueryValueEx(key,'DisplayVersion')[0]


@contextmanager
def install_lock(paths):
    """Prevent concurrent managed app/update/uninstall within this Windows user."""
    if os.name!='nt':
        yield
        return
    import msvcrt
    paths.data.mkdir(parents=True,exist_ok=True);_plain(paths.data)
    if os.path.lexists(paths.data/'installation.lock'):_plain(paths.data/'installation.lock')
    with (paths.data/'installation.lock').open('a+b') as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:raise OSError('Close SENTINEL, including its tray icon, and retry.') from exc
        try:yield
        finally:
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)


def registered(paths,registration):
    marker=read_marker(paths.root)
    try:return bool(marker and registration.matches(marker) and _check_install(paths.root))
    except (OSError,ValueError):return False


def install_copy(source,paths,registration,desktop=True):
    """Create a dedicated installation atomically, retaining the original copy."""
    source=Path(source).resolve()
    if _same(source,paths.root) or source in paths.root.parents or paths.root in source.parents:
        raise ValueError('The source and installation folder must be separate.')
    if _check_install(source)!=VERSION:raise ValueError('The extracted package version does not match.')
    if os.path.lexists(paths.root):raise FileExistsError('The installation folder already exists.')
    registration.check_available(desktop)
    paths.root.parent.mkdir(parents=True,exist_ok=True);_plain(paths.root.parent)
    marker={'format':1,'id':uuid.uuid4().hex,'desktop':bool(desktop)}
    with tempfile.TemporaryDirectory(prefix='.sentinel-install-',dir=paths.root.parent) as tmp:
        stage=Path(tmp)/PRODUCT;stage.mkdir()
        for name in (*FILES,*DIRS):
            p=source/name
            if os.path.lexists(p):_copy(p,stage/name)
        if _check_install(stage)!=VERSION or not (stage/'schema'/'sc_telemetry_5.0.desc').is_file():
            raise ValueError('Incomplete extracted SENTINEL package.')
        (stage/INSTALL_MARKER).write_text(json.dumps(marker),encoding='utf-8')
        if os.path.lexists(paths.root):raise FileExistsError('The installation folder already exists.')
        stage.rename(paths.root)
        try:registration.register(marker,VERSION)
        except BaseException:
            try:registration.remove(marker)
            finally:shutil.rmtree(paths.root)
            raise
    return paths.root


def uninstall_copy(paths,registration):
    """Preserve user files, remove only the registered canonical app folder."""
    marker=read_marker(paths.root)
    if not marker or not registration.matches(marker):raise ValueError('Not a registered SENTINEL installation.')
    version=_check_install(paths.root)
    _plain(paths.root.parent)
    _assert_plain_tree(paths.root)
    paths.data.mkdir(parents=True,exist_ok=True);_plain(paths.data)
    backup=paths.data/('uninstalled-data-'+uuid.uuid4().hex[:8])
    backup.mkdir()
    try:
        for item in paths.root.iterdir():
            if item.name.casefold() not in RUNTIME:_copy(item,backup/item.name)
    except BaseException:
        shutil.rmtree(backup);raise
    removed=paths.root.with_name(paths.root.name+'.removed-'+uuid.uuid4().hex[:8])
    paths.root.rename(removed)
    try:
        if not registration.remove(marker):raise ValueError('Installation registration changed during uninstall.')
    except BaseException:
        removed.rename(paths.root)
        try:registration.register(marker,version,repair=True)
        except Exception:pass
        raise
    # Any previously retained rollback folders remain untouched; no broad deletion.
    try:shutil.rmtree(removed)
    except OSError:return backup,removed
    return backup,None


def launch_app(root,args=()):
    return subprocess.Popen([str(Path(root)/APP),*args],cwd=root,
        env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'},close_fds=True)


def first_run(source,force=False):
    """Return True to start the current copy, False if setup launched/was cancelled."""
    if os.name!='nt' or not getattr(sys,'frozen',False):return True
    paths=windows_paths();reg=WindowsRegistration(paths);source=Path(source)
    if _same(source,paths.root):
        if not registered(paths,reg):raise ValueError('The installed copy is not registered. Reinstall from an extracted package.')
        return True
    if not force and (source/PORTABLE_MARKER).is_file():return True
    from .install_ui import show_setup
    return show_setup(source,paths,reg)


def installed_launch_lock(source):
    if os.name!='nt' or not getattr(sys,'frozen',False):return nullcontext()
    paths=windows_paths()
    if _same(source,paths.root):return install_lock(paths)
    return nullcontext()


def smoke_test(source,marker_path):
    """Exercise the actual frozen installation, Windows registration and shortcut API in isolation."""
    with tempfile.TemporaryDirectory(prefix='sentinel-install-smoke-') as tmp:
        base=Path(tmp).resolve()
        paths=InstallPaths(base/'Programs'/PRODUCT,base/'data',base/'Start'/'sentinel.lnk',
                           base/'Desktop'/'sentinel.lnk',REGISTRY+'.Smoke.'+uuid.uuid4().hex)
        reg=WindowsRegistration(paths)
        try:
            with install_lock(paths):root=install_copy(source,paths,reg,True)
            if not registered(paths,reg) or reg.display_version()!=VERSION or not reg.shortcut_matches(paths.start) or not reg.shortcut_matches(paths.desktop):
                raise RuntimeError('Installer registration or shortcuts failed')
            marker=base/'startup.ok'
            proc=launch_app(root,('--startup-smoke-test',str(marker)))
            try:
                if proc.wait(timeout=60)!=0 or not marker.is_file():raise RuntimeError('Installed app startup failed')
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
            current=read_marker(root)
            reg.refresh(current,'0.0.0-alpha')
            if reg.display_version()!='0.0.0-alpha':raise RuntimeError('Registered version refresh failed')
            reg.refresh(current,VERSION)
            (root/'ui_state.json').write_text('{"master":37}',encoding='utf-8')
            (root/'Recorder').mkdir(exist_ok=True)
            (root/'Recorder'/'retained.jsonl').write_text('synthetic recording',encoding='utf-8')
            with install_lock(paths):saved,leftover=uninstall_copy(paths,reg)
            if (leftover or root.exists() or reg.exists() or paths.start.exists() or paths.desktop.exists() or
                json.loads((saved/'ui_state.json').read_text(encoding='utf-8'))['master']!=37 or
                (saved/'Recorder'/'retained.jsonl').read_text(encoding='utf-8')!='synthetic recording'):
                raise RuntimeError('Uninstaller failed to preserve data or remove registration')
        finally:
            remaining=read_marker(paths.root)
            if remaining:reg.remove(remaining)
    Path(marker_path).write_text('SENTINEL_INSTALL_OK\n',encoding='utf-8')

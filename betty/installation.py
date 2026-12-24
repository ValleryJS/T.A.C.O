"""Per-user Windows installation and uninstall. No elevation; dedicated, validated local installation paths."""
from contextlib import contextmanager, nullcontext
import ctypes
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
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


def windows_paths(default=False):
    local=_known_folder('F1B32785-6FBA-4FCF-9D55-7B8E7F157091').resolve()
    programs=_known_folder('A77F5D77-2E2B-44C3-A6A2-ABA601054A51')
    desktop=_known_folder('B4BFCC3A-DB2C-424C-B029-7FE99A87C641')
    paths=InstallPaths(local/'Programs'/PRODUCT,local/'REDLINE'/'SENTINEL',
                        programs/(PRODUCT+'.lnk'),desktop/(PRODUCT+'.lnk'))
    if default:return paths
    return discover_paths(paths,WindowsRegistration(paths))


def discover_paths(default,registration):
    """The existing v0.1.15 HKCU entry already contains the installation path."""
    values=registration._values()
    if not values:return default
    raw=values.get('InstallLocation')
    if not isinstance(raw,str) or not Path(raw).is_absolute() or Path(raw)==Path(raw).parent:
        raise ValueError('The registered SENTINEL installation path is invalid.')
    return replace(default,root=Path(os.path.abspath(raw)))


def _overlap(a,b):
    return _same(a,b) or any(_same(p,b) for p in a.parents) or any(_same(p,a) for p in b.parents)


def _check_ancestors(path):
    for p in reversed((path,*path.parents)):
        if os.path.lexists(p):
            info=_plain(p)
            if not stat.S_ISDIR(info.st_mode):raise ValueError('The installation path contains a file.')


def destination_paths(source,paths,raw):
    """Require a new dedicated directory, on a local fixed drive; never merge."""
    if not str(raw).strip():raise ValueError('Choose an installation folder.')
    target=Path(raw)
    if not target.is_absolute() or '..' in target.parts or target==target.parent:
        raise ValueError('Choose an absolute path for a new dedicated folder.')
    if os.name=='nt':
        if target.drive.startswith(chr(92)*2) or ctypes.windll.kernel32.GetDriveTypeW(str(target.anchor))!=3:
            raise ValueError('Choose a local fixed drive, not a network or removable drive.')
        for part in target.parts[1:]:
            if (part.endswith((' ','.')) or re.search(r'[<>:"|?*\x00-\x1f]',part)
                    or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}):
                raise ValueError('The installation path contains an invalid folder name.')
    target=Path(os.path.abspath(target))
    source=Path(source).resolve()
    if _overlap(source,target) or _overlap(paths.data,target):
        raise ValueError('Choose a folder separate from the current app and SENTINEL user data.')
    if os.path.lexists(target):raise FileExistsError('Choose a new folder that does not already exist.')
    _check_ancestors(target.parent)
    return replace(paths,root=target)


def _tree_size(path):
    info=_plain(path)
    if stat.S_ISDIR(info.st_mode):return sum(_tree_size(child) for child in path.iterdir())
    if not stat.S_ISREG(info.st_mode):raise ValueError('Unsupported file in installation data.')
    return info.st_size


def required_space(source,move=False):
    source=Path(source)
    sizes=_tree_size(source) if move else sum(_tree_size(source/name) for name in (*FILES,*DIRS)
                                               if os.path.lexists(source/name))
    return sizes+16*1024**2  # filesystem allocation / bookkeeping headroom


def available_space(target):
    existing=Path(target)
    while not existing.exists() and existing!=existing.parent:existing=existing.parent
    return shutil.disk_usage(existing).free


def check_space(source,target,move=False):
    if available_space(target)<required_space(source,move):
        raise OSError('Not enough free disk space for installation.')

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

    def at(self,paths):return WindowsRegistration(paths)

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
        if self.startup_enabled():self.set_startup(False)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,self.paths.registry)
        return True

    def _startup_name(self):
        return self.paths.registry.rsplit('\\',1)[-1]

    def _startup_command(self):
        # Always quote the full executable path (even when it contains no spaces).
        return '"'+str(self.paths.root/APP)+'"'

    def startup_enabled(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
                return winreg.QueryValueEx(key,self._startup_name())[0]==self._startup_command()
        except FileNotFoundError:return False

    def set_startup(self,enabled):
        """Own only our exact command; never overwrite another startup program."""
        import winreg
        path=r'Software\Microsoft\Windows\CurrentVersion\Run'
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_QUERY_VALUE|winreg.KEY_SET_VALUE) as key:
            try:existing=winreg.QueryValueEx(key,self._startup_name())[0]
            except FileNotFoundError:existing=None
            if existing is not None and existing!=self._startup_command():
                raise ValueError('A conflicting startup entry exists. Remove it in Windows first.')
            if enabled:winreg.SetValueEx(key,self._startup_name(),0,winreg.REG_SZ,self._startup_command())
            elif existing is not None:winreg.DeleteValue(key,self._startup_name())

    def display_version(self):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,self.paths.registry) as key:
            return winreg.QueryValueEx(key,'DisplayVersion')[0]


@contextmanager
def install_lock(paths,timeout=0):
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
        deadline=time.monotonic()+max(0,timeout)
        while True:
            try:
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError as exc:
                if time.monotonic()>=deadline:
                    raise OSError('Close SENTINEL, including its tray icon, and retry.') from exc
                time.sleep(.25)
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
    paths=destination_paths(source,paths,paths.root)
    check_space(source,paths.root)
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


def relocate_copy(paths,registration,destination):
    """Copy the entire managed tree, then switch HKCU registration and links.

    The caller holds the per-user lock and has waited for the old process.
    Keep the old tree until the new executable can be launched.
    """
    marker=read_marker(paths.root)
    if not marker or not registered(paths,registration):
        raise ValueError('This is not the registered SENTINEL installation.')
    new=destination_paths(paths.root,paths,destination)
    _check_ancestors(paths.root)
    _assert_plain_tree(paths.root)
    check_space(paths.root,new.root,move=True)
    version=_check_install(paths.root)
    new.root.parent.mkdir(parents=True,exist_ok=True)
    _check_ancestors(new.root.parent)
    newreg=registration.at(new)
    startup=getattr(registration,'startup_enabled',lambda:False)()
    # Never overwrite unrelated shortcuts.
    for link in (paths.start,paths.desktop) if marker['desktop'] else (paths.start,):
        if os.path.lexists(link) and not registration.shortcut_matches(link):
            raise FileExistsError('A conflicting Windows shortcut exists.')
    with tempfile.TemporaryDirectory(prefix='.sentinel-move-',dir=new.root.parent) as tmp:
        stage=Path(tmp)/PRODUCT
        _copy(paths.root,stage)
        if _check_install(stage)!=version or read_marker(stage)!=marker:
            raise ValueError('The copied installation failed validation.')
        if os.path.lexists(new.root):raise FileExistsError('The destination folder already exists.')
        stage.rename(new.root)
        try:
            if not registration.remove(marker):
                raise ValueError('Installation registration changed during relocation.')
            newreg.register(marker,version)
            if startup:newreg.set_startup(True)
        except BaseException:
            # Do not destroy either tree if registration recovery itself fails.
            if newreg.matches(marker):newreg.remove(marker)
            registration.register(marker,version,repair=True)
            if startup:registration.set_startup(True)
            shutil.rmtree(new.root)
            raise
        # The old executable is closed. Rename rather than delete before launch.
        old=paths.root.with_name(paths.root.name+'.moved-'+uuid.uuid4().hex[:8])
        try:paths.root.rename(old)
        except BaseException:
            newreg.remove(marker)
            registration.register(marker,version,repair=True)
            if startup:registration.set_startup(True)
            shutil.rmtree(new.root)
            raise
    return new,old


def rollback_relocation(paths,registration,new,old):
    marker=read_marker(new.root)
    newreg=registration.at(new)
    if not marker or not newreg.matches(marker) or os.path.lexists(paths.root):
        raise ValueError('Cannot safely roll back the move; both copies have been retained.')
    startup=getattr(newreg,'startup_enabled',lambda:False)()
    if not newreg.remove(marker):raise ValueError('Registration changed after relocation.')
    old.rename(paths.root)
    registration.register(marker,_check_install(paths.root))
    if startup:registration.set_startup(True)
    shutil.rmtree(new.root)


def finish_relocation(old):
    # Only the unique old tree from this transaction is removed.
    try:shutil.rmtree(old)
    except OSError:return old
    return None


def launch_relocator(source,destination):
    if os.name!='nt' or not getattr(sys,'frozen',False):
        raise ValueError('Relocation requires the installed Windows build.')
    paths=windows_paths();reg=WindowsRegistration(paths)
    if not _same(source,paths.root) or not registered(paths,reg):
        raise ValueError('This is not the registered SENTINEL installation.')
    dest=destination_paths(paths.root,paths,destination)
    check_space(paths.root,dest.root,move=True)
    job=Path(tempfile.mkdtemp(prefix='sentinel-relocate-'))
    helper=job/HELPER
    shutil.copy2(paths.root/HELPER,helper)
    subprocess.Popen([str(helper),'--relocate',read_marker(paths.root)['id'],str(dest.root),str(os.getpid())],
                     cwd=job,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'},close_fds=True)

def uninstall_copy(paths,registration):
    """Preserve user files, remove only the registered canonical app folder."""
    marker=read_marker(paths.root)
    if not marker or not registration.matches(marker):raise ValueError('Not a registered SENTINEL installation.')
    version=_check_install(paths.root)
    _check_ancestors(paths.root)
    _assert_plain_tree(paths.root)
    paths.data.mkdir(parents=True,exist_ok=True);_plain(paths.data)
    backup=paths.data/('uninstalled-data-'+uuid.uuid4().hex[:8])
    backup.mkdir()
    try:
        for item in paths.root.iterdir():
            if item.name.casefold() not in RUNTIME:_copy(item,backup/item.name)
    except BaseException:
        shutil.rmtree(backup);raise
    startup=getattr(registration,'startup_enabled',lambda:False)()
    removed=paths.root.with_name(paths.root.name+'.removed-'+uuid.uuid4().hex[:8])
    paths.root.rename(removed)
    try:
        if not registration.remove(marker):raise ValueError('Installation registration changed during uninstall.')
    except BaseException:
        removed.rename(paths.root)
        try:
            registration.register(marker,version,repair=True)
            if startup:registration.set_startup(True)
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
    if _same(source,paths.root) and (reg.exists() or read_marker(source)):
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
            reg.set_startup(True)
            if not reg.startup_enabled():raise RuntimeError('Optional Windows startup registration failed')
            reg.refresh(current,'0.0.0-alpha')
            if reg.display_version()!='0.0.0-alpha':raise RuntimeError('Registered version refresh failed')
            reg.refresh(current,VERSION)
            (root/'ui_state.json').write_text('{"master":37}',encoding='utf-8')
            (root/'Recorder').mkdir(exist_ok=True)
            (root/'Recorder'/'retained.jsonl').write_text('synthetic recording',encoding='utf-8')
            # The legacy format-1 marker and registry are preserved across the move.
            original=paths
            custom=base/'Alternate location'/'Custom SENTINEL'
            (root/'custom.txt').write_text('custom asset',encoding='utf-8')
            with install_lock(paths):paths,old=relocate_copy(paths,reg,custom)
            reg=WindowsRegistration(paths);root=paths.root
            if not reg.startup_enabled():raise RuntimeError('Startup entry did not follow moved installation')
            if (original.root.exists() or discover_paths(original,reg)!=paths or
                read_marker(root)!=current or not registered(paths,reg) or
                not reg.shortcut_matches(paths.start) or not reg.shortcut_matches(paths.desktop) or
                (root/'custom.txt').read_text(encoding='utf-8')!='custom asset'):
                raise RuntimeError('Migrated registration, marker or custom files failed')
            marker.unlink()
            proc=launch_app(root,('--startup-smoke-test',str(marker)))
            try:
                if proc.wait(timeout=60)!=0 or not marker.is_file():raise RuntimeError('Moved app startup failed')
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
            if finish_relocation(old) or old.exists():raise RuntimeError('Old installation cleanup failed')
            with install_lock(paths):saved,leftover=uninstall_copy(paths,reg)
            if (leftover or root.exists() or reg.exists() or reg.startup_enabled() or paths.start.exists() or paths.desktop.exists() or
                json.loads((saved/'ui_state.json').read_text(encoding='utf-8'))['master']!=37 or
                (saved/'Recorder'/'retained.jsonl').read_text(encoding='utf-8')!='synthetic recording'):
                raise RuntimeError('Uninstaller failed to preserve data or remove registration')
        finally:
            remaining=read_marker(paths.root)
            if remaining:reg.remove(remaining)
    Path(marker_path).write_text('SENTINEL_INSTALL_OK\n',encoding='utf-8')

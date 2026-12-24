"""Opt-in installed and portable Windows preview updates, limited to official GitHub release assets.

The caller checks the SHA-256 from GitHub TLS metadata; this is integrity checking,
not Authenticode signing. Never execute arbitrary update URLs or an unverified ZIP.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import os
import sys
import tempfile
import time
import uuid
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
import zipfile

import tomlkit

from .version import VERSION

REPO = 'ValleryJS/T.A.C.O'
API = f'https://api.github.com/repos/{REPO}/releases?per_page=100'
APP = 'REDLINE SENTINEL.exe'
HELPER = 'SentinelUpdater.exe'
MARKER = 'sentinel-version.txt'
MAX_DOWNLOAD = 250 * 1024**2
MAX_EXTRACTED = 1024 * 1024**2
RENAME_RETRY_SECONDS = 12
TRANSIENT_WINDOWS_ERRORS = {5, 32, 33, 1224}
CONFIGS = ('settings.toml', 'field_map.toml', 'ship_classes.toml', 'weapon_names.toml')
HOSTS = {'api.github.com','github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}


@dataclass(frozen=True)
class Update:
    version: str
    url: str
    digest: str
    size: int


def version_key(value):
    m = re.fullmatch(r'v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:\.([1-9]\d*))?-alpha', value or '')
    if not m:
        raise ValueError('Not a SENTINEL alpha version')
    return tuple(int(part or 0) for part in m.groups())


def select_update(releases, current=VERSION):
    current_key = version_key(current)
    valid = []
    for row in releases:
        if not isinstance(row, dict) or row.get('draft') or not row.get('prerelease'):
            continue
        tag = row.get('tag_name','')
        try:
            key = version_key(tag)
        except (ValueError,TypeError):
            continue
        if key <= current_key:
            continue
        version = tag.removeprefix('v')
        name = f'REDLINE-SENTINEL-v{version}-windows.zip'
        expected = f'https://github.com/{REPO}/releases/download/{tag}/{name}'
        for asset in row.get('assets',[]):
            digest = asset.get('digest') or ''
            size = asset.get('size')
            if (asset.get('name') == name and asset.get('browser_download_url') == expected
                    and isinstance(digest,str) and re.fullmatch('sha256:[0-9a-f]{64}',digest)
                    and type(size) is int and 0 < size <= MAX_DOWNLOAD):
                valid.append((key, Update(version,expected,digest[7:],size)))
    return max(valid,key=lambda item:item[0])[1] if valid else None


def _trusted(url):
    u = urlsplit(url)
    return u.scheme == 'https' and u.hostname in HOSTS and not u.username and not u.password and u.port in (None,443)


class _GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _trusted(newurl):
            raise ValueError('Refused a non-GitHub HTTPS update redirect.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def _open(url):
    if not _trusted(url):
        raise ValueError('Refused a non-GitHub HTTPS update URL.')
    return build_opener(_GitHubRedirect()).open(Request(url,headers={'User-Agent':f'REDLINE-SENTINEL/{VERSION}'}),timeout=15)


def check_for_update(current=VERSION):
    with _open(API) as response:
        payload = response.read(4*1024**2+1)
    if len(payload)>4*1024**2:
        raise ValueError('Release metadata too large.')
    releases=json.loads(payload)
    if not isinstance(releases,list):
        raise ValueError('Invalid release metadata.')
    return select_update(releases,current)


def download_update(update, target, progress=None):
    target=Path(target)
    digest=hashlib.sha256(); size=0; created=False
    try:
        with target.open('xb') as f:
            created=True
            with _open(update.url) as response:
                while chunk := response.read(128*1024):
                    size += len(chunk)
                    if size > update.size or size > MAX_DOWNLOAD:
                        raise ValueError('Update download exceeds published size.')
                    digest.update(chunk); f.write(chunk)
                    if progress: progress(size,update.size)
        if size!=update.size or digest.hexdigest()!=update.digest:
            raise ValueError('Update size or SHA-256 verification failed.')
    except BaseException:
        if created: target.unlink(missing_ok=True)
        raise
    return target


def _hash(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''): h.update(data)
    return h.hexdigest()


def _check_install(path):
    if not all((path/name).is_file() for name in (APP,HELPER,MARKER,'settings.toml')) or not (path/'_internal').is_dir():
        raise ValueError('Not a supported SENTINEL installation.')
    return (path/MARKER).read_text(encoding='utf-8').strip()


def can_update(path):
    if os.name!='nt' or not getattr(sys,'frozen',False):
        return False
    try:
        return _check_install(Path(path)) == VERSION
    except (OSError,ValueError):
        return False


def _extract(archive, directory):
    seen=set(); total=0
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist()
        if len(infos)>20000: raise ValueError('Update archive has too many entries.')
        for info in infos:
            raw=info.filename
            parts=PurePosixPath(raw).parts
            if (not parts or parts[0]!='REDLINE SENTINEL' or '\\' in raw or raw.startswith('/')
                    or any(p in ('.','..') or p.endswith((' ','.')) or re.search(r'[<>:"|?*\x00-\x1f]',p)
                           or p.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}
                           for p in raw.rstrip('/').split('/'))
                    or stat.S_ISLNK(info.external_attr>>16) or info.flag_bits & 1):
                raise ValueError('Unsafe path or file type in update archive.')
            key='/'.join(parts).casefold()
            if key in seen: raise ValueError('Duplicate path in update archive.')
            seen.add(key); total+=info.file_size
            if total>MAX_EXTRACTED: raise ValueError('Update archive expands beyond size limit.')
        # Staging and retained installation live on the same drive.
        if shutil.disk_usage(directory).free < total + 16 * 1024**2:
            raise OSError('Not enough free space to extract the verified update.')
        # Extract exclusively into the newly created staging directory, never over the live app.
        z.extractall(directory)
    return directory/'REDLINE SENTINEL'


def _merge_changes(old_default, old, new):
    """Keep old user modifications while retaining the new shipped defaults and new keys."""
    for key in old:
        if key not in old_default:
            if key not in new: new[key]=deepcopy(old[key])
            continue
        if key not in new: continue  # obsolete defaults stay retired; full backup retains them
        a,b,c=old_default[key],old[key],new[key]
        if isinstance(a,dict) and isinstance(b,dict) and isinstance(c,dict):
            _merge_changes(a,b,c)
        elif b != a:
            # Keep custom priority ordering but never lose newly shipped alerts.
            if key=='priority' and isinstance(b,list) and isinstance(c,list):
                new[key]=[x for x in b if x in c]+[x for x in c if x not in b]
            else: new[key]=deepcopy(b)


def _preserve(install, new):
    for name in CONFIGS:
        prior, baseline, incoming = install/name, install/'defaults'/name, new/name
        if prior.is_file() and baseline.is_file() and incoming.is_file():
            if prior.read_bytes() != baseline.read_bytes():
                try:
                    old=tomlkit.parse(prior.read_text(encoding='utf-8-sig'))
                    defaults=tomlkit.parse(baseline.read_text(encoding='utf-8-sig'))
                    target=tomlkit.parse(incoming.read_text(encoding='utf-8-sig'))
                    _merge_changes(defaults,old,target)
                    incoming.write_text(tomlkit.dumps(target),encoding='utf-8')
                except (ValueError,TypeError,KeyError,UnicodeError) as exc:
                    # No configuration text in diagnostics; preserve the installed original.
                    raise ValueError(f'Could not safely merge custom {name}.') from exc
        elif prior.is_file() and incoming.is_file():
            # Unsupported/missing base prevents safe three-way migration. Leave live install unchanged.
            raise ValueError(f'Missing original default for {name}; cannot safely preserve settings.')
    for name in ('ui_state.json','preferences.json','intel_catalogue.json','sentinel-installed.json','sentinel-portable.txt'):
        if (install/name).is_file(): shutil.copy2(install/name,new/name)
    for name in ('Recorder','logs'):
        if (install/name).is_dir(): shutil.copytree(install/name,new/name,dirs_exist_ok=True)


def retry_rename(source,destination,timeout=RENAME_RETRY_SECONDS):
    """Retry only transient Windows sharing/access errors, never overwrite a target."""
    source=Path(source);destination=Path(destination)
    deadline=time.monotonic()+timeout
    while True:
        try:
            if os.path.lexists(destination):
                raise FileExistsError('The update destination already exists.')
            return source.rename(destination)
        except OSError as exc:
            if getattr(exc,'winerror',None) not in TRANSIENT_WINDOWS_ERRORS or time.monotonic()>=deadline:
                raise
            time.sleep(.25)


def install_update(install, archive, version, digest, on_stage=None):
    """Stage/validate before replacing; preserve old tree even on a failed rollback."""
    stage=on_stage or (lambda _:None)
    install=Path(install).resolve(); archive=Path(archive).resolve()
    stage('Validate installed layout')
    old_version=_check_install(install)
    if version_key(version)<=version_key(old_version): raise ValueError('Update is not newer than installed version.')
    stage('Verify downloaded archive')
    if archive.stat().st_size>MAX_DOWNLOAD or not re.fullmatch('[0-9a-f]{64}',digest) or _hash(archive)!=digest:
        raise ValueError('Update SHA-256 verification failed.')
    backup=install.with_name(install.name+'.backup-'+uuid.uuid4().hex[:8])
    # Antivirus scanning an empty staging directory must not make a committed
    # transaction look like a failed swap. Retain any locked temporary leftovers.
    with tempfile.TemporaryDirectory(prefix='.sentinel-stage-',dir=install.parent,ignore_cleanup_errors=True) as tmp:
        stage('Extract verified archive')
        staged=_extract(archive,Path(tmp))
        stage('Verify staged application')
        if _check_install(staged)!=version or not (staged/'schema'/'sc_telemetry_5.0.desc').is_file():
            raise ValueError('The archive does not contain the expected SENTINEL version.')
        stage('Preserve settings and records')
        _preserve(install,staged)
        stage('Move previous installation to backup')
        retry_rename(install,backup)
        stage('Activate staged installation')
        try:
            retry_rename(staged,install)
        except BaseException:
            try:retry_rename(backup,install)
            except OSError as exc:
                # The old bytes still exist in the uniquely named backup.
                raise OSError(f'Could not restore the previous folder; retained backup: {backup.name}.') from exc
            raise
    stage('Application files replaced')
    return backup


def launch_helper(install, archive, update):
    """Copy the trusted currently installed helper outside the directory it will replace."""
    install=Path(install).resolve(); archive=Path(archive).resolve()
    if not can_update(install): raise ValueError('Updates require the packaged Windows build.')
    helper=archive.parent/HELPER
    shutil.copy2(install/HELPER,helper)
    env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'}
    subprocess.Popen([str(helper),str(install),str(archive),update.version,update.digest,str(os.getpid())],
                     cwd=helper.parent,env=env,close_fds=True)

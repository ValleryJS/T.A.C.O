"""Build/verify the separate authorized CIG model pack and compact dashboard samples.
Build-only dependency: libOpenCTM (Ubuntu: libopenctm1; Zlib license), NumPy.
Never extract game files. Every original public website CTM is size/hash pinned.
"""
import argparse
import ctypes as C
import ctypes.util
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import pathlib
import re
import struct
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
import zipfile
import numpy as np

ROOT=pathlib.Path(__file__).resolve().parents[1]
MANIFEST=ROOT/'data'/'holograms.json'
COUNT=24000
MAX_CTM=40*1024**2
MAX_SAMPLE=500_000
ORIGINAL_ZIP='sentinel-rsi-holoviewer-models-v1.zip'
SAMPLE_ZIP='sentinel-hologram-samples-v1.zip'
NOTICE='CIG HoloViewer meshes and sampled geometry: Cloud Imperium Rights LLC / Cloud Imperium Rights Limited. All designs and assets remain their property; included with project owner-confirmed permission. The software license does not apply to CIG assets. Unofficial free non-commercial fan project; not affiliated with or endorsed by CIG. Source: https://robertsspaceindustries.com/en/pledge/ships\n'


def manifest():
    data=json.loads(MANIFEST.read_text(encoding='utf-8'))
    if data['schema']!=1 or any(not re.fullmatch('[a-f0-9]{20}',k) for k in data['meshes']):raise ValueError('Bad asset catalogue')
    return data


def sample_fingerprint():
    data=manifest()
    payload={'schema':data['schema'],'tag':data['tag'],'samples':COUNT,'meshes':data['meshes']}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def trusted(url):
    u=urlsplit(url)
    return u.scheme=='https' and u.hostname in ('robertsspaceindustries.com','media.robertsspaceindustries.com') and not u.username and not u.password and u.port in (None,443)


class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not trusted(newurl):raise ValueError('Unexpected RSI download redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def verify_ctm(path,entry):
    data=path.read_bytes()
    if len(data)!=entry['bytes'] or len(data)>MAX_CTM or hashlib.sha256(data).hexdigest()!=entry['sha256']:
        raise ValueError(f'Original model size/hash changed: {path.name}')
    if len(data)<20 or data[:4]!=b'OCTM':raise ValueError(f'Invalid CTM: {path.name}')
    _,method,nv,nt=struct.unpack('<I4sII',data[4:20])
    if method!=b'MG2\x00' or nv!=entry['vertices'] or nt!=entry['triangles'] or not(0<nv<=3_000_000 and 0<nt<=3_000_000):
        raise ValueError(f'Unexpected model geometry: {path.name}')


def acquire(mid,entry,raw_dir,local):
    target=raw_dir/(mid+'.ctm')
    if local:
        target=local/(mid+'.ctm')
    elif not target.exists():
        if not trusted(entry['source_url']):raise ValueError('Refused unexpected source host')
        for attempt in range(3):
            try:
                with build_opener(Redirect()).open(Request(entry['source_url'],headers={'User-Agent':'REDLINE-SENTINEL-model-pack/1','Referer':'https://robertsspaceindustries.com/en/pledge/ships'}),timeout=45) as f:
                    payload=f.read(MAX_CTM+1)
                if len(payload)>MAX_CTM:raise ValueError('Model exceeds size cap')
                target.write_bytes(payload);verify_ctm(target,entry);break
            except (OSError,ValueError):
                target.unlink(missing_ok=True)
                if attempt==2:raise
                time.sleep(2**attempt)
    verify_ctm(target,entry)
    return target


class OpenCTM:
    def __init__(self,lib=None):
        self.lib=C.CDLL(lib or ctypes.util.find_library('openctm') or 'libopenctm.so.1')
        for name,args,result in [('ctmNewContext',[C.c_uint],C.c_void_p),('ctmFreeContext',[C.c_void_p],None),('ctmLoad',[C.c_void_p,C.c_char_p],None),('ctmGetError',[C.c_void_p],C.c_uint),('ctmGetInteger',[C.c_void_p,C.c_uint],C.c_uint),('ctmGetFloatArray',[C.c_void_p,C.c_uint],C.POINTER(C.c_float)),('ctmGetIntegerArray',[C.c_void_p,C.c_uint],C.POINTER(C.c_uint))]:
            f=getattr(self.lib,name);f.argtypes=args;f.restype=result

    def read(self,path,entry):
        ctx=self.lib.ctmNewContext(0x0101)
        if not ctx:raise RuntimeError('OpenCTM allocation failed')
        try:
            self.lib.ctmLoad(ctx,str(path).encode())
            if self.lib.ctmGetError(ctx):raise ValueError(f'OpenCTM failed to decode {path.name}')
            nv=self.lib.ctmGetInteger(ctx,0x0301);nt=self.lib.ctmGetInteger(ctx,0x0302)
            if nv!=entry['vertices'] or nt!=entry['triangles']:raise ValueError('Decoded count mismatch')
            pts=np.ctypeslib.as_array(self.lib.ctmGetFloatArray(ctx,0x0602),shape=(nv*3,)).copy().reshape(-1,3)
            faces=np.ctypeslib.as_array(self.lib.ctmGetIntegerArray(ctx,0x0601),shape=(nt*3,)).copy().reshape(-1,3)
        finally:self.lib.ctmFreeContext(ctx)
        if not np.isfinite(pts).all() or faces.max()>=len(pts):raise ValueError('Invalid decoded triangle geometry')
        return pts,faces


def surface_sample(vertices,faces,seed):
    """Area-weighted barycentric surface samples of the original triangles.
    Normalize by bounding sphere; retain orientation and relative proportions.
    """
    center=(vertices.max(axis=0)+vertices.min(axis=0))/2
    pts=vertices-center
    radius=float(np.sqrt((pts*pts).sum(axis=1)).max())
    if not np.isfinite(radius) or radius<=0:raise ValueError('Degenerate mesh bounds')
    pts=pts/radius
    a,b,c=(pts[faces[:,i]] for i in range(3))
    normal=np.cross(b-a,c-a); area=np.sqrt((normal*normal).sum(axis=1))
    if not np.isfinite(area).all() or area.sum()<=0:raise ValueError('Degenerate mesh surface')
    rng=np.random.default_rng(seed)
    q=rng.choice(len(faces),size=COUNT,replace=True,p=area.astype(np.float64)/area.astype(np.float64).sum())
    uv=rng.random((COUNT,2),dtype=np.float32);root=np.sqrt(uv[:,0:1]);w0=1-root;w1=root*(1-uv[:,1:2]);w2=root*uv[:,1:2]
    sample=a[q]*w0+b[q]*w1+c[q]*w2
    n=normal[q]/np.maximum(area[q,None],1e-12)
    return np.rint(np.clip(sample,-1,1)*32767).astype(np.int16),np.rint(np.clip(n,-1,1)*127).astype(np.int8)


def validate_sample(file):
    if file.stat().st_size>MAX_SAMPLE:raise ValueError('Oversized hologram sample')
    with zipfile.ZipFile(file) as inner:
        entries=inner.infolist()
        if {v.filename for v in entries}!={'points.npy','normals.npy'} or len(entries)!=2 or any(v.file_size>COUNT*3*2+4096 for v in entries):raise ValueError('Malformed hologram sample archive')
    with np.load(file,allow_pickle=False) as pack:
        if set(pack.files)!={'points','normals'} or pack['points'].shape!=(COUNT,3) or pack['points'].dtype!=np.int16 or pack['normals'].shape!=(COUNT,3) or pack['normals'].dtype!=np.int8:
            raise ValueError('Malformed hologram sample')


def install_samples(archive,dest):
    data=manifest();names={f'{mid}.npz' for mid in data['meshes']};dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        info=z.infolist();expected=names|{'manifest.sha256','NOTICE.txt'}
        if {v.filename for v in info}!=expected or len(info)!=len(expected):raise ValueError('Unexpected sample archive entries')
        if z.read('manifest.sha256').decode().strip()!=sample_fingerprint():raise ValueError('Sample pack catalogue mismatch')
        for entry in info:
            if entry.filename in names:
                if entry.file_size>MAX_SAMPLE:raise ValueError('Oversized sample archive entry')
                target=dest/entry.filename;target.write_bytes(z.read(entry));validate_sample(target)
    print(f'Validated {len(names)} sample files',flush=True)


def build(args):
    data=manifest();out=args.output;out.mkdir(parents=True,exist_ok=True);samples=args.samples;samples.mkdir(parents=True,exist_ok=True)
    decoder=OpenCTM(args.library)
    with tempfile.TemporaryDirectory(prefix='sentinel-holos-') as tmp:
        raw=pathlib.Path(tmp)
        # Bounded concurrent downloads only; decode in sequence to limit RAM.
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs={mid:pool.submit(acquire,mid,entry,raw,args.local_mesh_dir) for mid,entry in data['meshes'].items()}
            with zipfile.ZipFile(out/ORIGINAL_ZIP,'w',compression=zipfile.ZIP_STORED) as original,zipfile.ZipFile(out/SAMPLE_ZIP,'w',compression=zipfile.ZIP_STORED) as packed:
                original.writestr('NOTICE.txt',NOTICE);original.write(MANIFEST,'catalogue.json');packed.writestr('NOTICE.txt',NOTICE);packed.writestr('manifest.sha256',sample_fingerprint())
                for i,(mid,entry) in enumerate(data['meshes'].items(),1):
                    path=jobs[mid].result();original.write(path,'meshes/'+mid+'.ctm')
                    v,f=decoder.read(path,entry);pts,n=surface_sample(v,f,int(entry['sha256'][:16],16));target=samples/(mid+'.npz');np.savez_compressed(target,points=pts,normals=n);validate_sample(target);packed.write(target,target.name)
                    if i%20==0 or i==len(jobs):print(f'{i}/{len(jobs)} original models decoded and sampled',flush=True)
    print(f'Archives: {out/ORIGINAL_ZIP}, {out/SAMPLE_ZIP}',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--local-mesh-dir',type=pathlib.Path);ap.add_argument('--library');ap.add_argument('--output',type=pathlib.Path,default=ROOT/'build'/'holo-pack');ap.add_argument('--samples',type=pathlib.Path,default=ROOT/'data'/'holograms');ap.add_argument('--install-samples',type=pathlib.Path);args=ap.parse_args()
    if args.install_samples:install_samples(args.install_samples,args.samples)
    else:build(args)

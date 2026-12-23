"""Build connected, compact triangle meshes from the pinned RSI source archive."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
import numpy as np
try:
    from .build_holo_pack import ROOT, NOTICE, manifest, verify_ctm, OpenCTM
except ImportError:
    from build_holo_pack import ROOT, NOTICE, manifest, verify_ctm, OpenCTM

PACK = 'sentinel-hologram-meshes-v2.zip'
TARGET = 18000
MAX_FACES = 24000
MAX_VERTICES = 65535
MAX_FILE = 1_000_000


def fingerprint():
    return hashlib.sha256(json.dumps({'format':2,'target':TARGET,'catalogue':manifest()},sort_keys=True,separators=(',',':')).encode()).hexdigest()


def compact(vertices, faces):
    import fast_simplification
    center = (vertices.max(axis=0)+vertices.min(axis=0))/2
    pts = vertices-center
    radius = np.linalg.norm(pts,axis=1).max()
    if not np.isfinite(radius) or radius <= 0:
        raise ValueError('Degenerate mesh')
    pts = pts/radius
    # Website models often split vertices at material/UV boundaries. Weld
    # coincident coordinates first so the decimator sees connected surfaces.
    points,inv=np.unique(np.rint(pts*32767).astype(np.int16),axis=0,return_inverse=True)
    pts=points.astype(np.float64)/32767.
    faces=inv[faces].astype(np.int32)
    faces=faces[(faces[:,0]!=faces[:,1])&(faces[:,0]!=faces[:,2])&(faces[:,1]!=faces[:,2])]
    _,keep=np.unique(np.sort(faces,axis=1),axis=0,return_index=True)
    faces=faces[np.sort(keep)]
    if len(faces)>TARGET:
        original_pts,original_faces=pts,faces
        pts,faces=fast_simplification.simplify(pts,faces,target_count=TARGET,agg=10.)
        if len(faces)>MAX_FACES:
            # Some CTMs consist of intersecting/non-manifold shells that
            # prevent edge collapses. Spatially merge nearby original vertices
            # at the highest resolution that fits the budget, keeping triangles.
            for resolution in (160,128,100,80,64,50,40,32,24,16):
                _,idx=np.unique(np.rint(original_pts*resolution).astype(np.int16),axis=0,return_inverse=True)
                count=np.bincount(idx)
                pts=np.column_stack([np.bincount(idx,weights=original_pts[:,axis])/count for axis in range(3)])
                faces=idx[original_faces]
                faces=faces[(faces[:,0]!=faces[:,1])&(faces[:,0]!=faces[:,2])&(faces[:,1]!=faces[:,2])]
                _,keep=np.unique(np.sort(faces,axis=1),axis=0,return_index=True)
                faces=faces[np.sort(keep)]
                if len(faces)<=MAX_FACES:break
    # Quantize only after simplification and weld coincident vertices.
    points = np.rint(np.clip(pts,-1,1)*32767).astype(np.int16)
    points, inv = np.unique(points,axis=0,return_inverse=True)
    faces = inv[faces]
    faces = faces[(faces[:,0]!=faces[:,1])&(faces[:,0]!=faces[:,2])&(faces[:,1]!=faces[:,2])]
    _, keep = np.unique(np.sort(faces,axis=1),axis=0,return_index=True)
    faces = faces[np.sort(keep)]
    used, inv = np.unique(faces,return_inverse=True)
    points=points[used];faces=inv.reshape(-1,3)
    if not (0<len(faces)<=MAX_FACES and 0<len(points)<=MAX_VERTICES):
        raise ValueError(f'Simplification exceeds bounds: {len(points)} vertices, {len(faces)} triangles')
    return points,faces.astype(np.uint16)


def validate_mesh(path):
    if path.stat().st_size>MAX_FILE:raise ValueError('Oversized mesh')
    with zipfile.ZipFile(path) as z:
        entries=z.infolist()
        if len(entries)!=2 or {e.filename for e in entries}!={'vertices.npy','faces.npy'} or any(e.file_size>MAX_VERTICES*6+4096 for e in entries):
            raise ValueError('Malformed mesh archive')
    with np.load(path,allow_pickle=False) as data:
        v,f=data['vertices'],data['faces']
        if v.ndim!=2 or v.shape[1]!=3 or v.dtype!=np.int16 or not 0<len(v)<=MAX_VERTICES or f.ndim!=2 or f.shape[1]!=3 or f.dtype!=np.uint16 or not 0<len(f)<=MAX_FACES or int(f.max())>=len(v):
            raise ValueError('Malformed mesh geometry')


def install(archive,dest):
    names={f'{mid}.npz' for mid in manifest()['meshes']}
    dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist();expected=names|{'manifest.sha256','NOTICE.txt'}
        if len(entries)!=len(expected) or {e.filename for e in entries}!=expected:raise ValueError('Unexpected mesh pack entries')
        if z.read('manifest.sha256').decode().strip()!=fingerprint():raise ValueError('Mesh pack catalogue mismatch')
        for e in entries:
            if e.filename in names:
                if e.file_size>MAX_FILE:raise ValueError('Oversized mesh file')
                path=dest/e.filename;path.write_bytes(z.read(e));validate_mesh(path)
    print(f'Validated {len(names)} mesh files',flush=True)


def build(args):
    catalogue=manifest()['meshes'];decoder=OpenCTM(args.library)
    args.output.mkdir(parents=True,exist_ok=True);args.meshes.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(args.output/PACK,'w',compression=zipfile.ZIP_STORED) as out:
        out.writestr('NOTICE.txt',NOTICE);out.writestr('manifest.sha256',fingerprint())
        source=zipfile.ZipFile(args.original_archive) if args.original_archive else None
        try:
            for i,(mid,entry) in enumerate(catalogue.items(),1):
                if source:
                    path=Path(tmp)/(mid+'.ctm')
                    info=source.getinfo('meshes/'+mid+'.ctm')
                    if info.file_size!=entry['bytes']:raise ValueError('Source mesh size mismatch')
                    path.write_bytes(source.read(info))
                else:path=args.local_mesh_dir/(mid+'.ctm')
                verify_ctm(path,entry);v,f=decoder.read(path,entry)
                v,f=compact(v,f);target=args.meshes/(mid+'.npz')
                np.savez_compressed(target,vertices=v,faces=f);validate_mesh(target);out.write(target,target.name)
                if i%10==0 or i==len(catalogue):print(f'{i}/{len(catalogue)} connected meshes built',flush=True)
                if source:path.unlink()
        finally:
            if source:source.close()


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--original-archive',type=Path);ap.add_argument('--local-mesh-dir',type=Path);ap.add_argument('--library');ap.add_argument('--output',type=Path,default=ROOT/'build'/'holo-pack');ap.add_argument('--meshes',type=Path,default=ROOT/'data'/'holograms-mesh');ap.add_argument('--install-meshes',type=Path);args=ap.parse_args()
    if args.install_meshes:install(args.install_meshes,args.meshes)
    elif args.original_archive or args.local_mesh_dir:build(args)
    else:ap.error('Specify a pinned original archive or local mesh directory')

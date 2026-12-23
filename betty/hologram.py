"""Local dashboard display of connected, official RSI HoloViewer geometry.
No network calls, game access or continuously running animation. A pack is built
from verified OpenCTM files using scripts/build_holo_mesh_pack.py at release time.
"""
from pathlib import Path
import json
import re
from math import sin, cos, radians
import numpy as np
from PIL import Image, ImageFilter
import tkinter as tk
import zipfile
from concurrent.futures import ThreadPoolExecutor

from . import config

BG='#151a20'
BG_RGB=(21,26,32)
MODEL_ID=re.compile(r'[0-9a-f]{20}\Z')
MAX_FACES=24000
MAX_VERTICES=65535


def name_key(value):
    value=(value or '').casefold().removesuffix(' (simulation)')
    value=re.sub(r'\bmk[\s_-]*(?:ii|2)\b','mk2',value)
    value=re.sub(r'\bmk[\s_-]*(?:i|1)\b','mk1',value)
    return ''.join(ch for ch in value if ch.isalnum())


def class_key(value):
    return (value or '').strip().casefold()


class HoloCatalogue:
    def __init__(self, path=None):
        self.names={}; self.classes={}; self.rows=[]; self.makers=set();self.unmapped=set()
        try:
            data=json.loads(Path(path or config.app_path('data','holograms.json')).read_text(encoding='utf-8'))
            if data.get('schema')!=1:return
            meshes=data['meshes']; self.rows=data['vehicles'];self.unmapped={class_key(c) for c in data.get('unmapped_classes',[])}
            def add(index,key,row):
                if key:
                    if key not in index:index[key]=row
                    elif index[key] is not row:index[key]=None
            for row in self.rows:
                code=row.get('manufacturer_code') or ''
                if code:self.makers.add(code.casefold())
                mid=row.get('mesh','')
                if not MODEL_ID.fullmatch(mid) or mid not in meshes:row.pop('mesh',None)
                name=row['name']; manufacturer=row.get('manufacturer') or ''
                for display in (name, f'{manufacturer} {name}', f'{code} {name}', *row.get('display_aliases',[])):
                    add(self.names,name_key(display),row)
                for cls in row.get('classes',[]):add(self.classes,class_key(cls),row)
        except (OSError,ValueError,TypeError,KeyError):
            self.names.clear(); self.classes.clear(); self.rows=[]

    def resolve(self,model='',name=''):
        """Use a verified game class first, then an exact catalogue display name.
        Never fuzzy-match or substitute a nearby variant with a different mesh.
        """
        cls=class_key(model)
        if cls in self.classes:return self.classes[cls]
        if cls in self.unmapped:return None
        if cls:
            # Exact normalized plain class names (e.g. ANVL_Arrow) are safe;
            # do not drop unknown suffixes or guess which variant a ship is.
            code,sep,rest=cls.partition('_')
            if sep and code in self.makers:
                candidate=self.names.get(name_key(code+' '+rest))
                if candidate:return candidate
            candidate=self.names.get(name_key(cls))
            if candidate:return candidate
        return self.names.get(name_key(name))


def load_mesh(path):
    """Read only bounded, validated indexed triangle geometry."""
    path=Path(path)
    if path.stat().st_size>1_000_000:raise ValueError('Hologram mesh too large')
    with zipfile.ZipFile(path) as inner:
        entries=inner.infolist()
        if len(entries)!=2 or {v.filename for v in entries}!={'vertices.npy','faces.npy'} or any(v.file_size>MAX_VERTICES*6+4096 for v in entries):
            raise ValueError('Invalid hologram mesh archive')
    with np.load(path,allow_pickle=False) as data:
        v,f=data['vertices'],data['faces']
        if v.ndim!=2 or v.shape[1]!=3 or v.dtype!=np.int16 or not 0<len(v)<=MAX_VERTICES or f.ndim!=2 or f.shape[1]!=3 or f.dtype!=np.uint16 or not 0<len(f)<=MAX_FACES or int(f.max())>=len(v):
            raise ValueError('Invalid hologram geometry')
        return v.astype(np.float32)/32767.,f.astype(np.int32)


def render_mesh(vertices,faces,width,height,yaw=34.,pitch=25.):
    """Antialiased, depth-tested orthographic triangle rasterizer.
    Render only on demand; bound working resolution and candidate pixel batches.
    """
    w,h=max(1,int(width)),max(1,int(height))
    factor=min(2.,768/max(w,h))
    rw,rh=max(1,round(w*factor)),max(1,round(h*factor))
    az,el=radians(yaw),radians(pitch);ca,sa,ce,se=cos(az),sin(az),cos(el),sin(el)
    x=vertices[:,0]*ca+vertices[:,2]*sa
    z=-vertices[:,0]*sa+vertices[:,2]*ca
    y=vertices[:,1]*ce-z*se
    z=vertices[:,1]*se+z*ce
    span_x=max(.001,float(np.ptp(x)));span_y=max(.001,float(np.ptp(y)))
    scale=min(max(1,rw-18*factor)/span_x,max(1,rh-25*factor)/span_y,max(rw,rh)*.8)
    px=rw*.5+(x-(x.max()+x.min())*.5)*scale
    py=(rh-10*factor)*.5-(y-(y.max()+y.min())*.5)*scale
    coords=np.stack((x,y,z),axis=1)
    tris=coords[faces]
    normals=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-12)
    # Double-sided surface lighting handles website meshes with mixed winding.
    normals*=np.where(normals[:,2:3]<0,-1.,1.)
    light=np.clip(normals@np.array([-.45,.65,.61],np.float32),0,1)
    rim=1-np.abs(normals[:,2])
    shade=np.clip(45+light*155+rim*42,40,245).astype(np.int32)
    tx=px[faces];ty=py[faces];tz=z[faces]
    xmin=np.clip(np.floor(tx.min(1)).astype(np.int32),0,rw-1)
    xmax=np.clip(np.ceil(tx.max(1)).astype(np.int32),0,rw-1)
    ymin=np.clip(np.floor(ty.min(1)).astype(np.int32),0,rh-1)
    ymax=np.clip(np.ceil(ty.max(1)).astype(np.int32),0,rh-1)
    bw=xmax-xmin+1;counts=bw*(ymax-ymin+1)
    dx1=tx[:,1]-tx[:,0];dy1=ty[:,1]-ty[:,0]
    dx2=tx[:,2]-tx[:,0];dy2=ty[:,2]-ty[:,0]
    det=dx1*dy2-dx2*dy1
    counts[np.abs(det)<1e-8]=0
    zbuf=np.zeros(rw*rh,np.int32)
    # Flatten small bounding rectangles and interpolate true pixel depth.
    ends=np.cumsum(counts,dtype=np.int64);start=0
    while start<len(faces):
        base=ends[start-1] if start else 0
        end=max(start+1,int(np.searchsorted(ends,base+240000,side='right')))
        end=min(end,len(faces))
        ids=np.repeat(np.arange(start,end,dtype=np.int32),counts[start:end])
        if len(ids):
            offsets=np.arange(len(ids),dtype=np.int32)-np.repeat((ends[start:end]-counts[start:end]-base).astype(np.int32),counts[start:end])
            ix=xmin[ids]+offsets%bw[ids];iy=ymin[ids]+offsets//bw[ids]
            a=ix+.5-tx[ids,0];b=iy+.5-ty[ids,0]
            u=(a*dy2[ids]-b*dx2[ids])/det[ids]
            v=(b*dx1[ids]-a*dy1[ids])/det[ids]
            inside=(u>=-1e-5)&(v>=-1e-5)&(u+v<=1.00001)
            ids=ids[inside];u=u[inside];v=v[inside]
            depth=tz[ids,0]+u*(tz[ids,1]-tz[ids,0])+v*(tz[ids,2]-tz[ids,0])
            ranks=(np.clip((depth+2)*15000,1,65535).astype(np.int32)<<8)|shade[ids]
            np.maximum.at(zbuf,iy[inside]*rw+ix[inside],ranks)
        start=end
    occupied=zbuf.reshape(rh,rw)>0
    mask=Image.fromarray(occupied.astype(np.uint8)*255)
    glow=np.asarray(mask.filter(ImageFilter.GaussianBlur(radius=max(1,2*factor))),dtype=np.float32)/255
    rgb=np.empty((rh,rw,3),np.uint8);rgb[:]=BG_RGB
    grid=max(10,round(25*factor));rgb[::grid,:,:]=(25,35,42);rgb[:,::grid,:]=(25,35,42)
    rgb=np.clip(rgb.astype(np.float32)+glow[:,:,None]*np.array([2,22,32],np.float32),0,255).astype(np.uint8)
    depthmap=zbuf.reshape(rh,rw)>>8
    # Subtle occlusion at overlapping hull surfaces emphasizes real contours.
    near=np.zeros_like(depthmap)
    for axis in (0,1):
        for delta in (-1,1):
            neighbor=np.roll(depthmap,delta,axis=axis)
            near=np.maximum(near,neighbor-depthmap)
    shade_map=(zbuf.reshape(rh,rw)&255).astype(np.float32)
    shade_map-=np.clip(near/70.,0,32)
    s=np.clip(shade_map[occupied],25,245).astype(np.uint16)
    rgb[occupied,0]=(10+s*62//255).astype(np.uint8)
    rgb[occupied,1]=(25+s*207//255).astype(np.uint8)
    rgb[occupied,2]=(45+s*210//255).astype(np.uint8)
    return np.asarray(Image.fromarray(rgb).resize((w,h),Image.Resampling.LANCZOS))


class Hologram(tk.Canvas):
    def __init__(self,parent,catalogue=None,pack_dir=None):
        super().__init__(parent,width=185,height=126,bg=BG,highlightthickness=0)
        self.catalogue=catalogue or HoloCatalogue()
        self.pack_dir=Path(pack_dir or config.app_path('data','holograms-mesh'))
        self.identity=None;self.row=None;self.vertices=None;self.faces=None
        self.status='empty';self.photo=None;self.yaw=34.;self.pitch=25.;self.last=None;self.drag=None;self.pending=None
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix='sentinel-holo');self.future=None;self.render_poll=None;self.request=None
        self.bind('<Destroy>',self._shutdown,add='+')
        self.bind('<Configure>',lambda _:self.render())
        self.bind('<ButtonPress-1>',self.start_drag);self.bind('<B1-Motion>',self.move_drag)
        self.bind('<ButtonRelease-1>',lambda _:setattr(self,'drag',None))
        self.bind('<Double-Button-1>',self.reset_angle)

    def set_vehicle(self,model='',name=''):
        key=(class_key(model),name_key(name))
        if key==self.identity:return
        self.identity=key;self.row=self.catalogue.resolve(model,name);self.vertices=self.faces=None
        self.yaw=34.;self.pitch=25.;self.drag=None
        self.status='empty' if not any(key) else 'unavailable'
        self.configure(cursor='')
        if self.row and self.row.get('mesh'):
            try:
                self.vertices,self.faces=load_mesh(self.pack_dir/(self.row['mesh']+'.npz'))
                self.status='ready';self.configure(cursor='fleur')
            except (OSError,ValueError,KeyError,EOFError,zipfile.BadZipFile):pass
        self.last=None;self.render()

    def start_drag(self,event):
        if self.status=='ready':self.drag=(event.x,event.y,self.yaw,self.pitch)

    def move_drag(self,event):
        if self.drag is None:return
        x,y,yaw,pitch=self.drag;self.yaw=(yaw+(event.x-x)*1.1)%360;self.pitch=max(-75,min(75,pitch+(event.y-y)*.65))
        if self.pending is None:self.pending=self.after(32,self._render_drag)

    def _render_drag(self):
        self.pending=None;self.render()

    def reset_angle(self,_event=None):
        self.yaw=34.;self.pitch=25.;self.drag=None;self.render()

    def render(self):
        w,h=self.winfo_width(),self.winfo_height()
        key=(self.identity,self.status,w,h,self.yaw,self.pitch)
        if key==self.last:return
        previous=self.last;self.last=key;self.delete('all')
        if previous is None or previous[0]!=key[0] or self.status!='ready':self.photo=None
        if w<10 or h<10:return
        if self.status=='ready':
            self.request=(key,self.vertices,self.faces,w,h,self.yaw,self.pitch)
            # Keep the previous frame visible during a drag, but not after
            # switching vehicle identity. Only the latest request is retained.
            if self.photo is not None:self.create_image(0,0,anchor='nw',image=self.photo)
            self._start_render()
            return
        self.request=None
        for x in range(0,w,20):self.create_line(x,0,x,h,fill='#1d282f')
        for y in range(0,h,20):self.create_line(0,y,w,y,fill='#1d282f')
        if self.status=='unavailable':
            self.create_rectangle(5,h/2-23,w-5,h/2+23,fill='#482127',outline='#e35c63',width=1)
            self.create_text(w/2,h/2,text='HOLOGRAM\nUNAVAILABLE',justify='center',fill='#ff8990',font=('Segoe UI',9,'bold'))
        else:
            self.create_text(w/2,h/2,text='NO VEHICLE',fill='#8b9ca4',font=('Segoe UI',9,'bold'))

    def _start_render(self):
        if self.future is not None or self.request is None:return
        key,*args=self.request;self.request=None
        self.future=self.worker.submit(render_mesh,*args);self.future_key=key
        self.render_poll=self.after(20,self._poll_render)

    def _poll_render(self):
        self.render_poll=None
        if not self.future.done():
            self.render_poll=self.after(20,self._poll_render);return
        future=self.future;key=self.future_key;self.future=None
        try:rgb=future.result()
        except (ValueError,MemoryError,ArithmeticError):
            if key==self.last:
                self.status='unavailable';self.last=None;self.render()
        else:
            if key==self.last and self.status=='ready':
                h,w=rgb.shape[:2];self.delete('all')
                self.photo=tk.PhotoImage(data=f'P6\n{w} {h}\n255\n'.encode()+rgb.tobytes(),format='PPM',master=self)
                self.create_image(0,0,anchor='nw',image=self.photo)
                self.create_text(7,h-8,anchor='sw',text='RSI HOLOGRAM',fill='#9ab3bf',font=('Segoe UI',7))
        self._start_render()

    def _shutdown(self,event):
        if event.widget is not self:return
        self.request=None
        for timer in (self.pending,self.render_poll):
            if timer is not None:self.after_cancel(timer)
        self.worker.shutdown(wait=False,cancel_futures=True)

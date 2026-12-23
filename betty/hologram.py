"""Local dashboard display of connected, official RSI HoloViewer geometry.
No network calls or game access. Animation is limited to the visible dashboard. A pack is built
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
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from . import config
from .vehicle_identity import NEW_GROUND_VEHICLES, new_ground_vehicle, reported_identity

BG='#151a20'
BG_RGB=(21,26,32)
MODEL_ID=re.compile(r'[0-9a-f]{20}\Z')
MAX_FACES=24000
MAX_VERTICES=65535
ROTATION_SPEED=6.0  # degrees per second, one revolution per minute
FRAME_MS=50        # max 20 frames/s on the native renderer
FALLBACK_FRAME_MS=125

try:
    from . import _holo_raster
except ImportError:
    _holo_raster=None


def clockwise_yaw(yaw,elapsed):
    """Y-up models rotate clockwise as viewed from above."""
    return (yaw-ROTATION_SPEED*max(0.,elapsed))%360.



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
        canonical=new_ground_vehicle(model,name)
        if canonical:
            candidate=self.names.get(name_key(NEW_GROUND_VEHICLES[canonical][0]))
            if candidate:return candidate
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


def prepare_mesh(vertices,faces):
    """Compute orientation-independent normals and framing once per vehicle."""
    tris=vertices[faces]
    normals=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-12)
    radial=np.sqrt(vertices[:,0]**2+vertices[:,2]**2)
    return normals,max(.001,float(radial.max())),radial,np.abs(vertices[:,1])


def _rotate(values,ca,sa,ce,se):
    x=values[:,0]*ca+values[:,2]*sa
    z=-values[:,0]*sa+values[:,2]*ca
    y=values[:,1]*ce-z*se
    z=values[:,1]*se+z*ce
    return x,y,z


def _rasterize_numpy(tx,ty,tz,shade,rw,rh):
    """Portable reference rasterizer for development/fallback."""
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
    while start<len(tx):
        base=ends[start-1] if start else 0
        end=max(start+1,int(np.searchsorted(ends,base+240000,side='right')))
        end=min(end,len(tx))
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
    return zbuf


def render_mesh(vertices,faces,width,height,yaw=34.,pitch=25.,prepared=None):
    """Antialiased depth-tested mesh, constant framing through a full turn.
    The native pixel loop releases the GIL; NumPy remains a portable fallback.
    """
    w,h=max(1,int(width)),max(1,int(height))
    factor=min(2.,768/max(w,h))
    rw,rh=max(1,round(w*factor)),max(1,round(h*factor))
    az,el=radians(yaw),radians(pitch);ca,sa,ce,se=cos(az),sin(az),cos(el),sin(el)
    normals,radius,radial,vertical=prepared if prepared is not None else prepare_mesh(vertices,faces)
    x,y,z=_rotate(vertices,ca,sa,ce,se)
    # Fit the rotation envelope rather than zooming and recentering per frame.
    span_x=2*radius;span_y=2*max(.001,float((vertical*abs(ce)+radial*abs(se)).max()))
    scale=min(max(1,rw-18*factor)/span_x,max(1,rh-25*factor)/span_y,max(rw,rh)*.8)
    px=rw*.5+x*scale
    py=(rh-10*factor)*.5-y*scale
    nx,ny,nz=_rotate(normals,ca,sa,ce,se)
    direction=np.where(nz<0,np.float32(-1),np.float32(1))
    light=np.clip((nx*(-.45)+ny*.65+nz*.61)*direction,0,1)
    rim=1-np.abs(nz)
    shade=np.ascontiguousarray(np.clip(45+light*155+rim*42,40,245),dtype=np.int32)
    tx=np.ascontiguousarray(px[faces],dtype=np.float32)
    ty=np.ascontiguousarray(py[faces],dtype=np.float32)
    tz=np.ascontiguousarray(z[faces],dtype=np.float32)
    if _holo_raster is not None:
        zbuf=np.frombuffer(_holo_raster.rasterize(tx,ty,tz,shade,rw,rh),dtype=np.int32)
    else:zbuf=_rasterize_numpy(tx,ty,tz,shade,rw,rh)
    depthshade=zbuf.reshape(rh,rw)
    occupied=depthshade>0
    mask=Image.fromarray(occupied.astype(np.uint8)*255)
    glow=np.asarray(mask.filter(ImageFilter.GaussianBlur(radius=max(1,2*factor))))
    rgb=_background(rw,rh,max(10,round(25*factor))).copy()
    for channel in range(3):rgb[:,:,channel]+=GLOW_LUT[channel,glow]
    depthmap=depthshade>>8
    # Subtle occlusion from neighboring hull surfaces, without rolling the image.
    near=np.zeros_like(depthmap)
    np.maximum(near[1:,:],depthmap[:-1,:]-depthmap[1:,:],out=near[1:,:])
    np.maximum(near[:-1,:],depthmap[1:,:]-depthmap[:-1,:],out=near[:-1,:])
    np.maximum(near[:,1:],depthmap[:,:-1]-depthmap[:,1:],out=near[:,1:])
    np.maximum(near[:,:-1],depthmap[:,1:]-depthmap[:,:-1],out=near[:,:-1])
    shade=np.clip((depthshade[occupied]&255)-np.minimum(near[occupied]//70,32),25,245)
    rgb[occupied]=SURFACE_LUT[shade]
    return np.asarray(Image.fromarray(rgb).resize((w,h),Image.Resampling.LANCZOS))


# Precompute color ramps and reuse the static grid instead of reallocating
# floating-point RGB buffers on every frame.
_RAMP=np.arange(256,dtype=np.uint16)
GLOW_LUT=np.stack([_RAMP*gain//255 for gain in (2,22,32)]).astype(np.uint8)
SURFACE_LUT=np.stack([base+_RAMP*gain//255 for base,gain in ((10,62),(25,207),(45,210))],axis=1).astype(np.uint8)


@lru_cache(maxsize=4)
def _background(w,h,grid):
    rgb=np.empty((h,w,3),np.uint8);rgb[:]=BG_RGB
    rgb[::grid,:,:]=(25,35,42);rgb[:,::grid,:]=(25,35,42)
    rgb.setflags(write=False)
    return rgb


class Hologram(tk.Canvas):
    def __init__(self,parent,catalogue=None,pack_dir=None):
        super().__init__(parent,width=185,height=126,bg=BG,highlightthickness=0)
        self.catalogue=catalogue or HoloCatalogue()
        self.pack_dir=Path(pack_dir or config.app_path('data','holograms-mesh'))
        self.identity=None;self.row=None;self.vertices=None;self.faces=None;self.prepared=None
        self.status='empty';self.photo=None;self.image_item=None;self.photo_size=None
        self.yaw=34.;self.pitch=25.;self.last=None;self.drag=None;self.pending=None
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix='sentinel-holo')
        self.future=None;self.render_poll=None;self.request=None
        self.animation=None;self.animation_time=None;self.resume_at=0.;self.closed=False
        self.frame_ms=FRAME_MS if _holo_raster is not None else FALLBACK_FRAME_MS
        self.bind('<Destroy>',self._shutdown,add='+')
        self.bind('<Configure>',lambda _:self.render())
        self.bind('<Map>',self._mapped)
        self.bind('<Unmap>',self._unmapped)
        self.bind('<ButtonPress-1>',self.start_drag)
        self.bind('<B1-Motion>',self.move_drag)
        self.bind('<ButtonRelease-1>',self.end_drag)
        self.bind('<Double-Button-1>',self.reset_angle)

    def _visible(self):
        return not self.closed and bool(self.winfo_viewable()) and self.winfo_toplevel().state() not in ('withdrawn','iconic')

    def _clear(self):
        self.delete('all');self.photo=None;self.image_item=None;self.photo_size=None

    def _cancel_timer(self,name):
        timer=getattr(self,name)
        if timer is not None:
            self.after_cancel(timer);setattr(self,name,None)

    def _pause_animation(self):
        self._cancel_timer('animation');self.animation_time=None

    def _schedule_animation(self):
        if self.animation is None and self.status=='ready' and self.drag is None and self._visible():
            if self.animation_time is None:self.animation_time=time.monotonic()
            self.animation=self.after(self.frame_ms,self._animate)

    def _animate(self):
        self.animation=None
        if not self._visible() or self.status!='ready' or self.drag is not None:
            self.animation_time=None;return
        now=time.monotonic()
        if now<self.resume_at:
            self.animation_time=now
        elif self.future is None and self.request is None:
            elapsed=now-(self.animation_time if self.animation_time is not None else now)
            # Do not jump ahead after a long application stall or sleep.
            self.yaw=clockwise_yaw(self.yaw,min(elapsed,.5))
            self.animation_time=now
            self.render()
        self._schedule_animation()

    def _mapped(self,_event=None):
        self.last=None
        self.render();self._schedule_animation()

    def _unmapped(self,_event=None):
        self._pause_animation()
        self._cancel_timer('pending')
        self.request=None;self.drag=None

    def set_vehicle(self,model='',name='',seated_without_identity=False):
        model=reported_identity(model);name=reported_identity(name)
        key=(class_key(model),name_key(name),bool(seated_without_identity))
        if key==self.identity:return
        self._pause_animation();self._cancel_timer('pending');self.request=None
        self.identity=key;self.row=self.catalogue.resolve(model,name);self.vertices=self.faces=self.prepared=None
        self.yaw=34.;self.pitch=25.;self.drag=None;self.resume_at=0.
        self.status='unreported' if seated_without_identity and not (model or name) else 'empty' if not (model or name) else 'unavailable'
        self.configure(cursor='');self._clear()
        if self.row and self.row.get('mesh'):
            try:
                self.vertices,self.faces=load_mesh(self.pack_dir/(self.row['mesh']+'.npz'))
                self.prepared=prepare_mesh(self.vertices,self.faces)
                self.status='ready';self.configure(cursor='fleur')
            except (OSError,ValueError,KeyError,EOFError,zipfile.BadZipFile):pass
        self.last=None;self.render();self._schedule_animation()

    def start_drag(self,event):
        if self.status=='ready':
            self._pause_animation();self.drag=(event.x,event.y,self.yaw,self.pitch)

    def move_drag(self,event):
        if self.drag is None:return
        x,y,yaw,pitch=self.drag;self.yaw=(yaw+(event.x-x)*1.1)%360;self.pitch=max(-75,min(75,pitch+(event.y-y)*.65))
        if self.pending is None:self.pending=self.after(32,self._render_drag)

    def _render_drag(self):
        self.pending=None;self.render()

    def end_drag(self,_event=None):
        self.drag=None;self.resume_at=time.monotonic()+1.5
        self._cancel_timer('pending');self.render();self._schedule_animation()

    def reset_angle(self,_event=None):
        self.yaw=34.;self.pitch=25.;self.drag=None;self.resume_at=time.monotonic()+1.5
        self._cancel_timer('pending');self.render();self._schedule_animation()

    def render(self):
        if not self._visible():return
        w,h=self.winfo_width(),self.winfo_height()
        if w<10 or h<10:return
        key=(self.identity,self.status,w,h,self.yaw,self.pitch)
        if key==self.last:return
        self.last=key
        if self.status=='ready':
            self.request=(key,self.vertices,self.faces,w,h,self.yaw,self.pitch,self.prepared)
            self._start_render()
            return
        self.request=None;self._clear()
        for x in range(0,w,20):self.create_line(x,0,x,h,fill='#1d282f')
        for y in range(0,h,20):self.create_line(0,y,w,y,fill='#1d282f')
        if self.status in ('unavailable','unreported'):
            self.create_rectangle(5,h/2-23,w-5,h/2+23,fill='#482127',outline='#e35c63',width=1)
            self.create_text(w/2,h/2,text='VEHICLE\nNOT REPORTED' if self.status=='unreported' else 'HOLOGRAM\nUNAVAILABLE',justify='center',fill='#ff8990',font=('Segoe UI',9,'bold'))
        else:
            self.create_text(w/2,h/2,text='NO VEHICLE',fill='#8b9ca4',font=('Segoe UI',9,'bold'))

    def _start_render(self):
        if self.future is not None or self.request is None or not self._visible():return
        key,*args=self.request;self.request=None
        self.future_started=time.monotonic()
        self.future=self.worker.submit(render_mesh,*args);self.future_key=key
        self.render_poll=self.after(10,self._poll_render)

    def _poll_render(self):
        self.render_poll=None
        if not self.future.done():
            self.render_poll=self.after(10,self._poll_render);return
        future=self.future;key=self.future_key;self.future=None
        base=FRAME_MS if _holo_raster is not None else FALLBACK_FRAME_MS
        # Back off for large/heavy models or slower machines, not frame quality.
        interval=min(250,max(base,round((time.monotonic()-self.future_started)*2000)))
        self.frame_ms=round(.7*self.frame_ms+.3*interval)
        try:rgb=future.result()
        except (ValueError,TypeError,MemoryError,ArithmeticError):
            if key==self.last and self.status=='ready':
                self.status='unavailable';self.last=None;self._pause_animation();self.render()
        else:
            # Show completed compatible frames even during fast manual drags.
            # A different vehicle or size must never receive an old frame.
            if self._visible() and self.last is not None and key[:4]==self.last[:4] and self.status=='ready':
                h,w=rgb.shape[:2]
                payload=f'P6\n{w} {h}\n255\n'.encode()+rgb.tobytes()
                if self.image_item is None:
                    self.delete('all')
                    self.photo=tk.PhotoImage(data=payload,format='PPM',master=self)
                    self.image_item=self.create_image(0,0,anchor='nw',image=self.photo)
                    self.create_text(7,h-8,anchor='sw',text='RSI HOLOGRAM',fill='#9ab3bf',font=('Segoe UI',7),tags='caption')
                elif self.photo_size==(w,h):
                    self.photo.configure(data=payload,format='PPM')
                else:
                    self.photo=tk.PhotoImage(data=payload,format='PPM',master=self)
                    self.itemconfigure(self.image_item,image=self.photo);self.coords('caption',7,h-8)
                self.photo_size=(w,h)
        self._start_render();self._schedule_animation()

    def _shutdown(self,event):
        if event.widget is not self:return
        self.closed=True;self.request=None
        for timer in ('pending','render_poll','animation'):self._cancel_timer(timer)
        self.worker.shutdown(wait=False,cancel_futures=True)

"""Local dashboard display of connected, official RSI HoloViewer geometry.
No network calls or game access. Heading-driven top-down rendering is limited to the visible dashboard. A pack is built
from verified OpenCTM files using scripts/build_holo_mesh_pack.py at release time.
"""
from pathlib import Path
import json
import re
import time
from math import sin, cos, radians
import numpy as np
from PIL import Image, ImageFilter
import tkinter as tk
import zipfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from . import config
from .vehicle_identity import NEW_GROUND_VEHICLES, new_ground_vehicle, reported_identity

BG='#151a20'
BG_RGB=(21,26,32)
MODEL_ID=re.compile(r'[0-9a-f]{20}\Z')
MAX_FACES=24000
MAX_VERTICES=65535

try:
    from . import _holo_raster
except ImportError:
    _holo_raster=None


def heading_yaw(heading):
    """RSI meshes use Y-up, nose -Z. Positive compass heading turns clockwise."""
    from .dashboard import heading as valid_heading
    value=valid_heading(heading)
    return (-value)%360 if value is not None else 0


def shield_arcs(faces,yaw):
    """Face values in CIG order; Tk arc angles rotate with the rendered nose."""
    if len(faces)==1:return ((90,360,faces[0]),)
    if len(faces)==2:centres=(90,270);width=164
    elif len(faces)==4:centres=(90,270,180,0);width=76
    else:return ()
    return tuple(((c+yaw-width/2)%360,width,value) for c,value in zip(centres,faces))


def shield_color(value):
    return '#45535b' if value is None else '#e35c63' if value<.25 else '#efb15c' if value<.55 else '#67d6a5'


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


def render_mesh(vertices,faces,width,height,yaw=34.,pitch=25.,prepared=None,*,layer=False):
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
    pad_x,pad_y=(38,38) if layer else (48,48) if pitch==90 else (18,25)
    scale=min(max(1,rw-pad_x*factor)/span_x,max(1,rh-pad_y*factor)/span_y,max(rw,rh)*.8)
    px=rw*.5+x*scale
    py=(rh if layer else rh-10*factor)*.5-y*scale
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
    depthmap=depthshade>>8
    # Subtle occlusion from neighboring hull surfaces, without rolling the image.
    near=np.zeros_like(depthmap)
    np.maximum(near[1:,:],depthmap[:-1,:]-depthmap[1:,:],out=near[1:,:])
    np.maximum(near[:-1,:],depthmap[1:,:]-depthmap[:-1,:],out=near[:-1,:])
    np.maximum(near[:,1:],depthmap[:,:-1]-depthmap[:,1:],out=near[:,1:])
    np.maximum(near[:,:-1],depthmap[:,1:]-depthmap[:,:-1],out=near[:,:-1])
    shade=np.clip((depthshade[occupied]&255)-np.minimum(near[occupied]//70,32),25,245)
    if layer:
        # Transparent, centered, depth-tested north-up ship with body-fixed lighting.
        # Yaw in an orthographic top view is a rigid planar rotation: depth order
        # and silhouette do not need to be rerasterized on every heading change.
        rgba=np.empty((rh,rw,4),np.uint8)
        rgba[:,:,:3]=(29,120,168);rgba[:,:,3]=glow//4
        rgba[occupied,:3]=SURFACE_LUT[shade];rgba[occupied,3]=255
        return Image.fromarray(rgba).resize((w,h),Image.Resampling.LANCZOS)
    rgb=_background(rw,rh,max(10,round(25*factor))).copy()
    for channel in range(3):rgb[:,:,channel]+=GLOW_LUT[channel,glow]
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


# Independent visual animation. No prediction, no change to physical telemetry,
# audio, or the UI's 10 Hz data refresh. A stationary heading does no work.
FRAME_PERIOD=1/60
MAX_LAYER_SIDE=768
GRID_COLOR=(25,35,42)


class HeadingMotion:
    """Interpolate to actual reported headings along the shortest angular path."""
    def __init__(self):
        self.origin=self.target=0.;self.started=0.;self.duration=0.
    def value(self,now):
        if not self.duration or now>=self.started+self.duration:return self.target
        amount=max(0.,min(1.,(now-self.started)/self.duration))
        delta=(self.target-self.origin+180)%360-180
        return (self.origin+delta*amount)%360
    def update(self,target,now,snap=False):
        if snap:
            self.origin=self.target=target;self.started=now;self.duration=0.
        elif target!=self.target:
            self.origin=self.value(now);self.target=target
            self.started=now;self.duration=.10


def layer_geometry(w,h):
    side=max(1,min(w,h-10,MAX_LAYER_SIDE))
    return (w-side)//2,(h-10-side)//2,side


@lru_cache(maxsize=8)
def _layer_grid(side,xphase,yphase):
    background=Image.new('RGB',(side,side),BG_RGB)
    from PIL import ImageDraw
    draw=ImageDraw.Draw(background)
    for x in range((-xphase)%25,side,25):draw.line((x,0,x,side-1),fill=GRID_COLOR)
    for y in range((-yphase)%25,side,25):draw.line((0,y,side-1,y),fill=GRID_COLOR)
    return background


def compose_top_frame(layer,yaw,x,y):
    # Pillow's C resampler operates on a small RGBA tile, not the entire
    # instrument canvas. The background grid is static and never rotates.
    side=layer.width
    rotated=layer if not yaw else layer.rotate(yaw,resample=Image.Resampling.BICUBIC)
    background=_layer_grid(side,x%25,y%25).copy()
    background.paste(rotated,(0,0),rotated)
    return f'P6\n{side} {side}\n255\n'.encode()+background.tobytes()


def build_top_frame(vertices,faces,prepared,layer,geometry,yaw):
    x,y,side=geometry
    if layer is None:
        layer=render_mesh(vertices,faces,side,side,0.,90.,prepared,layer=True)
    return layer,compose_top_frame(layer,yaw,x,y)


class Hologram(tk.Canvas):
    def __init__(self,parent,catalogue=None,pack_dir=None):
        super().__init__(parent,width=185,height=126,bg=BG,highlightthickness=0)
        self.catalogue=catalogue or HoloCatalogue()
        self.pack_dir=Path(pack_dir or config.app_path('data','holograms-mesh'))
        self.identity=None;self.row=None;self.vertices=None;self.faces=None;self.prepared=None
        self.status='empty';self.photo=None;self.image_item=None;self.photo_size=None
        self.yaw=0.;self.pitch=90.;self.last=None;self.heading=None;self.faces_status=();self.displayed=None;self.overlay_key=None
        self.motion=HeadingMotion();self.layer=None;self.layer_key=None
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix='sentinel-holo')
        self.future=None;self.render_poll=None;self.frame_timer=None;self.frame_started=0.
        self.closed=False
        self.bind('<Destroy>',self._shutdown,add='+')
        self.bind('<Configure>',lambda _:self.render())
        self.bind('<Map>',self._mapped)
        self.bind('<Unmap>',self._unmapped)

    def _visible(self):
        return not self.closed and bool(self.winfo_viewable()) and self.winfo_toplevel().state() not in ('withdrawn','iconic')

    def _clear(self):
        self.delete('all');self.photo=None;self.image_item=None;self.photo_size=None;self.displayed=None;self.overlay_key=None

    def _cancel_timer(self,name):
        timer=getattr(self,name)
        if timer is not None:
            self.after_cancel(timer);setattr(self,name,None)

    def _mapped(self,_event=None):
        self.last=None
        self.motion.update(self.yaw,time.monotonic(),snap=True)
        self.render()

    def _unmapped(self,_event=None):
        self._cancel_timer('frame_timer')
        self.last=None

    def set_vehicle(self,model='',name='',seated_without_identity=False,heading=None,shields=()):
        model=reported_identity(model);name=reported_identity(name)
        key=(class_key(model),name_key(name),bool(seated_without_identity))
        from .dashboard import heading as valid_heading
        previous=self.heading
        self.heading=valid_heading(heading);self.yaw=heading_yaw(self.heading)
        self.faces_status=tuple(shields) if len(shields) in (1,2,4) else ()
        same=key==self.identity
        self.motion.update(self.yaw,time.monotonic(),snap=not same or previous is None or self.heading is None or not self._visible())
        if same:
            self.render();self._draw_overlay()
            return
        self._cancel_timer('frame_timer')
        self.identity=key;self.row=self.catalogue.resolve(model,name);self.vertices=self.faces=self.prepared=None
        self.layer=None;self.layer_key=None
        self.status='unreported' if seated_without_identity and not (model or name) else 'empty' if not (model or name) else 'unavailable'
        self._clear()
        if self.row and self.row.get('mesh'):
            try:
                self.vertices,self.faces=load_mesh(self.pack_dir/(self.row['mesh']+'.npz'))
                self.prepared=prepare_mesh(self.vertices,self.faces)
                self.status='ready'
            except (OSError,ValueError,KeyError,EOFError,zipfile.BadZipFile):pass
        self.last=None;self.render()

    def _draw_overlay(self):
        if not self._visible() or self.displayed is None or self.status!='ready':return
        _,_,w,h,yaw,_=self.displayed
        known=self.heading is not None
        # Heading text is the latest actual measurement; shield arcs track the
        # interpolated displayed ship exactly, not a future/predicted heading.
        bearing=round(self.heading)%360 if known else None
        key=(w,h,yaw,bearing,self.faces_status)
        if key==self.overlay_key:return
        self.overlay_key=key;self.delete('hud')
        x,y,side=layer_geometry(w,h);cx,cy=x+side/2,y+side/2
        radius=max(4,side/2-12)
        bounds=(cx-radius,cy-radius,cx+radius,cy+radius)
        for start,width,value in shield_arcs(self.faces_status,yaw):
            if width==360:self.create_oval(*bounds,outline=shield_color(value),width=3,tags='hud')
            else:self.create_arc(*bounds,start=start,extent=width,style='arc',outline=shield_color(value),width=3,tags='hud')
        self.create_text(7,7,anchor='nw',text=f'N ↑  HDG {bearing:03d}°' if known else 'TOP VIEW  HDG —',
                         fill='#9ab3bf',font=('Segoe UI',8,'bold'),tags='hud')

    def _grid(self,w,h):
        for x in range(0,w,25):self.create_line(x,0,x,h,fill='#19232a',tags='grid')
        for y in range(0,h,25):self.create_line(0,y,w,y,fill='#19232a',tags='grid')

    def render(self):
        if not self._visible():return
        w,h=self.winfo_width(),self.winfo_height()
        if w<10 or h<20:return
        key=(self.identity,self.status,w,h,self.yaw,self.pitch)
        if key==self.last:
            self._schedule_frame()
            return
        old=self.last;self.last=key
        changed=not old or old[:4]!=key[:4]
        if changed:
            self._clear()
            self._grid(w,h)
        if self.status=='ready':
            self._schedule_frame()
            return
        self._cancel_timer('frame_timer')
        if not changed:return
        if self.status in ('unavailable','unreported'):
            self.create_rectangle(5,h/2-23,w-5,h/2+23,fill='#482127',outline='#e35c63',width=1)
            self.create_text(w/2,h/2,text='VEHICLE\nNOT REPORTED' if self.status=='unreported' else 'HOLOGRAM\nUNAVAILABLE',justify='center',fill='#ff8990',font=('Segoe UI',9,'bold'))
        else:
            self.create_text(w/2,h/2,text='NO VEHICLE',fill='#8b9ca4',font=('Segoe UI',9,'bold'))

    def _schedule_frame(self):
        if self.future is not None or self.frame_timer is not None or self.status!='ready' or not self._visible() or self.last is None:return
        if self.displayed is not None and self.displayed[:4]==self.last[:4] and self.displayed[-2]==self.yaw:return
        delay=max(1,round((self.frame_started+FRAME_PERIOD-time.monotonic())*1000))
        self.frame_timer=self.after(delay,self._start_render)

    def _start_render(self):
        self.frame_timer=None
        if self.future is not None or self.status!='ready' or not self._visible() or self.last is None:return
        now=time.monotonic()
        yaw=self.motion.value(now)
        # Exact target on settle. Sub-degree interpolation while moving.
        yaw=self.yaw if yaw==self.yaw else round(yaw,2)%360
        key=(*self.last[:4],yaw,self.pitch)
        if key==self.displayed:
            if yaw!=self.yaw:self._schedule_frame()
            return
        _,_,w,h,_,_=key
        geometry=layer_geometry(w,h)
        layer_key=(self.identity,geometry[2])
        layer=self.layer if self.layer_key==layer_key else None
        self.frame_started=now
        self.future=self.worker.submit(build_top_frame,self.vertices,self.faces,self.prepared,layer,geometry,yaw)
        self.future_key=key;self.future_layer_key=layer_key
        self.render_poll=self.after(5,self._poll_render)

    def _poll_render(self):
        self.render_poll=None
        if not self.future.done():
            self.render_poll=self.after(5,self._poll_render);return
        future=self.future;key=self.future_key;layer_key=self.future_layer_key;self.future=None
        try:layer,payload=future.result()
        except (ValueError,TypeError,MemoryError,ArithmeticError):
            if self.last is not None and key[:4]==self.last[:4] and self.status=='ready':
                self.status='unavailable';self.last=None;self.render()
        else:
            # One bounded worker and one cached projection. Never display a
            # result from a previous identity or size, even after rapid switching.
            if self.status=='ready' and layer_key[0]==self.identity:
                self.layer_key=layer_key;self.layer=layer
            if self._visible() and self.last is not None and key[:4]==self.last[:4] and self.status=='ready':
                _,_,w,h,_,_=key;x,y,side=layer_geometry(w,h)
                if self.image_item is None:
                    self.photo=tk.PhotoImage(data=payload,format='PPM',master=self)
                    self.image_item=self.create_image(x,y,anchor='nw',image=self.photo)
                    self.create_text(7,h-8,anchor='sw',text='RSI HOLOGRAM',fill='#9ab3bf',font=('Segoe UI',7),tags='caption')
                elif self.photo_size==side:
                    self.photo.configure(data=payload,format='PPM')
                else:
                    self.photo=tk.PhotoImage(data=payload,format='PPM',master=self)
                    self.itemconfigure(self.image_item,image=self.photo);self.coords(self.image_item,x,y);self.coords('caption',7,h-8)
                self.photo_size=side;self.displayed=key;self._draw_overlay()
        self._schedule_frame()

    def _shutdown(self,event):
        if event.widget is not self:return
        self.closed=True
        self._cancel_timer('frame_timer');self._cancel_timer('render_poll')
        self.worker.shutdown(wait=False,cancel_futures=True)

"""Local dashboard display of point-sampled, official RSI HoloViewer geometry.
No network calls, game access or continuously running animation. A pack is built
from verified OpenCTM files using scripts/build_holo_pack.py at release time.
"""
from pathlib import Path
import json
import re
from math import sin, cos, radians
import numpy as np
import tkinter as tk
import zipfile

from . import config

BG='#151a20'
BG_RGB=(21,26,32)
MODEL_ID=re.compile(r'[0-9a-f]{20}\Z')
SAMPLE_COUNT=24000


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


def load_points(path):
    """Read a bounded built-in NPZ (no pickle, no arbitrary mesh loaders)."""
    path=Path(path)
    if path.stat().st_size>500_000:raise ValueError('Hologram sample too large')
    with zipfile.ZipFile(path) as inner:
        entries=inner.infolist()
        if {v.filename for v in entries}!={'points.npy','normals.npy'} or len(entries)!=2 or any(v.file_size>SAMPLE_COUNT*3*2+4096 for v in entries):
            raise ValueError('Invalid hologram sample archive')
    with np.load(path,allow_pickle=False) as data:
        pts,normal=data['points'],data['normals']
        if pts.shape!=(SAMPLE_COUNT,3) or normal.shape!=pts.shape or pts.dtype!=np.int16 or normal.dtype!=np.int8:
            raise ValueError('Invalid hologram sample')
        return pts.astype(np.float32)/32767.,normal.astype(np.float32)/127.


def render_points(points,normals,width,height,yaw=34.,pitch=25.):
    """Orthographic, depth-tested cyan surface points from real mesh triangles.
    Only rasterize on model/size/drag changes. Returns RGB bytes, not a GL window.
    """
    w,h=max(1,int(width)),max(1,int(height))
    image=np.empty((h,w,3),np.uint8);image[:]=BG_RGB
    image[::20,:,:]=(29,40,47);image[:,::20,:]=(29,40,47)
    if len(points)==0:return image
    az,el=radians(yaw),radians(pitch);ca,sa,ce,se=cos(az),sin(az),cos(el),sin(el)
    # CTM ships are Y-up. Look slightly down from a front-quarter angle.
    X=points[:,0]*ca+points[:,2]*sa
    Z=-points[:,0]*sa+points[:,2]*ca
    Y=points[:,1]*ce-Z*se
    depth=points[:,1]*se+Z*ce
    span_x=max(.001,float(X.max()-X.min()));span_y=max(.001,float(Y.max()-Y.min()))
    scale=min(max(1,w-18)/span_x,max(1,h-25)/span_y,max(w,h)*.8)
    px=np.rint(w*.5+(X-(X.max()+X.min())*.5)*scale).astype(np.int32)
    py=np.rint((h-7)*.5-(Y-(Y.max()+Y.min())*.5)*scale).astype(np.int32)
    # Face lighting plus a cyan rim. A tiny depth cue keeps long hulls legible.
    nx=normals[:,0]*ca+normals[:,2]*sa
    nz=-normals[:,0]*sa+normals[:,2]*ca
    ny=normals[:,1]*ce-nz*se
    nz=normals[:,1]*se+nz*ce
    light=np.abs(nx*(-.45)+ny*.70+nz*.55)
    rim=1-np.minimum(1,np.abs(nz))
    shade=np.clip(65+light*112+rim*52+depth*18,35,245).astype(np.int32)
    rank=(np.clip((depth+1.75)*15000,0,65535).astype(np.int32)<<8)|shade
    zbuf=np.zeros(w*h,dtype=np.int32)
    # Splat neighboring pixels: solid-looking hologram at dashboard resolution.
    for dx,dy in ((0,0),(1,0),(0,1),(1,1)):
        x=px+dx;y=py+dy;valid=(x>=0)&(x<w)&(y>=0)&(y<h-11)
        np.maximum.at(zbuf,y[valid]*w+x[valid],rank[valid])
    occupied=zbuf>0;s=(zbuf[occupied]&255).astype(np.uint16)
    flat=image.reshape(-1,3)
    flat[occupied,0]=(12+s*30//255).astype(np.uint8)
    flat[occupied,1]=(28+s*195//255).astype(np.uint8)
    flat[occupied,2]=(44+s*210//255).astype(np.uint8)
    # Fine scan lines, applied only to actual surface pixels.
    scan=(occupied.reshape(h,w)&(np.arange(h)[:,None]%4==0)).reshape(-1)
    flat[scan]=(flat[scan].astype(np.uint16)*83//100).astype(np.uint8)
    return image


class Hologram(tk.Canvas):
    def __init__(self,parent,catalogue=None,pack_dir=None):
        super().__init__(parent,width=165,height=112,bg=BG,highlightthickness=0)
        self.catalogue=catalogue or HoloCatalogue()
        self.pack_dir=Path(pack_dir or config.app_path('data','holograms'))
        self.identity=None;self.row=None;self.points=None;self.normals=None
        self.status='empty';self.photo=None;self.yaw=34.;self.pitch=25.;self.last=None;self.drag=None
        self.bind('<Configure>',lambda _:self.render())
        self.bind('<ButtonPress-1>',self.start_drag);self.bind('<B1-Motion>',self.move_drag)
        self.bind('<ButtonRelease-1>',lambda _:setattr(self,'drag',None))
        self.bind('<Double-Button-1>',self.reset_angle)

    def set_vehicle(self,model='',name=''):
        key=(class_key(model),name_key(name))
        if key==self.identity:return
        self.identity=key;self.row=self.catalogue.resolve(model,name);self.points=self.normals=None
        self.yaw=34.;self.pitch=25.;self.drag=None
        self.status='empty' if not any(key) else 'unavailable'
        self.configure(cursor='')
        if self.row and self.row.get('mesh'):
            try:
                self.points,self.normals=load_points(self.pack_dir/(self.row['mesh']+'.npz'))
                self.status='ready';self.configure(cursor='fleur')
            except (OSError,ValueError,KeyError,EOFError,zipfile.BadZipFile):pass
        self.last=None;self.render()

    def start_drag(self,event):
        if self.status=='ready':self.drag=(event.x,event.y,self.yaw,self.pitch)

    def move_drag(self,event):
        if self.drag is None:return
        x,y,yaw,pitch=self.drag;self.yaw=(yaw+(event.x-x)*1.1)%360;self.pitch=max(-75,min(75,pitch+(event.y-y)*.65))
        self.render()

    def reset_angle(self,_event=None):
        self.yaw=34.;self.pitch=25.;self.drag=None;self.render()

    def render(self):
        w,h=self.winfo_width(),self.winfo_height()
        key=(self.identity,self.status,w,h,self.yaw,self.pitch)
        if key==self.last:return
        self.last=key;self.delete('all');self.photo=None
        if w<10 or h<10:return
        if self.status=='ready':
            rgb=render_points(self.points,self.normals,w,h,self.yaw,self.pitch)
            self.photo=tk.PhotoImage(data=f'P6\n{w} {h}\n255\n'.encode()+rgb.tobytes(),format='PPM',master=self)
            self.create_image(0,0,anchor='nw',image=self.photo)
            self.create_text(7,h-8,anchor='sw',text='RSI HOLOGRAM',fill='#9ab3bf',font=('Segoe UI',7))
            return
        for x in range(0,w,20):self.create_line(x,0,x,h,fill='#1d282f')
        for y in range(0,h,20):self.create_line(0,y,w,y,fill='#1d282f')
        if self.status=='unavailable':
            self.create_rectangle(5,h/2-23,w-5,h/2+23,fill='#482127',outline='#e35c63',width=1)
            self.create_text(w/2,h/2,text='HOLOGRAM\nUNAVAILABLE',justify='center',fill='#ff8990',font=('Segoe UI',9,'bold'))
        else:
            self.create_text(w/2,h/2,text='NO VEHICLE',fill='#8b9ca4',font=('Segoe UI',9,'bold'))

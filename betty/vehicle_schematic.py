"""Original, generic 3D vehicle-class schematic. No game models or textures.

Project a few low-poly solids to an isometric canvas. Draw only when class or
canvas size changes, rather than continuously rendering an animated model.
"""
from math import sin, cos, radians
import tkinter as tk

BG='#151a20'
LINE='#5d8393'
PALETTE=('#233e48','#345762','#2c4954','#466c78','#20333c','#36525c')

def prism(outline,bottom,top):
    """Extrude an arbitrary XY polygon along Z into faces."""
    lower=[(x,y,bottom) for x,y in outline]
    upper=[(x,y,top) for x,y in outline]
    faces=[(lower,0),(upper,3)]
    for i in range(len(outline)):
        j=(i+1)%len(outline)
        faces.append(([lower[i],lower[j],upper[j],upper[i]],1+i%4))
    return faces

def box(x,y,z,w,l,h):
    return prism([(x-w/2,y-l/2),(x+w/2,y-l/2),(x+w/2,y+l/2),(x-w/2,y+l/2)],z,z+h)

def mesh(kind,large=False):
    if kind=='SPACESHIP':
        # Original generic geometry: tapered center hull, swept pods, raised cabin.
        if large:
            return prism([(-.55,-1.15),(.55,-1.15),(.75,.35),(.42,1.35),(-.42,1.35),(-.75,.35)],-.12,.28)+box(0,.35,.28,.66,1.15,.25)+box(-.75,-.4,-.08,.32,1.3,.28)+box(.75,-.4,-.08,.32,1.3,.28)
        return prism([(-.26,-1.18),(.26,-1.18),(.39,.5),(0,1.35),(-.39,.5)],-.10,.22)+prism([(-.22,-.65),(-1.05,-.8),(-.92,-.1),(-.22,.65)],-.08,.09)+prism([(.22,-.65),(1.05,-.8),(.92,-.1),(.22,.65)],-.08,.09)+prism([(-.16,-.16),(.16,-.16),(.20,.42),(0,.70),(-.20,.42)],.22,.48)+box(-.52,-.65,.10,.27,.68,.19)+box(.52,-.65,.10,.27,.68,.19)
    if kind=='GROUND':
        result=box(0,0,.05,1.18,2.1,.38)+box(0,.15,.43,.88,.90,.38)+box(0,.78,.43,.9,.42,.18)
        for x in (-.70,.70):
            for y in (-.72,.72):result+=box(x,y,-.12,.33,.51,.47)
        return result
    if kind=='GRAVLEV':
        return prism([(-.3,-1.0),(.3,-1.0),(.40,.48),(0,1.1),(-.40,.48)],.05,.27)+box(0,-.10,.27,.43,.52,.24)+box(-.58,-.2,.01,.26,1.14,.20)+box(.58,-.2,.01,.26,1.14,.20)
    if kind=='BOAT':
        return prism([(-.5,-1.0),(.5,-1.0),(.58,.42),(0,1.2),(-.58,.42)],-.15,.23)+box(0,-.18,.23,.7,.95,.28)
    return []

def project(kind,large,w,h):
    faces=mesh(kind,large)
    if not faces:return []
    az=radians(35);el=radians(31)
    def transform(p):
        x,y,z=p
        X=x*cos(az)-y*sin(az);Y=x*sin(az)+y*cos(az)
        return (X,Y*sin(el)-z*cos(el),Y*cos(el)+z*sin(el))
    transformed=[([transform(p) for p in points],shade) for points,shade in faces]
    points=[p for face,_ in transformed for p in face]
    loX,hiX=min(p[0] for p in points),max(p[0] for p in points)
    loY,hiY=min(p[1] for p in points),max(p[1] for p in points)
    scale=min(max(1,w-26)/(hiX-loX),max(1,h-34)/(hiY-loY))
    cx=(loX+hiX)/2;cy=(loY+hiY)/2
    return [([coordinate for x,y,_ in face for coordinate in (w/2+(x-cx)*scale,h/2+(y-cy)*scale)],PALETTE[shade])
            for face,shade in sorted(transformed,key=lambda f:sum(p[2] for p in f[0])/len(f[0]))]


class Schematic(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,width=165,height=112,bg=BG,highlightthickness=0)
        self.kind='';self.large=False;self.last=None
        self.bind('<Configure>',lambda _:self.render())
    def set_vehicle(self,kind,large=False):
        self.kind=kind;self.large=large;self.render()
    def render(self):
        w,h=self.winfo_width(),self.winfo_height()
        key=(self.kind,self.large,w,h)
        if key==self.last:return
        self.last=key;self.delete('all')
        if w<10 or h<10:return
        for x in range(10,w,20):self.create_line(x,0,x,h,fill='#1d282f')
        for y in range(10,h,20):self.create_line(0,y,w,y,fill='#1d282f')
        faces=project(self.kind,self.large,w,h)
        if not faces:
            self.create_oval(w/2-24,h/2-24,w/2+24,h/2+24,outline='#41545d')
            self.create_line(w/2-10,h/2,w/2+10,h/2,fill=LINE);self.create_line(w/2,h/2-10,w/2,h/2+10,fill=LINE)
            self.create_text(w/2,h-13,text='NO VEHICLE TYPE',fill='#7c909c',font=('Segoe UI',8))
            return
        for coords,fill in faces:self.create_polygon(*coords,fill=fill,outline=LINE,width=1)
        self.create_text(7,h-8,anchor='sw',text='GENERIC SCHEMATIC',fill='#9ab3bf',font=('Segoe UI',7))

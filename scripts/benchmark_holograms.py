"""Measure reference vs native rendering on locally installed verified meshes."""
from pathlib import Path
import sys
import time
import statistics

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from betty import hologram as h
from betty import config

if h._holo_raster is None:
    raise SystemExit('Compile first: python scripts/build_holo_raster.py')

native=h._holo_raster
catalogue=h.HoloCatalogue()
names=sys.argv[1:] or ['Arrow','F8C Lightning','HM6 Auxilia','MFC','RAPTOR','Perseus','Cyclone']
print('Model | triangles | NumPy median ms | native median ms')
try:
    for name in names:
        row=catalogue.resolve('',name)
        if not row or not row.get('mesh'):
            print(f'{name}: no mesh');continue
        path=Path(config.app_path('data','holograms-mesh',row['mesh']+'.npz'))
        if not path.is_file():
            print(f'{name}: mesh not installed');continue
        vertices,faces=h.load_mesh(path);prepared=h.prepare_mesh(vertices,faces);medians=[]
        for backend in (None,native):
            h._holo_raster=backend
            h.render_mesh(vertices,faces,280,150,34,25,prepared)
            elapsed=[]
            for yaw in range(0,360,45):
                start=time.perf_counter();h.render_mesh(vertices,faces,280,150,yaw,25,prepared)
                elapsed.append((time.perf_counter()-start)*1000)
            medians.append(f'{statistics.median(elapsed):.1f}')
        print(name,len(faces),*medians,sep=' | ',flush=True)
finally:h._holo_raster=native

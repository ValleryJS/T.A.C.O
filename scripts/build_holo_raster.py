"""Compile the small native CPU rasterizer for the current Python platform."""
from pathlib import Path
import os
from setuptools import Extension, setup

ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
setup(
    name='sentinel-holo-raster',
    version='1.0',
    ext_modules=[Extension('betty._holo_raster',['betty/_holo_raster.c'])],
    script_args=['build_ext','--inplace'],
)

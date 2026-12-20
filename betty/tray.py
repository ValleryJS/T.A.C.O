"""Windows notification-area icon. Worker callbacks communicate via a queue, not Tk."""
import os
import queue
import threading


class Tray:
    def __init__(self):
        self.messages=queue.Queue();self.icon=None;self.thread=None;self.ready=False

    @property
    def available(self): return os.name=='nt'

    def post(self,command): self.messages.put(command)

    def drain(self):
        commands=[]
        while True:
            try: commands.append(self.messages.get_nowait())
            except queue.Empty:return commands

    def start(self):
        if not self.available: raise OSError('System tray is available on Windows.')
        if self.ready:self.post('ready');return
        if self.thread and self.thread.is_alive():return
        # Import only on Windows, so Linux source and headless tests do not initialize X11.
        import pystray
        from PIL import Image, ImageDraw
        image=Image.new('RGBA',(64,64),(16,18,22,255));d=ImageDraw.Draw(image)
        d.ellipse((6,6,58,58),outline=(217,81,81),width=4);d.ellipse((19,19,45,45),outline=(217,81,81),width=2)
        d.line((32,32,49,12),fill=(255,255,255),width=3);d.ellipse((29,29,35,35),fill=(255,255,255))
        self.icon=pystray.Icon('REDLINE_SENTINEL',image,'REDLINE SENTINEL',pystray.Menu(
            pystray.MenuItem('Open SENTINEL',lambda *_:self.post('restore'),default=True),
            pystray.MenuItem('Exit SENTINEL',lambda *_:self.post('exit'))))
        def setup(icon):
            try: icon.visible=True;self.ready=True;self.post('ready')
            except Exception:self.post('error');icon.stop()
        def run():
            try:self.icon.run(setup=setup)
            except Exception:self.post('error')
            finally:self.ready=False
        self.thread=threading.Thread(target=run,daemon=True,name='system-tray');self.thread.start()

    def stop(self):
        if self.icon is not None and self.ready:
            try:self.icon.stop()
            except Exception:pass
        self.ready=False

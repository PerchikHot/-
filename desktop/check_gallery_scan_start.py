from pathlib import Path
import ast, sys, threading
from queue import Queue,Empty
from types import SimpleNamespace
p=Path(sys.argv[1])
tree=ast.parse(p.read_text(encoding="utf-8"))
names={"_request_gallery_scan","_launch_gallery_scan","_poll_gallery_scan","_update_gallery_scan_status"}
orig=next(c for c in tree.body if isinstance(c,ast.ClassDef) and any(getattr(n,"name","") in names for n in c.body))
target=ast.parse("class Scan: pass")
target.body[0].body=[n for n in orig.body if getattr(n,"name","") in names]
old=[Path("old/keep.png")]
new=[Path("new/fresh.png")]
def run(fail):
    scheduled=[]
    statuses=[]
    class Thread:
        def __init__(self,target,**kwargs): self.target=target
        def start(self):
            if fail[0]:
                fail[0]=False
                raise RuntimeError("thread unavailable")
            self.target()
    scope=dict(threading=SimpleNamespace(Thread=Thread,Event=threading.Event),Empty=Empty,
               tk=SimpleNamespace(NORMAL="normal",DISABLED="disabled"),
               collect_gallery_images=lambda *a,**k:new, favorite_key=str)
    exec(compile(target,str(p),"exec"),scope)
    g=scope["Scan"]()
    g._gallery_scan_pending=g._gallery_scan_active=g._gallery_scan_job=None
    g._gallery_scan_serial=0
    g._gallery_scan_results=Queue()
    g.gallery_root=Path("old")
    g.gallery_files=old
    g.current_page="gallery"
    g._previewed_path=None
    g._refresh_gallery=lambda:None
    g.after=lambda ms,fn:scheduled.append(fn) or len(scheduled)
    g.gallery_scan_status=SimpleNamespace(config=lambda **kw:statuses.append(kw["text"]))
    g.gallery_cancel_button=SimpleNamespace(config=lambda **kw:statuses.append(kw["state"]))
    return g,scheduled,statuses
g,t,s=run([True])
g._request_gallery_scan(Path("bad"))
assert g.gallery_files is old and g.gallery_root==Path("old")
t.pop(0)()
assert g._gallery_scan_active is None and not t and s[-1]=="disabled"
g._request_gallery_scan(Path("new"))
assert s[-1]=="normal"
t.pop(0)()
assert g.gallery_files is new and g.gallery_root==Path("new") and s[-1]=="disabled"
print("3/3: old gallery kept, failed scan cleared, retry published new library")

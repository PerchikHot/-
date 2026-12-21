from pathlib import Path
import ast,sys,tempfile,threading,os
from queue import Queue,Empty
from types import SimpleNamespace
tree=ast.parse(Path(sys.argv[1]).read_text(encoding="utf-8"))
names={"_request_gallery_scan","_launch_gallery_scan","_poll_gallery_scan","_update_gallery_scan_status"}
orig=next(c for c in tree.body if isinstance(c,ast.ClassDef) and any(getattr(n,"name","") in names for n in c.body))
target=ast.parse("class Scan: pass")
target.body[0].body=[n for n in orig.body if getattr(n,"name","") in names]
idx=next(n for n in tree.body if getattr(n,"name","")=="collect_gallery_images")
class Thread:
    def __init__(self,target,**kwargs): self.run=target
    def start(self): self.run()
def walk(root,onerror,**kwargs):
    if root.name=="blocked":
        onerror(PermissionError(13,"mock root",str(root)))
        return
    if root.name in ("partial", "partial_empty"):
        onerror(PermissionError(13,"mock child",str(root/"locked")))
    yield str(root),[],[] if root.name in ("partial_empty", "empty") else ["open.png"]
scope=dict(Path=Path,os=SimpleNamespace(walk=walk),
           IMAGE_TYPES={".png"},is_linked_gallery_directory=lambda _:False,
           _gallery_entry_order=str,threading=SimpleNamespace(Thread=Thread,Event=threading.Event),
           Empty=Empty,tk=SimpleNamespace(NORMAL="normal",DISABLED="disabled"),favorite_key=str)
exec(compile(ast.Module(body=[idx],type_ignores=[]),"collector","exec"),scope)
exec(compile(target,"gui-scan","exec"),scope)
g=scope["Scan"]()
g._gallery_scan_pending=g._gallery_scan_active=g._gallery_scan_job=None
g._gallery_scan_serial=0
g._gallery_scan_results=Queue()
g.gallery_root=None
g.gallery_files=[]
g.current_page="gallery"
g._previewed_path=None
g._refresh_gallery=lambda:None
jobs=[]
g.after=lambda ms,fn:jobs.append(fn) or len(jobs)
g.gallery_scan_status=SimpleNamespace(config=lambda **kw:None)
g.gallery_cancel_button=SimpleNamespace(config=lambda **kw:None)
with tempfile.TemporaryDirectory() as work:
    for mode in ("partial","blocked","partial_empty","recovered","empty"):
        p=Path(work)/mode
        p.mkdir()
        (p/"open.png").write_bytes(b"fixture")
        g._request_gallery_scan(p)
        jobs.pop(0)()
        if mode=="partial":
            assert g.gallery_files==[p/"open.png"]
            assert "Не все вложенные папки" in g._gallery_scan_note, "Partial scan fails silently"
        elif mode=="blocked":
            assert g.gallery_root.name=="partial" and g.gallery_files[0].is_file()
            assert "Прежняя галерея сохранена" in g._gallery_scan_note
        elif mode=="partial_empty":
            assert g.gallery_root.name=="partial" and g.gallery_files[0].is_file(), "Partial empty erased previous gallery"
            assert "Не все вложенные папки" in g._gallery_scan_note
            assert "Прежняя галерея сохранена" in g._gallery_scan_note
        elif mode=="empty":
            assert g.gallery_root==p and not g.gallery_files and g._gallery_scan_note==""
        else:
            assert g.gallery_root==p and g._gallery_scan_note==""
print("5/5: partial report, root failure, incomplete empty preserves previous, recovery, truly empty clears")

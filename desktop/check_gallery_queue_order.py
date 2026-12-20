from pathlib import Path
from queue import Queue, Empty
from types import SimpleNamespace
import ast, sys, tempfile, threading, time
path=Path(sys.argv[1])
tree=ast.parse(path.read_text(encoding="utf-8"))
names={"_request_gallery_scan","_launch_gallery_scan","_poll_gallery_scan",
       "_update_gallery_scan_status","_cancel_gallery_scan"}
orig=next(c for c in tree.body if isinstance(c,ast.ClassDef)
          and any(getattr(n,"name","") in names for n in c.body))
target=ast.parse("class Scan: pass")
target.body[0].body=[n for n in orig.body if getattr(n,"name","") in names]
assert len(target.body[0].body)==len(names)
def test(cancel_latest):
    with tempfile.TemporaryDirectory() as work:
        roots={k:Path(work)/k for k in ("old","a","b","c")}
        for key,p in roots.items():
            p.mkdir()
            (p/(key+".png")).write_bytes(b"fixture")
        entered,finish=threading.Event(),threading.Event()
        scanned,scheduled,shown=[],[],[]
        def collect(root, *, cancelled, require_root, on_unreadable_directory):
            scanned.append(root.name)
            if root.name=="a":
                entered.set()
                if not finish.wait(3): raise RuntimeError("fixture timed out")
                assert cancelled()
            return list(root.glob("*.png"))
        scope=dict(threading=threading,Empty=Empty,tk=SimpleNamespace(NORMAL="normal",DISABLED="disabled"),
                   collect_gallery_images=collect, favorite_key=str)
        exec(compile(target,str(path),"exec"),scope)
        g=scope["Scan"]()
        g._gallery_scan_pending=g._gallery_scan_active=g._gallery_scan_job=None
        g._gallery_scan_serial=0
        g._gallery_scan_results=Queue()
        g.gallery_root=roots["old"]
        g.gallery_files=list(roots["old"].glob("*.png"))
        g.current_page="gallery"
        g._previewed_path=None
        g._refresh_gallery=lambda:shown.append(g.gallery_root.name)
        g.after=lambda ms,fn:scheduled.append(fn) or len(scheduled)
        g.gallery_scan_status=SimpleNamespace(config=lambda **kw:None)
        g.gallery_cancel_button=SimpleNamespace(config=lambda **kw:None)
        g._request_gallery_scan(roots["a"])
        try:
            assert entered.wait(1)
            g._request_gallery_scan(roots["b"])
            g._request_gallery_scan(roots["c"])
            if cancel_latest:g._cancel_gallery_scan()
        finally:
            finish.set()
        deadline=time.monotonic()+3
        while scheduled and time.monotonic()<deadline:
            scheduled.pop(0)()
            time.sleep(.005)
        assert not scheduled and g._gallery_scan_active is None and g._gallery_scan_pending is None
        assert scanned==(["a"] if cancel_latest else ["a","c"])
        assert shown==([] if cancel_latest else ["c"])
        assert g.gallery_root==roots["old" if cancel_latest else "c"]
        assert g.gallery_files==list(g.gallery_root.glob("*.png"))
for n in range(10):
    for cancel in (False,True):test(cancel)
print("20/20: running A and queued B never overwrite latest C; cancel keeps old gallery")

from pathlib import Path
import ast,sys,tempfile,threading,os,time
from queue import Queue,Empty
from types import SimpleNamespace
tree=ast.parse(Path(sys.argv[1]).read_text(encoding="utf-8"))
names={"_request_gallery_scan","_launch_gallery_scan","_poll_gallery_scan","_update_gallery_scan_status","_reload_folder","_cancel_gallery_scan"}
orig=next(c for c in tree.body if isinstance(c,ast.ClassDef) and any(getattr(n,"name","") in names for n in c.body))
target=ast.parse("class Scan: pass")
target.body[0].body=[n for n in orig.body if getattr(n,"name","") in names]
idx=next(n for n in tree.body if getattr(n,"name","")=="collect_gallery_images")
if os.name != 'posix' or os.geteuid() == 0:
    print('SKIP: requires an unprivileged POSIX process')
    sys.exit(0)
scope=dict(Path=Path,os=os,
           IMAGE_TYPES={".png"},is_linked_gallery_directory=lambda _:False,
           _gallery_entry_order=str,threading=threading,
           Empty=Empty,tk=SimpleNamespace(NORMAL="normal",DISABLED="disabled"),favorite_key=str)
exec(compile(ast.Module(body=[idx],type_ignores=[]),"collector","exec"),scope)
exec(compile(target,"gui-scan","exec"),scope)
g=scope["Scan"]()
g._gallery_scan_pending=g._gallery_scan_active=g._gallery_scan_job=None
g._gallery_scan_serial=0
g._gallery_scan_results=Queue()
g.gallery_root=None
g._gallery_requested_root=None
g.gallery_files=[]
g.current_page="gallery"
g._previewed_path=None
g._refresh_gallery=lambda:None
jobs=[]
g.after=lambda ms,fn:jobs.append(fn) or len(jobs)
g.gallery_scan_status=SimpleNamespace(config=lambda **kw:None)
g.gallery_status=g.gallery_scan_status
g.gallery_cancel_button=SimpleNamespace(config=lambda **kw:None)

def scan(p):
    g._request_gallery_scan(p)
    drain()

def drain():
    deadline=time.monotonic()+3
    while jobs and time.monotonic()<deadline:
        jobs.pop(0)()
        time.sleep(.01)
    assert not jobs, 'worker timed out'

with tempfile.TemporaryDirectory() as work:
    base=Path(work)
    root=base/'active'; root.mkdir()
    folder=root/'locked'; folder.mkdir()
    featured=root/'open.png'; featured.write_bytes(b'fixture')
    inaccessible=folder/'inside.png'; inaccessible.write_bytes(b'fixture')
    scan(root)
    assert set(g.gallery_files)=={featured,inaccessible}
    folder.chmod(0)
    try:
        try:
            next(os.scandir(folder))
        except PermissionError:
            pass
        else:
            raise AssertionError('fixture did not deny access')
        scan(root)
        assert set(g.gallery_files)=={featured,inaccessible}, 'partial same-root rescan removed known images'
        assert 'Прежняя галерея сохранена' in g._gallery_scan_note
        other=base/'other'; other.mkdir()
        visible=other/'seen.png'; visible.write_bytes(b'fixture')
        child=other/'locked'; child.mkdir(); child.chmod(0)
        try:
            scan(other)
            assert g.gallery_root==other and g.gallery_files==[visible]
            assert 'Не все вложенные папки' in g._gallery_scan_note
        finally:
            child.chmod(0o700)
    finally:
        folder.chmod(0o700)
    inaccessible.unlink()
    scan(root)
    assert g.gallery_files==[featured] and not g._gallery_scan_note
print('4/4: initial scan, failed same-folder refresh, partial switch, complete refresh removes deleted files')

with tempfile.TemporaryDirectory() as work:
    base=Path(work)
    prior=g.gallery_root
    old=g.gallery_files[:]
    target=base/'reattached'
    scan(target)
    assert g.gallery_root==prior and g.gallery_files==old
    target.mkdir()
    new=target/'new.png'; new.write_bytes(b'fixture')
    g._reload_folder(); drain()
    assert g.gallery_root==target and g.gallery_files==[new], 'Reload retried the previously displayed folder'
    missing=base/'cancelled'
    scan(missing)
    g._cancel_gallery_scan()
    g._reload_folder(); drain()
    assert g.gallery_root==target and g.gallery_files==[new] and not g._gallery_scan_note
    g.gallery_root=None;g.gallery_files=[]
    first=base/'first'
    scan(first)
    first.mkdir(); image=first/'first.png'; image.write_bytes(b'fixture')
    g._reload_folder(); drain()
    assert g.gallery_root==first and g.gallery_files==[image], 'Reload after first failed selection did not retry'
print('3/3 additional: failed switch retry, cancel fallback, failed first selection retry')

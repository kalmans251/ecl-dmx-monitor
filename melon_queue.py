"""Read the visible Melon queue through its confirmed accessibility container."""
import json
import os
import subprocess
import sys
from pathlib import Path
from melon_desktop import desktop_state, parse_result
from melon_media import desktop_check

def clean(s):
    return " ".join(str(s or "").split())[:300]

def read_queue():
    state,win,pids=desktop_state(desktop_check())
    if not win: return {"items":[],"error":state.get("error","멜론 창 없음")}
    from pywinauto import Desktop
    root=Desktop(backend="uia").window(handle=win["hwnd"]).wrapper_object()
    if root.element_info.process_id!=win["pid"]: raise RuntimeError("멜론 창 변경")
    containers=[n for n in root.descendants(auto_id="list-tab-content-song") if n.element_info.process_id in pids and n.is_visible()]
    if len(containers)!=1: return {"items":[],"error":"멜론 오른쪽 재생목록 탭을 열어주세요."}
    panel=containers[0]
    nodes=panel.descendants()
    # The confirmed queue exposes a checkbox whose accessible name combines song and artist.
    # Read text from that row where available, preserving the source label otherwise.
    items=[]
    for box in nodes:
        try:
            el=box.element_info
            if el.process_id not in pids or el.control_type!="CheckBox": continue
            label=clean(el.name)
            if not label or label in ("전체선택","전체 선택","선택","모두 선택"): continue
            if len(items)>=150: break
            title=label;artist="";art=None
            # A row may contain the checkbox and its metadata in nested groups.
            parent=box
            for _ in range(4):
                parent=parent.parent()
                if parent.element_info.process_id not in pids: break
                if parent.element_info.automation_id=="list-tab-content-song": break
                children=parent.descendants()
                if len(children)>80: break
                checks=[n for n in children if n.element_info.control_type=="CheckBox"]
                if len(checks)!=1: break
                for child in children:
                    ce=child.element_info
                    if ce.process_id not in pids: continue
                    name=clean(ce.name)
                    if ce.control_type in ("Text","Hyperlink","Button") and name.endswith(" 아티스트 채널"):
                        candidate=name[:-len(" 아티스트 채널")].strip()
                        if candidate and label.endswith(" "+candidate):
                            title=label[:-(len(candidate)+1)];artist=candidate
                    if ce.control_type in ("Image","Hyperlink") and (ce.control_type=="Image" or name.endswith(" 곡 재생")):
                        try:
                            rect=child.rectangle()
                            if 24<=rect.width()<=100 and 24<=rect.height()<=100 and .75<=rect.width()/rect.height()<=1.33:
                                art=child
                        except Exception: pass
                if artist or art is not None: break
            # Current song window title is authoritative for the matching queue row only.
            current_title=clean(state.get("title"))
            current_artist=clean(state.get("artist"))
            is_current=bool(current_title and (label==current_title or label.startswith(current_title+" ")) and
                            (not current_artist or label.endswith(current_artist) or clean(label[len(current_title):]).replace(" 아티스트 채널","")==current_artist))
            if is_current: title=current_title;artist=current_artist
            item={"label":label,"title":title,"artist":artist,"current":is_current}
            if art is not None:
                encoded=cover_from_visible_element(art,win)
                if encoded: item["cover"]=encoded
            items.append(item)
        except Exception: continue
    return {"items":items,"total":len(items),"source":"Melon UI Automation","error":"" if items else "재생목록 곡 항목을 읽지 못했습니다."}

def cover_from_visible_element(element,win):
    """Capture only a small album rectangle from the actual foreground Melon window.
    No full desktop captures, no network fetching or fabricated art.
    """
    try:
        import ctypes
        from ctypes import wintypes as w
        from PIL import ImageGrab
        import io,base64
        user=ctypes.WinDLL("user32",use_last_error=True)
        user.GetForegroundWindow.restype=w.HWND
        user.WindowFromPoint.argtypes=[w.POINT]
        user.WindowFromPoint.restype=w.HWND
        user.GetAncestor.argtypes=[w.HWND,w.UINT]
        user.GetAncestor.restype=w.HWND
        hwnd=win["hwnd"]
        if user.GetForegroundWindow()!=hwnd or not element.is_visible(): return None
        r=element.rectangle()
        if not (24<=r.width()<=100 and 24<=r.height()<=100): return None
        for x,y in [(r.left+1,r.top+1),(r.right-2,r.top+1),(r.left+1,r.bottom-2),(r.right-2,r.bottom-2),((r.left+r.right)//2,(r.top+r.bottom)//2)]:
            if user.GetAncestor(user.WindowFromPoint(w.POINT(x,y)),2)!=hwnd: return None
        image=ImageGrab.grab(bbox=(r.left,r.top,r.right,r.bottom),all_screens=True).convert("RGB")
        if user.GetForegroundWindow()!=hwnd: return None
        image.thumbnail((72,72))
        out=io.BytesIO();image.save(out,"JPEG",quality=72)
        return base64.b64encode(out.getvalue()).decode("ascii")
    except Exception: return None

def query_queue():
    if sys.platform!="win32": return {"items":[],"error":"Windows 멜론 전용"}
    try:
        r=subprocess.run([sys.executable,"-u",str(Path(__file__).resolve()),"--worker"],capture_output=True,encoding="utf-8",errors="replace",timeout=18,env={**os.environ,"PYTHONIOENCODING":"utf-8"},creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return parse_result(r)
    except Exception as e: return {"items":[],"error":str(e)[:200]}

if __name__=="__main__":
    if "--worker" in sys.argv:
        try: print(json.dumps(read_queue(),ensure_ascii=False),flush=True)
        except Exception as e: print(json.dumps({"items":[],"error":str(e)[:300]},ensure_ascii=False),flush=True)
    else: print(json.dumps(query_queue(),ensure_ascii=False,indent=2),flush=True)

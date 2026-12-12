"""Read-only Melon queue and timeline metadata, isolated from transport commands."""
import atexit
import json
import re
import sys
import time
from pathlib import Path
from melon_desktop import desktop_state, PersistentWorker, transport_role, find_transport
from melon_media import desktop_check

QUEUE_ID="list-tab-content-song"
CLOCK=re.compile(r"(?<![\d:])(?:\d{1,2}:)?\d{1,3}:[0-5]\d(?![\d:])")

def clean(s):
    return " ".join(str(s or "").split())[:300]

def seconds(s):
    parts=[int(x) for x in s.split(":")]
    return parts[-1]+60*parts[-2]+(3600*parts[0] if len(parts)==3 else 0)

def time_values(text):
    return [seconds(v) for v in CLOCK.findall(clean(text))]

def timeline_pair(rows, bounds):
    """Use only clock text immediately above the verified transport row.
    No estimates, no time text from chart rows or song titles.
    """
    l,t,r,b=bounds
    h=max(1,b-t)
    nearby=[x for x in rows if x["rect"][0]>=l-h*2 and x["rect"][2]<=r+h
            and t-h*4<=x["rect"][1]<t and x["rect"][3]<=t+h*.25]
    exact=[]
    for x in nearby:
        s=clean(x["name"])
        if CLOCK.fullmatch(s): exact.append(x)
    # Deduplicate accessibility text exposed by overlapping wrappers.
    uniq={}
    for x in exact:
        k=(x["name"],tuple(round(v/4) for v in x["rect"]))
        uniq[k]=x
    exact=list(uniq.values())
    pairs=[]
    for a in exact:
        for z in exact:
            if a is z: continue
            ar,zr=a["rect"],z["rect"]
            if zr[0]<=ar[0] or abs((ar[1]+ar[3])-(zr[1]+zr[3]))>h: continue
            p,d=time_values(a["name"])[0],time_values(z["name"])[0]
            if d>0 and 0<=p<=d<=86400:
                pairs.append((a,z,p,d))
    if len(pairs)==1: return pairs[0]
    return None

def row_metadata(label,names,current_title="",current_artist=""):
    label=clean(label)
    title=label; artist=""
    for name in names:
        name=clean(name)
        if name.endswith(" 아티스트 채널"):
            a=name[:-len(" 아티스트 채널")].strip()
            if a and label.endswith(" "+a):
                title=label[:-(len(a)+1)];artist=a;break
    # Exact child text may expose title and artist separately.
    if not artist:
        texts={clean(n) for n in names if clean(n)}
        for n in sorted(texts,key=len,reverse=True):
            if label.startswith(n+" ") and label[len(n)+1:] in texts:
                title=n;artist=label[len(n)+1:];break
    current=bool(current_title and (label==current_title or label==current_title+" "+current_artist or label==current_title+" "+current_artist+" 아티스트 채널"))
    if current: title=current_title;artist=current_artist
    return {"label":label,"title":title,"artist":artist,"current":current}

def info(node,pids):
    try:
        el=node.element_info
        if el.process_id not in pids: return None
        return {"node":node,"name":clean(el.name),"type":el.control_type,"id":clean(el.automation_id)}
    except Exception: return None

def rect_of(row):
    try:
        r=row["node"].rectangle()
        return [r.left,r.top,r.right,r.bottom]
    except Exception: return None

def inside(r,p):
    return r is not None and p is not None and r[0]>=p[0]-3 and r[2]<=p[2]+3 and r[1]>=p[1]-3 and r[3]<=p[3]+3

class MetadataCache:
    def __init__(self):
        self.root=None
        self.win=None
        self.pids=set()
        self.clock_nodes=[]
        self.clock_bounds=None
        self.last_full=0
        self.last_queue={"items":[],"error":"재생목록 조회 대기"}
        self.title=""
        self.artist=""

    def discover(self):
        state,win,pids=desktop_state(desktop_check())
        if not win: raise RuntimeError(state.get("error","멜론 창 없음"))
        from pywinauto import Desktop
        root=Desktop(backend="uia").window(handle=win["hwnd"]).wrapper_object()
        if root.element_info.process_id!=win["pid"]: raise RuntimeError("멜론 창 변경")
        self.root=root;self.win=win;self.pids=pids
        self.title=state.get("title","");self.artist=state.get("artist","")
        nodes=root.descendants()
        if not nodes: nodes=root.descendants()
        rows=[r for n in nodes if (r:=info(n,pids)) is not None]
        self.last_full=time.monotonic()
        return rows

    def scan_clock(self,rows):
        transport=[]
        clocks=[]
        for x in rows:
            role=transport_role(x["name"]) if x["type"]=="Button" else None
            isclock=x["type"] in ("Text","Custom","Slider","Edit") and bool(time_values(x["name"]))
            if not role and not isclock: continue
            r=rect_of(x)
            if not r: continue
            if role:
                try:
                    if not x["node"].is_visible(): continue
                except Exception: continue
                transport.append({**x,"role":role,"rect":r})
            elif isclock:
                clocks.append({**x,"rect":r})
        group=find_transport(transport)
        self.clock_nodes=[]
        self.clock_bounds=None
        if not group: return {"clock_candidates":[],"timeline_error":"재생 버튼 그룹 미확인"}
        bounds=[min(x["rect"][0] for x in group.values()),min(x["rect"][1] for x in group.values()),
                max(x["rect"][2] for x in group.values()),max(x["rect"][3] for x in group.values())]
        self.clock_bounds=bounds
        pair=timeline_pair(clocks,bounds)
        h=bounds[3]-bounds[1]
        candidates=[{"name":x["name"],"type":x["type"],"rect":x["rect"]} for x in clocks if
                    bounds[0]-2*h<=x["rect"][0]<=bounds[2]+h and bounds[1]-4*h<=x["rect"][1]<=bounds[3]][:20]
        if not pair: return {"clock_candidates":candidates,"timeline_error":"시간 표시 두 개를 확실히 식별하지 못했습니다."}
        a,z,p,d=pair
        self.clock_nodes=[a["node"],z["node"]]
        return {"position":p,"duration":d,"clock_candidates":candidates}

    def read_clock(self):
        if not self.win or len(self.clock_nodes)!=2: return {}
        try:
            import ctypes
            from ctypes import wintypes as w
            u=ctypes.WinDLL("user32",use_last_error=True)
            u.IsWindow.argtypes=[w.HWND]
            u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
            u.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
            hwnd=self.win["hwnd"];pid=w.DWORD()
            if not u.IsWindow(hwnd) or not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=self.win["pid"]: raise RuntimeError("창 변경")
            title=ctypes.create_unicode_buffer(512);u.GetWindowTextW(hwnd,title,len(title))
            if title.value!=self.win["title"]:
                self.clock_nodes=[];return {}
            rows=[]
            for n in self.clock_nodes:
                x=info(n,self.pids)
                if not x or not n.is_visible(): raise RuntimeError("시간 요소 변경")
                r=rect_of(x)
                if not r: raise RuntimeError("시간 위치 없음")
                rows.append({**x,"rect":r})
            pair=timeline_pair(rows,self.clock_bounds)
            if not pair: raise RuntimeError("시간 표시 변경")
            return {"position":pair[2],"duration":pair[3],"title":self.title,"artist":self.artist,"sampled_at":time.time()}
        except Exception:
            self.clock_nodes=[]
            return {}

    def read_queue(self):
        rows=self.discover()
        clock=self.scan_clock(rows)
        panels=[x for x in rows if x["id"]==QUEUE_ID]
        result={"items":[],"source":"Melon UI Automation","descendant_count":len(rows),"panel_count":len(panels),
                "clock_candidates":clock.get("clock_candidates",[]),"timeline_error":clock.get("timeline_error","")}
        if len(panels)!=1:
            result["error"]="재생목록 영역 ID 미확인 (발견 "+str(len(panels))+"개, 전체 "+str(len(rows))+"개 요소)"
            return result
        panel=panels[0];pr=rect_of(panel)
        if not pr: return {**result,"error":"재생목록 영역 위치 미확인"}
        children=[r for n in panel["node"].descendants() if (r:=info(n,self.pids)) is not None]
        result["panel_children"]=len(children)
        # Some Chromium versions expose queue content as a sibling instead of child.
        # Only use geometry fallback when both the exact panel and right-side row are known.
        boxes=[x for x in children if x["type"]=="CheckBox" and x["name"] not in ("","전체선택","전체 선택","선택","모두 선택")]
        scope=children
        if not boxes:
            scope=[]
            for x in rows:
                if x["type"] not in ("CheckBox","Text","Hyperlink","Button","Image"): continue
                r=rect_of(x)
                if inside(r,pr): scope.append({**x,"rect":r})
            boxes=[x for x in scope if x["type"]=="CheckBox" and x["name"] not in ("","전체선택","전체 선택","선택","모두 선택")]
            result["scope"]="panel geometry fallback"
        else: result["scope"]="panel descendants"
        result["checkbox_count"]=len(boxes)
        # One pass over the scoped tree, instead of re-enumerating ancestors for every song.
        candidates=[]
        for x in scope:
            if x["type"] not in ("Text","Hyperlink","Button","Image"): continue
            r=x.get("rect") or rect_of(x)
            if r: candidates.append({**x,"rect":r})
        items=[]
        for box in boxes[:150]:
            r=box.get("rect") or rect_of(box)
            if not r: continue
            mid=(r[1]+r[3])/2
            siblings=[x for x in candidates if x["rect"][0]>=r[2]-3 and abs((x["rect"][1]+x["rect"][3])/2-mid)<=35]
            # Queue row checkbox label is the primary source. Never infer from the chart.
            item=row_metadata(box["name"],[x["name"] for x in siblings],self.title,self.artist)
            arts=[x for x in siblings if (x["type"]=="Image" or (x["type"]=="Hyperlink" and x["name"].endswith(" 곡 재생")))
                  and 24<=x["rect"][2]-x["rect"][0]<=100 and 24<=x["rect"][3]-x["rect"][1]<=100
                  and .75<=(x["rect"][2]-x["rect"][0])/(x["rect"][3]-x["rect"][1])<=1.33 and inside(x["rect"],pr)]
            if arts and inside(r,pr):
                art=min(arts,key=lambda x:x["rect"][0])
                encoded=cover_from_visible_element(art["node"],self.win)
                if encoded: item["cover"]=encoded
            items.append(item)
        result.update(items=items,total=len(items),cover_count=sum(bool(x.get("cover")) for x in items),
                      error="" if items else "재생목록 영역은 인식됐지만 곡 체크박스가 없거나 읽을 수 없습니다.")
        return result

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


_cache=MetadataCache()
_worker=PersistentWorker(Path(__file__))
atexit.register(_worker.close)

def query_queue():
    if sys.platform!="win32": return {"items":[],"error":"Windows 멜론 전용"}
    try: return _worker.request("queue")
    except Exception as e: return {"items":[],"error":str(e)[:300]}

def query_clock():
    if sys.platform!="win32": return {}
    try: return _worker.request("clock")
    except Exception: return {}

def close_metadata():
    _worker.close()

def serve():
    for line in sys.stdin:
        ident=None
        try:
            req=json.loads(line);ident=req["id"]
            if req["action"]=="queue": data=_cache.read_queue()
            elif req["action"]=="clock": data=_cache.read_clock()
            else: raise ValueError("unknown metadata request")
            response={"id":ident,"ok":True,"result":data}
        except Exception as e:
            response={"id":ident,"ok":False,"error":str(e)[:500]}
        print(json.dumps(response,ensure_ascii=False),flush=True)

if __name__=="__main__":
    if "--serve-worker" in sys.argv: serve()
    else:
        print("ECL Melon queue / timeline diagnostic v2",flush=True)
        result=query_queue();result["timeline"]=query_clock()
        # Keep diagnostics compact: no base64 artwork.
        for row in result.get("items",[]): row["has_cover"]=bool(row.pop("cover",None))
        print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)

"""Read-only Melon queue and timeline metadata, isolated from transport commands."""
import atexit
import json
import math
import re
import sys
import time
from pathlib import Path
from melon_desktop import desktop_state, PersistentWorker, transport_role, find_transport
from melon_media import desktop_check

QUEUE_ID="list-tab-content-song"
NON_SONG={"","전체선택","전체 선택","선택","모두 선택","곡 목록 전체","곡목록 전체","곡 목록 전체 선택"}
CLOCK=re.compile(r"(?<![\d:])(?:\d{1,2}:)?\d{1,3}:[0-5]\d(?![\d:])")

def clean(s):
    return " ".join(str(s or "").split())[:300]

def seconds(s):
    parts=[int(x) for x in s.split(":")]
    return parts[-1]+60*parts[-2]+(3600*parts[0] if len(parts)==3 else 0)

def time_values(text):
    return [seconds(v) for v in CLOCK.findall(clean(text))]

def seek_slider_time(fields):
    """Confirmed Melon slider: Korean total/elapsed text, corroborated by range."""
    if clean(fields.get("name"))!="탐색 위치": return None
    def parse_units(s):
        m=re.fullmatch(r"(?:(\d+)\s*시간\s*)?(?:(\d+)\s*분\s*)?(?:(\d+)\s*초\s*)?",s.strip())
        if not m or not any(v is not None for v in m.groups()): return None
        h,mi,sec=(int(v or 0) for v in m.groups())
        if sec>=60 or (h and mi>=60): return None
        return h*3600+mi*60+sec
    pair=None
    for key in ("value","legacy_value","help"):
        m=re.fullmatch(r"전체\s*(.+?)\s*중\s*(.+)",clean(fields.get(key)))
        if m:
            d,p=map(parse_units,m.groups())
            if p is not None and d is not None and 0<=p<=d<=86400 and d>0:
                pair=(p,d);break
    if pair is None: return None
    rv=fields.get("range")
    if rv is not None:
        if len(rv)!=3 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in rv): return None
        lo,hi,v=rv
        if abs(lo)>0.01 or abs(hi-pair[1])>1 or abs(v-pair[0])>1: return None
        # Range is in seconds only when its values agree with explicit Korean time.
        return round(v),round(hi)
    return pair

def timeline_pair(rows, bounds):
    """Read actual time strings in the verified transport area."""
    l,t,r,b=bounds
    h=max(1,b-t)
    nearby=[x for x in rows if x["rect"][0]>=l-3*h and x["rect"][2]<=r+2*h
            and t-h*8<=x["rect"][1]<t and x["rect"][3]<=t+h*.25]
    # Explicit elapsed/duration or a pair in a single accessibility field.
    for x in nearby:
        s=clean(x["name"])
        vals=time_values(s)
        if len(vals)==2 and 0<=vals[0]<=vals[1]<=86400 and vals[1]>0:
            if re.fullmatch(r"\s*[\d:]+\s*(?:/|·|\s)\s*[\d:]+\s*",s) or (
                    re.search(r"현재|경과|elapsed|current",s,re.I) and re.search(r"전체|총|duration|total",s,re.I)):
                return x,x,vals[0],vals[1]
    exact=[]
    for x in nearby:
        s=clean(x["name"])
        if CLOCK.fullmatch(s): exact.append(x)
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
            if d>0 and 0<=p<=d<=86400: pairs.append((a,z,p,d))
    # Prefer the clock row closest to the playback controls, but do not resolve ties.
    if len(pairs)>1:
        pairs.sort(key=lambda x: max(x[0]["rect"][3],x[1]["rect"][3]),reverse=True)
        if max(pairs[0][0]["rect"][3],pairs[0][1]["rect"][3])-max(pairs[1][0]["rect"][3],pairs[1][1]["rect"][3])>h*.5:
            return pairs[0]
    if len(pairs)==1: return pairs[0]
    return None

def read_fields(row):
    """Names plus accessible help/value strings; numeric slider percentages are not seconds."""
    node=row["node"]
    fields={"name":row["name"]}
    try:
        el=node.element_info.element
        fields["help"]=clean(el.CurrentHelpText)
    except Exception: pass
    try: fields["value"]=clean(node.iface_value.CurrentValue)
    except Exception: pass
    try: fields["legacy_value"]=clean(node.iface_legacy_iaccessible.CurrentValue)
    except Exception: pass
    try:
        rv=node.iface_range_value
        fields["range"]=[float(rv.CurrentMinimum),float(rv.CurrentMaximum),float(rv.CurrentValue)]
    except Exception: pass
    return fields

def field_clock_rows(row):
    fields=read_fields(row)
    out=[]
    for key in ("name","help","value","legacy_value"):
        value=fields.get(key,"")
        if time_values(value):
            out.append({**row,"name":value,"field":key})
    return out,fields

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
    # The checkbox can repeat the title before the artist (observed in Melon).
    if not artist:
        texts={clean(n) for n in names if clean(n)}
        for n in sorted(texts,key=len,reverse=True):
            prefix=n+" "+n+" "
            if label.startswith(prefix) and label[len(prefix):] in texts:
                title=n;artist=label[len(prefix):];break
    if not artist:
        words=label.split()
        for k in range((len(words)-1)//2,1,-1):
            if words[:k]==words[k:2*k] and words[2*k:]:
                title=" ".join(words[:k]);artist=" ".join(words[2*k:]);break
    if artist:
        parts=title.split(" ")
        if len(parts)%2==0 and parts[:len(parts)//2]==parts[len(parts)//2:]:
            title=" ".join(parts[:len(parts)//2])
    current=bool(current_title and (label==current_title or label==current_title+" "+current_artist or label==current_title+" "+current_artist+" 아티스트 채널"))
    if not current and current_title and current_artist and title==current_title and artist==current_artist: current=True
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
        self.seek_node=None
        self.queue_panel=None
        self.play_targets={}
        self.scroll_node=None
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
        for x in rows:
            role=transport_role(x["name"]) if x["type"]=="Button" else None
            if not role: continue
            r=rect_of(x)
            if not r: continue
            try:
                if not x["node"].is_visible(): continue
            except Exception: continue
            transport.append({**x,"role":role,"rect":r})
        group=find_transport(transport)
        self.clock_nodes=[]
        self.clock_bounds=None
        self.seek_node=None
        if not group: return {"clock_candidates":[],"timeline_error":"재생 버튼 그룹 미확인"}
        bounds=[min(x["rect"][0] for x in group.values()),min(x["rect"][1] for x in group.values()),
                max(x["rect"][2] for x in group.values()),max(x["rect"][3] for x in group.values())]
        self.clock_bounds=bounds
        l,t,r,b=bounds;h=b-t
        clocks=[];diagnostics=[];seek_candidates=[]
        for x in rows:
            if x["type"] not in ("Text","Custom","Slider","Edit","Button","Group","ProgressBar","Hyperlink"): continue
            # Avoid expensive property reads for unrelated chart items.
            if x["type"] not in ("Slider","ProgressBar") and not (time_values(x["name"]) or re.search(r"시간|재생 위치|진행|duration|elapsed|seek|progress|time",x["name"]+" "+x["id"],re.I)):
                continue
            rect=rect_of(x)
            if not rect or not (l-3*h<=rect[0]<=r+2*h and t-8*h<=rect[1]<=b+h): continue
            row={**x,"rect":rect}
            entries,fields=field_clock_rows(row)
            clocks.extend(entries)
            if x["type"]=="Slider" and x["name"]=="탐색 위치":
                pair=seek_slider_time(fields)
                if pair is not None:
                    try:
                        if x["node"].is_visible(): seek_candidates.append((x["node"],pair))
                    except Exception: pass
            if len(diagnostics)<40:
                diagnostics.append({"type":x["type"],"id":x["id"],"rect":rect,**fields})
        if len(seek_candidates)==1:
            self.seek_node,(p,d)=seek_candidates[0]
            return {"position":p,"duration":d,"clock_candidates":diagnostics,"timeline_source":"Melon seek slider"}
        pair=timeline_pair(clocks,bounds)
        if not pair:
            return {"clock_candidates":diagnostics,"timeline_error":"실제 시간값 미확인 · 접근성 이름/Value/HelpText/RangeValue 확인"}
        a,z,p,d=pair
        self.clock_nodes=[(a["node"],a["field"]),(z["node"],z["field"])]
        return {"position":p,"duration":d,"clock_candidates":diagnostics}

    def read_clock(self):
        if not self.win or (self.seek_node is None and len(self.clock_nodes)!=2): return {}
        try:
            import ctypes
            from ctypes import wintypes as w
            u=ctypes.WinDLL("user32",use_last_error=True)
            u.IsWindow.argtypes=[w.HWND]
            u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
            u.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
            hwnd=self.win["hwnd"];pid=w.DWORD()
            if not u.IsWindow(hwnd) or not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=self.win["pid"]: raise RuntimeError("창 변경")
            def title_now():
                title=ctypes.create_unicode_buffer(512);u.GetWindowTextW(hwnd,title,len(title))
                return title.value
            before=title_now()
            if not before: return {}
            # Track transitions invalidate old samples; refresh metadata on next full scan.
            if before!=self.win["title"]:
                self.clock_nodes=[];self.seek_node=None
                return {"refresh_required":True}
            if self.seek_node is not None:
                x=info(self.seek_node,self.pids)
                if not x or x["type"]!="Slider" or not self.seek_node.is_visible(): raise RuntimeError("탐색 위치 변경")
                result=seek_slider_time(read_fields(x))
                if result is None: raise RuntimeError("시간 값 변경")
                p,d=result
                source="Melon seek slider"
            else:
                rows=[]
                for n,field in self.clock_nodes:
                    x=info(n,self.pids)
                    if not x or not n.is_visible(): raise RuntimeError("시간 요소 변경")
                    r=rect_of(x)
                    if not r: raise RuntimeError("시간 위치 없음")
                    fields=read_fields(x)
                    rows.append({**x,"rect":r,"name":fields.get(field,"")})
                pair=timeline_pair(rows,self.clock_bounds)
                if not pair: raise RuntimeError("시간 표시 변경")
                p,d=pair[2:];source="Melon time text"
            if title_now()!=before: return {"refresh_required":True}
            writable=False
            if self.seek_node is not None:
                try: writable=not bool(self.seek_node.iface_range_value.CurrentIsReadOnly)
                except Exception: pass
            return {"position":p,"duration":d,"title":self.title,"artist":self.artist,"sampled_at":time.time(),"timeline_source":source,"seek_ready":writable}
        except Exception:
            self.clock_nodes=[];self.seek_node=None
            return {"refresh_required":True}

    def seek(self,value):
        if not isinstance(value,dict) or set(value)!={"seconds","title","artist"} or type(value["seconds"]) is not int:
            raise ValueError("재생 위치 요청 오류")
        clock=self.read_clock()
        if not clock.get("seek_ready") or (clock.get("title"),clock.get("artist"))!=(value["title"],value["artist"]):
            raise RuntimeError("현재 곡 또는 탐색 슬라이더가 변경되었습니다. 화면 갱신 후 다시 시도하세요.")
        target=value["seconds"]
        if not 0<=target<=clock["duration"]: raise ValueError("재생 위치 범위 오류")
        rv=self.seek_node.iface_range_value
        if rv.CurrentIsReadOnly: raise RuntimeError("멜론 탐색 위치가 읽기 전용입니다.")
        if abs(float(rv.CurrentMinimum))>.01 or abs(float(rv.CurrentMaximum)-clock["duration"])>1:
            raise RuntimeError("재생 위치 범위 변경")
        rv.SetValue(float(target))
        return {"accepted":True,"message":"멜론 재생 위치 변경 요청 완료 · 실제 시간 갱신 확인"}

    def scroll_info(self):
        if self.scroll_node is None: return {"previous":False,"next":False}
        try:
            sp=self.scroll_node.iface_scroll
            if not sp.CurrentVerticallyScrollable: return {"previous":False,"next":False}
            pct=float(sp.CurrentVerticalScrollPercent)
            if not 0<=pct<=100: return {"previous":False,"next":False}
            return {"previous":pct>.1,"next":pct<99.9,"percent":round(pct,1)}
        except Exception: return {"previous":False,"next":False}

    def find_scroll(self,panel,children,pr):
        self.scroll_node=None
        # Restrict scroll to the verified playlist panel or a similarly bounded
        # scroll container. Never scroll the whole Melon document/chart.
        candidates=[panel]
        # Do not query ScrollPattern for every song's nested group. Only inspect
        # the playlist itself, its ancestors and large top-level child containers.
        try:
            for n in panel["node"].children():
                x=info(n,self.pids)
                if x and x["type"] in ("Pane","Group","Custom","List","DataGrid"):
                    candidates.append(x)
        except Exception: pass
        try:
            n=panel["node"]
            for _ in range(3):
                n=n.parent()
                x=info(n,self.pids)
                if not x: break
                candidates.append(x)
        except Exception: pass
        w,h=pr[2]-pr[0],pr[3]-pr[1]
        if min(w,h)<=0: return
        valid=[]
        for x in candidates:
            try:
                r=rect_of(x)
                if not r or r[2]-r[0]<w*.65 or r[2]-r[0]>w*1.12 or r[3]-r[1]<h*.45 or r[3]-r[1]>h*1.2: continue
                if abs(r[0]-pr[0])>w*.2 or abs(r[2]-pr[2])>w*.2 or abs(r[1]-pr[1])>h*.25: continue
                if not x["node"].is_visible(): continue
                sp=x["node"].iface_scroll
                if sp.CurrentVerticallyScrollable:
                    if x is panel:
                        self.scroll_node=x["node"];return
                    valid.append(x["node"])
            except Exception: continue
        if len(valid)==1: self.scroll_node=valid[0]

    def page(self,direction):
        if direction not in ("previous","next"): raise ValueError("목록 이동 방향 오류")
        # Discover again before changing scroll to avoid stale/moved UIA objects.
        self.read_queue(capture_art=False)
        if not self.scroll_info().get(direction):
            raise RuntimeError("이 방향으로 이동 가능한 멜론 목록 스크롤을 확인하지 못했습니다. 멜론에서 직접 스크롤해 주세요.")
        sp=self.scroll_node.iface_scroll
        # UIA ScrollAmount: NoAmount=2, LargeDecrement=0, LargeIncrement=3.
        sp.Scroll(2,0 if direction=="previous" else 3)
        time.sleep(.25)
        return self.read_queue(capture_art=False)

    def play_item(self,value):
        if not isinstance(value,str) or not 1<=len(value)<=300: raise ValueError("곡 선택 요청 오류")
        # Re-read the actual current page, do not use stale labels or row numbers.
        snapshot=self.read_queue(capture_art=False)
        if sum(x["label"]==value for x in snapshot.get("items",[]))!=1:
            raise RuntimeError("현재 멜론 목록에서 해당 곡을 유일하게 찾지 못했습니다.")
        target=self.play_targets.get(value)
        if not target: raise RuntimeError("곡 재생 버튼이 보이지 않거나 지원되지 않습니다. 목록을 이동해 주세요.")
        node,box,expected,pr=target
        x=info(node,self.pids);bx=info(box,self.pids)
        if not x or not bx or bx["name"]!=value or bx["type"]!="CheckBox" or x["name"]!=expected or x["type"] not in ("Hyperlink","Button") or not x["name"].endswith(" 곡 재생"):
            raise RuntimeError("곡 목록 상태 변경")
        if not node.is_visible() or not node.is_enabled() or not box.is_visible(): raise RuntimeError("곡 재생 버튼 비활성")
        r=rect_of(x);br=rect_of(bx)
        if not inside(r,pr) or not inside(br,pr) or abs((r[1]+r[3]-br[1]-br[3])/2)>22 or r[0]<br[2]-3:
            raise RuntimeError("곡 재생 버튼 위치 변경")
        node.iface_invoke.Invoke()
        return {"accepted":True,"message":"선택 곡 재생 요청 완료 · 실제 재생곡 확인"}

    def read_queue(self,capture_art=False):
        self.queue_panel=None
        self.play_targets={}
        self.scroll_node=None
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
        self.queue_panel=panel["node"]
        self.find_scroll(panel,children,pr)
        result["scroll"]=self.scroll_info()
        # Some Chromium versions expose queue content as a sibling instead of child.
        # Only use geometry fallback when both the exact panel and right-side row are known.
        boxes=[x for x in children if x["type"]=="CheckBox" and x["name"] not in NON_SONG]
        scope=children
        if not boxes:
            scope=[]
            for x in rows:
                if x["type"] not in ("CheckBox","Text","Hyperlink","Button","Image"): continue
                r=rect_of(x)
                if inside(r,pr): scope.append({**x,"rect":r})
            boxes=[x for x in scope if x["type"]=="CheckBox" and x["name"] not in NON_SONG]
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
        cover_candidates=0
        cover_visible=0
        cover_errors={}
        cover_sources={}
        capture=AlbumCapture(self.win)
        for box in boxes[:150]:
            r=box.get("rect") or rect_of(box)
            if not r: continue
            mid=(r[1]+r[3])/2
            siblings=[x for x in candidates if x["rect"][0]>=r[2]-3 and abs((x["rect"][1]+x["rect"][3])/2-mid)<=35]
            # Queue row checkbox label is the primary source. Never infer from the chart.
            item=row_metadata(box["name"],[x["name"] for x in siblings],self.title,self.artist)
            # The confirmed Melon queue exposes an album hyperlink named "... 곡 재생".
            # Only accept one such control in the same visible checkbox row.
            plays=[x for x in siblings if x["type"] in ("Hyperlink","Button") and x["name"].endswith(" 곡 재생")
                   and inside(x["rect"],pr) and inside(r,pr)
                   and abs((x["rect"][1]+x["rect"][3])/2-mid)<=22
                   and 0<x["rect"][2]-x["rect"][0]<=100 and 0<x["rect"][3]-x["rect"][1]<=100]
            item["playable"]=False
            if len(plays)==1:
                play=plays[0]
                try:
                    node=play["node"]
                    if box["node"].is_visible() and node.is_visible() and node.is_enabled() and bool(node.iface_invoke):
                        self.play_targets[item["label"]]=(node,box["node"],play["name"],pr)
                        item["playable"]=True
                except Exception: pass
            arts=[x for x in siblings if (x["type"]=="Image" or (x["type"]=="Hyperlink" and x["name"].endswith(" 곡 재생")))
                  and 24<=x["rect"][2]-x["rect"][0]<=100 and 24<=x["rect"][3]-x["rect"][1]<=100
                  and .75<=(x["rect"][2]-x["rect"][0])/(x["rect"][3]-x["rect"][1])<=1.33 and inside(x["rect"],pr)]
            if arts:
                cover_candidates+=1
                if inside(r,pr):
                    art=min(arts,key=lambda x:x["rect"][0])
                    try:
                        if art["node"].is_visible(): cover_visible+=1
                    except Exception: pass
                    if capture_art:
                        encoded,reason=capture.cover(art["node"])
                        if encoded:
                            item["cover"]=encoded
                            cover_sources[reason]=cover_sources.get(reason,0)+1
                        else: cover_errors[reason]=cover_errors.get(reason,0)+1
            items.append(item)
        from collections import Counter
        counts=Counter(x["label"] for x in items)
        for item in items:
            if counts[item["label"]]!=1:
                item["playable"]=False
                self.play_targets.pop(item["label"],None)
        result.update(items=items,total=len(items),cover_candidates=cover_candidates,cover_visible=cover_visible,cover_count=sum(bool(x.get("cover")) for x in items),cover_errors=cover_errors,cover_sources=cover_sources,
                      error="" if items else "재생목록 영역은 인식됐지만 곡 체크박스가 없거나 읽을 수 없습니다.")
        return result

class AlbumCapture:
    """Capture only the identified Melon HWND; expose cropped album images only."""
    def __init__(self,win):
        self.win=win
        self.image=None
        self.bounds=None
        self.error=None

    def prepare(self):
        if self.image is not None or self.error is not None: return
        try:
            import ctypes
            from ctypes import wintypes as w
            from PIL import ImageGrab
            u=ctypes.WinDLL("user32",use_last_error=True)
            u.IsWindow.argtypes=[w.HWND];u.IsIconic.argtypes=[w.HWND]
            u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
            u.GetWindowRect.argtypes=[w.HWND,ctypes.POINTER(w.RECT)]
            hwnd=self.win["hwnd"];pid=w.DWORD();rect=w.RECT()
            if not u.IsWindow(hwnd) or u.IsIconic(hwnd) or not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=self.win["pid"]:
                self.error="window_changed_or_minimized";return
            if not u.GetWindowRect(hwnd,ctypes.byref(rect)): self.error="window_bounds_failed";return
            bounds=(rect.left,rect.top,rect.right,rect.bottom)
            image=ImageGrab.grab(window=hwnd).convert("RGB")
            if not u.GetWindowRect(hwnd,ctypes.byref(rect)) or bounds!=(rect.left,rect.top,rect.right,rect.bottom):
                self.error="window_moved";return
            # Pillow window capture may use DWM frame bounds instead of GetWindowRect.
            if image.size!=(bounds[2]-bounds[0],bounds[3]-bounds[1]):
                dwm=ctypes.WinDLL("dwmapi")
                dwm.DwmGetWindowAttribute.argtypes=[w.HWND,w.DWORD,ctypes.c_void_p,w.DWORD]
                if dwm.DwmGetWindowAttribute(hwnd,9,ctypes.byref(rect),ctypes.sizeof(rect))==0:
                    bounds=(rect.left,rect.top,rect.right,rect.bottom)
            if image.size!=(bounds[2]-bounds[0],bounds[3]-bounds[1]):
                self.error="capture_size_mismatch";return
            if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=self.win["pid"]:
                self.error="window_changed";return
            self.image=image;self.bounds=bounds
        except TypeError:
            self.error="pillow_window_capture_requires_11_2_1"
        except Exception as e:
            self.error="window_capture_"+type(e).__name__

    def visible_crop(self,element,rect):
        """Fallback when HWND capture is blank. Never capture an obscured rectangle.

        Use physical screen coordinates and verify the entire crop belongs to the
        target window, before and after reading pixels. Do not activate any window.
        """
        try:
            import ctypes
            from ctypes import wintypes as w
            from PIL import ImageGrab,ImageStat
            u=ctypes.WinDLL("user32",use_last_error=True)
            u.IsWindow.argtypes=[w.HWND];u.IsWindowVisible.argtypes=[w.HWND]
            u.IsIconic.argtypes=[w.HWND]
            u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
            u.WindowFromPoint.argtypes=[w.POINT];u.WindowFromPoint.restype=w.HWND
            u.GetAncestor.argtypes=[w.HWND,w.UINT];u.GetAncestor.restype=w.HWND
            u.GetSystemMetrics.argtypes=[ctypes.c_int];u.GetSystemMetrics.restype=ctypes.c_int
            hwnd=self.win["hwnd"]
            l,t,r,b=rect
            vl,vt=u.GetSystemMetrics(76),u.GetSystemMetrics(77)
            vr,vb=vl+u.GetSystemMetrics(78),vt+u.GetSystemMetrics(79)
            if not (vl<=l<r<=vr and vt<=t<b<=vb):
                return None,"album_outside_virtual_screen"
            def verify():
                pid=w.DWORD()
                if not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd): return False
                if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=self.win["pid"]: return False
                if not element.is_visible(): return False
                now=element.rectangle()
                if (now.left,now.top,now.right,now.bottom)!=rect: return False
                # Small thumbnail only (at most 100x100). Check every pixel to
                # reject other-window overlays, not merely the center or corners.
                for y in range(t,b):
                    for x in range(l,r):
                        hit=u.WindowFromPoint(w.POINT(x,y))
                        if not hit or u.GetAncestor(hit,2)!=hwnd: return False
                return True
            if not verify(): return None,"album_obscured_or_moved"
            image=ImageGrab.grab(bbox=rect,all_screens=True).convert("RGB")
            if image.size!=(r-l,b-t) or not verify(): return None,"album_obscured_or_moved"
            if max(ImageStat.Stat(image).stddev)<3: return None,"visible_crop_blank"
            return image,"visible_screen_crop"
        except Exception as e:
            return None,"screen_crop_"+type(e).__name__

    def cover(self,element):
        try:
            import io,base64
            from PIL import ImageStat
            if not element.is_visible(): return None,"element_offscreen"
            r=element.rectangle()
            if not (24<=r.width()<=100 and 24<=r.height()<=100): return None,"element_size"
            self.prepare()
            image=None
            source="window_crop"
            if not self.error:
                l,t,rr,b=self.bounds
                if l<=r.left<r.right<=rr and t<=r.top<r.bottom<=b:
                    image=self.image.crop((r.left-l,r.top-t,r.right-l,r.bottom-t))
                    if max(ImageStat.Stat(image).stddev)<3: image=None
            if image is None:
                # Screen hit-testing in a GPU-rendered app can stall the provider.
                # Recovery build deliberately does not use the screen-crop fallback.
                return None,self.error or "window_crop_blank"
            image.thumbnail((72,72))
            out=io.BytesIO();image.save(out,"JPEG",quality=78)
            return base64.b64encode(out.getvalue()).decode("ascii"),source
        except Exception as e: return None,"album_"+type(e).__name__

def setup_dpi():
    if sys.platform!="win32": return
    try:
        import ctypes
        u=ctypes.WinDLL("user32",use_last_error=True)
        u.SetProcessDpiAwarenessContext.argtypes=[ctypes.c_void_p]
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception: pass

_cache=MetadataCache()
_worker=PersistentWorker(Path(__file__))
atexit.register(_worker.close)

def query_queue(capture_art=False,timeout=15):
    if sys.platform!="win32": return {"items":[],"error":"Windows 멜론 전용"}
    try: return _worker.request("queue_art" if capture_art else "queue",timeout=timeout)
    except Exception as e: return {"items":[],"error":str(e)[:300]}

def query_clock():
    if sys.platform!="win32": return {}
    try: return _worker.request("clock",timeout=4)
    except Exception: return {}

def metadata_command(action,value):
    if sys.platform!="win32": raise RuntimeError("Windows 멜론 전용")
    if action not in ("seek","queue_play","queue_page"): raise ValueError("지원하지 않는 명령")
    return _worker.request({"command":action,"value":value})

def close_metadata():
    _worker.close()

def serve():
    for line in sys.stdin:
        ident=None
        try:
            req=json.loads(line);ident=req["id"]
            if req["action"]=="queue": data=_cache.read_queue(capture_art=False)
            elif req["action"]=="queue_art": data=_cache.read_queue(capture_art=True)
            elif req["action"]=="clock": data=_cache.read_clock()
            elif isinstance(req["action"],dict):
                command=req["action"].get("command");value=req["action"].get("value")
                if command=="seek": data=_cache.seek(value)
                elif command=="queue_play": data=_cache.play_item(value)
                elif command=="queue_page": data=_cache.page(value)
                else: raise ValueError("unknown metadata command")
            else: raise ValueError("unknown metadata request")
            response={"id":ident,"ok":True,"result":data}
        except Exception as e:
            response={"id":ident,"ok":False,"error":str(e)[:500]}
        print(json.dumps(response,ensure_ascii=False),flush=True)

if __name__=="__main__":
    if "--serve-worker" in sys.argv:
        setup_dpi()
        serve()
    else:
        print("ECL Melon queue / timeline diagnostic v7",flush=True)
        result=query_queue(capture_art="--art" in sys.argv);result["timeline"]=query_clock()
        # Keep diagnostics compact: no base64 artwork.
        for row in result.get("items",[]): row["has_cover"]=bool(row.pop("cover",None))
        print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)

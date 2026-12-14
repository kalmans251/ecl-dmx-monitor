"""Melon desktop control via Python UI Automation, isolated from the server."""
import argparse
import json
import os
import subprocess
import sys
import time
import atexit
import queue
import threading
from pathlib import Path
from melon_media import desktop_check

ACTIONS=frozenset(("play","pause","next","previous","shuffle_toggle","repeat_toggle"))
ALL_ACTIONS=ACTIONS|{"stop","shuffle_on","shuffle_off","repeat_all","repeat_one","repeat_off","seek"}
NAMES={
    "play":{"재생","play"},
    "pause":{"일시정지","일시 정지","일시중지","일시 중지","pause"},
    "stop":{"정지","stop"},
    "next":{"다음 곡","다음곡","다음 트랙","다음곡 재생","다음 곡 재생","next","next track","next song"},
    "previous":{"이전 곡","이전곡","이전 트랙","이전곡 재생","이전 곡 재생","previous","previous track","previous song"},
}

def desktop_state(info):
    state={"provider":"Melon","backend":"Window title","connected":False,"control_ready":False,"state":"UNKNOWN","capabilities":{},"controls":[]}
    pids={int(p["pid"]) for p in info.get("processes",[]) if p["pid"].isdigit() and p["exe"].casefold()=="melon player.exe"}
    wins=[w for w in info.get("windows",[]) if w["pid"] in pids and w["visible"] and w["title"]]
    state["sessions"]=[f'{w["pid"]}: {w["title"]}' for w in wins]
    if len(wins)!=1:
        state["error"]="멜론의 표시된 메인 창을 하나만 열어주세요."
        return state,None,pids
    win=wins[0]
    title=win["title"]
    song,sep,artist=title.rpartition(" - ")
    state.update(connected=True,title=song if sep else title,artist=artist if sep else "",window_title=title)
    return state,win,pids

def title_fallback(error):
    state,_,_=desktop_state(desktop_check())
    state["error"]=error
    return state

def parse_result(r):
    raw=r.stdout.strip().lstrip("\ufeff")
    try: result=json.loads(raw)
    except (TypeError,ValueError) as e:
        raise RuntimeError(f"exit={r.returncode}; stderr={(r.stderr or '').strip()[-600:] or '(empty)'}; stdout={raw[-300:] or '(empty)'}") from e
    if not isinstance(result,dict): raise RuntimeError("invalid worker response")
    if r.returncode: raise RuntimeError(str(result.get("error") or r.stderr or "worker failed")[:800])
    return result

class PersistentWorker:
    """One serial JSON-lines worker owns all UIA objects; kill on a hard deadline."""
    def __init__(self,script=None):
        self.script=Path(script or __file__).resolve()
        self.lock=threading.Lock()
        self.proc=None
        self.responses=None
        self.serial=0

    def _stop(self):
        p=self.proc
        self.proc=None
        self.responses=None
        if p is not None:
            try:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired): pass
            for stream in (p.stdin,p.stdout):
                try: stream.close()
                except Exception: pass

    def close(self):
        with self.lock: self._stop()

    def _start(self):
        self._stop()
        p=subprocess.Popen([sys.executable,"-u",str(self.script),"--serve-worker"],
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           text=True,encoding="utf-8",errors="replace",bufsize=1,
                           env={**os.environ,"PYTHONIOENCODING":"utf-8"},
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        q=queue.Queue()
        self.proc=p
        self.responses=q
        def reader():
            try:
                for line in p.stdout:
                    q.put(line)
            finally:
                q.put(None)
        threading.Thread(target=reader,daemon=True).start()

    def request(self,action=None,timeout=15):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None: self._start()
            self.serial+=1
            ident=self.serial
            try:
                self.proc.stdin.write(json.dumps({"id":ident,"action":action})+"\n")
                self.proc.stdin.flush()
                line=self.responses.get(timeout=timeout)
                if line is None: raise RuntimeError("Melon worker exited")
                response=json.loads(line)
                if response.get("id")!=ident: raise RuntimeError("Melon worker response mismatch")
                if response.get("ok") is not True: raise RuntimeError(str(response.get("error","Melon worker error")))
                return response["result"]
            except queue.Empty as e:
                self._stop()
                raise RuntimeError(f"UI Automation {timeout:g}초 시간 초과") from e
            except (OSError,ValueError,KeyError):
                self._stop()
                raise RuntimeError("Melon worker communication failed; no command retry")

_worker=PersistentWorker()
atexit.register(_worker.close)

def close_worker():
    _worker.close()

def run_worker(action=None):
    return _worker.request(action)

def clean_name(s):
    return " ".join(str(s or "").split()).casefold()

def matches_action(name,action):
    return clean_name(name) in NAMES[action]

def transport_role(name):
    n=clean_name(name)
    if matches_action(n,"previous"): return "previous"
    if matches_action(n,"next"): return "next"
    if matches_action(n,"pause"): return "pause"
    if matches_action(n,"play"): return "play"
    if n in ("셔플","shuffle","셔플 사용 안함","셔플 사용안함","셔플 사용 중","셔플 사용함","셔플 사용 안함, 변경","셔플 사용함, 변경","shuffle on","shuffle off"):
        return "shuffle_toggle"
    # This is the playlist repeat, not the separate A-B repeat button.
    if n.startswith("반복 ") or n in ("반복","전체 반복","한 곡 반복","한곡 반복","repeat","repeat all","repeat one","repeat off"):
        if not any(x in n for x in ("구간","시작지점","종료지점")): return "repeat_toggle"
    if n in ("볼륨","음량","음소거","volume","mute","unmute","음소거 해제"): return "volume"
    return None

def repeat_state(name):
    n=clean_name(name).replace(" ","")
    if n in ("반복사용안함,변경","반복사용안함","반복끔","repeatoff"): return "off"
    if n in ("전체반복","전체반복,변경","반복전체,변경","반복전체","repeatall","반복전체곡,변경"): return "all"
    if n in ("한곡반복","한곡반복,변경","반복한곡,변경","반복한곡","repeatone"): return "one"
    return None

def shuffle_state(name):
    n=clean_name(name).replace(" ","")
    if n in ("셔플사용안함","셔플사용안함,변경","shuffleoff"): return False
    if n in ("셔플사용중","셔플사용함","셔플사용함,변경","shuffleon"): return True
    return None

def find_transport(rows):
    """Require the unique six-button transport row, with no fixed pixel location."""
    groups=[]
    for middle in rows:
        if middle["role"] not in ("play","pause"): continue
        l,t,r,b=middle["rect"]
        w,h=r-l,b-t
        if min(w,h)<=0: continue
        cy=(t+b)/2
        same=[x for x in rows if abs((x["rect"][1]+x["rect"][3])/2-cy)<=max(4,h*.35)
              and .55*w<=x["rect"][2]-x["rect"][0]<=1.8*w
              and .55*h<=x["rect"][3]-x["rect"][1]<=1.8*h]
        same.sort(key=lambda x:x["rect"][0])
        expected=["shuffle_toggle","previous",middle["role"],"next","repeat_toggle","volume"]
        for i in range(len(same)-5):
            group=same[i:i+6]
            if [x["role"] for x in group]!=expected or group[2] is not middle: continue
            gaps=[(y["rect"][0]+y["rect"][2]-x["rect"][0]-x["rect"][2])/2 for x,y in zip(group,group[1:])]
            if any(g<.7*w or g>2.5*w for g in gaps): continue
            groups.append({x["role"]:x for x in group})
    return groups[0] if len(groups)==1 else {}

class TransportCache:
    def __init__(self):
        self.win=None
        self.pids=set()
        self.root=None
        self.parent=None
        self.nodes=[]
        self.last_discovery=0.
        self.last_scan=0.

    def clear(self):
        self.win=None
        self.pids=set()
        self.root=None
        self.parent=None
        self.nodes=[]
        self.last_scan=0.

    def fast_window(self):
        if not self.win: return None
        import ctypes
        from ctypes import wintypes as w
        user=ctypes.WinDLL("user32",use_last_error=True)
        user.IsWindow.argtypes=[w.HWND]
        user.IsWindowVisible.argtypes=[w.HWND]
        user.IsIconic.argtypes=[w.HWND]
        user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
        user.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
        hwnd=self.win["hwnd"]
        pid=w.DWORD()
        if not user.IsWindow(hwnd) or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd): return None
        if not user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=self.win["pid"]: return None
        title=ctypes.create_unicode_buffer(512)
        user.GetWindowTextW(hwnd,title,len(title))
        if not title.value: return None
        return {**self.win,"title":title.value}

    def window(self):
        win=self.fast_window()
        now=time.monotonic()
        if win is not None and now-self.last_discovery<15:
            state,_,_=desktop_state({"processes":[{"exe":"Melon Player.exe","pid":str(p)} for p in self.pids],"windows":[win]})
            return state,win
        state,win,pids=desktop_state(desktop_check())
        self.last_discovery=now
        if not win or not self.win or (win["hwnd"],win["pid"])!=(self.win["hwnd"],self.win["pid"]):
            self.clear()
        self.win=win
        self.pids=pids
        return state,win

    def scan(self,nodes):
        rows=[]
        for node in nodes:
            try:
                el=node.element_info
                if el.control_type!="Button" or el.process_id not in self.pids: continue
                name=str(el.name or "")
                role=transport_role(name)
                if not role: continue
                rect=node.rectangle()
                if not node.is_visible() or rect.width()<=0 or rect.height()<=0: continue
                try: invoke=bool(node.iface_invoke)
                except Exception: invoke=False
                rows.append({"name":name,"role":role,"rect":[rect.left,rect.top,rect.right,rect.bottom],"enabled":bool(node.is_enabled()),"invoke":invoke,"node":node})
            except Exception: continue
        return rows

    def remember(self,group):
        self.nodes=[row["node"] for row in group.values()]
        self.parent=None
        # The previously verified transport's parent provides a small search scope
        # if play/pause is replaced by Chromium rather than renamed in place.
        try:
            middle=group.get("play") or group.get("pause")
            p=middle["node"].parent()
            if p.element_info.process_id in self.pids:
                self.parent=p
        except Exception: pass

    def transport(self,win,action):
        if self.nodes:
            rows=self.scan(self.nodes)
            group=find_transport(rows)
            if group: return group,rows,"cached"
        if self.parent is not None:
            try:
                rows=self.scan(self.parent.descendants(control_type="Button"))
                group=find_transport(rows)
                if group:
                    self.remember(group)
                    return group,rows,"parent"
            except Exception: pass
        # Failed discovery should not block every subsequent poll.
        if not action and time.monotonic()-self.last_scan<3:
            return {},[],"retry_wait"
        self.last_scan=time.monotonic()
        self.nodes=[]
        self.parent=None
        from pywinauto import Desktop
        self.root=Desktop(backend="uia").window(handle=win["hwnd"]).wrapper_object()
        if self.root.element_info.process_id!=win["pid"]: raise RuntimeError("대상 창 프로세스 불일치")
        rows=self.scan(self.root.descendants(control_type="Button"))
        group=find_transport(rows)
        if not group:
            rows=self.scan(self.root.descendants())
            group=find_transport(rows)
        if group: self.remember(group)
        return group,rows,"discovery"

    def inspect(self,action=None,expected=None):
        started=time.monotonic()
        state,win=self.window()
        if win is None:
            if action: raise RuntimeError(state["error"])
            return state
        try:
            if expected is not None:
                from melon_sleep_state import identity_of
                if identity_of(self,state)!=expected:raise RuntimeError("멜론 창/곡 변경 · 명령 취소")
            state["backend"]="Melon transport UIA · persistent"
            group,rows,source=self.transport(win,action)
            state["cache_source"]=source
            state["controls"]=[{k:v for k,v in row.items() if k!="node"} for row in (group.values() if group else rows[:50])]
            state["capabilities"]={k:k in group and group[k]["enabled"] and group[k]["invoke"] for k in ACTIONS}
            state["control_ready"]=bool(group) and (state["capabilities"]["play"] or state["capabilities"]["pause"])
            state["transport_found"]=bool(group)
            if group:
                state["state"]="PLAYING" if "pause" in group else "PAUSED"
                state["state_source"]="transport button (inferred)"
                state["shuffle"]=shuffle_state(group["shuffle_toggle"]["name"])
                state["repeat"]=repeat_state(group["repeat_toggle"]["name"])
            else:
                state["error"]="멜론 창 인식 성공 · 고유 재생 버튼 그룹 미확인"
            state["lookup_ms"]=round((time.monotonic()-started)*1000)
            if not action: return state
            if action in ("play","pause") and group and state["state"]==("PLAYING" if action=="play" else "PAUSED"):
                return {"accepted":True,"message":"버튼 표시상 이미 요청한 상태입니다.","elapsed_ms":round((time.monotonic()-started)*1000),"cache_source":source}
            if not state["capabilities"].get(action): raise RuntimeError("멜론 재생 그룹의 활성 버튼을 확인하지 못했습니다.")
            row=group[action];target=row["node"];el=target.element_info
            if self.fast_window() is None or el.process_id not in self.pids or el.control_type!="Button" or not target.is_enabled() or not target.is_visible() or transport_role(el.name)!=action:
                raise RuntimeError("재생 버튼 상태 변경")
            if expected is not None:
                current=self.fast_window()
                if current is None or current["title"]!=expected["title"] or current["pid"]!=expected["pid"] or current["hwnd"]!=expected["hwnd"]:
                    raise RuntimeError("멜론 창/곡 변경 · 명령 취소")
            # Never retry an Invoke whose outcome is ambiguous without
            # independently re-reading the target state first.
            target.iface_invoke.Invoke()
            return {"accepted":True,"message":"멜론 재생 버튼 호출 완료 · 실제 상태 확인 필요","action":action,"button":row["name"],"elapsed_ms":round((time.monotonic()-started)*1000),"cache_source":source}
        except Exception as e:
            self.nodes=[]
            self.parent=None
            if action: raise
            state["error"]=f"{type(e).__name__}: {e}"[:800]
            return state

_cache=TransportCache()

def inspect_uia(action=None):
    return _cache.inspect(action)

def serve_worker():
    for line in sys.stdin:
        ident=None
        try:
            req=json.loads(line)
            ident=req["id"]
            action=req.get("action")
            if action is not None and action not in ACTIONS: raise ValueError("지원하지 않는 명령")
            response={"id":ident,"ok":True,"result":inspect_uia(action)}
        except Exception as e:
            response={"id":ident,"ok":False,"error":f"{type(e).__name__}: {e}"[:800]}
        print(json.dumps(response,ensure_ascii=False),flush=True)
    return 0

def query(configured="",action=None,value=None):
    if sys.platform!="win32": raise RuntimeError("Windows 10/11 전용")
    if action and action not in ACTIONS: raise RuntimeError("현재 UI Automation에서 지원하지 않는 명령")
    try: return run_worker(action)
    except (subprocess.TimeoutExpired,ValueError,OSError,RuntimeError) as e:
        error=("UI Automation 15초 응답 시간 초과" if isinstance(e,subprocess.TimeoutExpired) else "UI Automation 오류: "+str(e))[:800]
        if action: raise RuntimeError(error+" · 실제 상태 확인 후 다시 요청") from e
        return title_fallback(error)

def main():
    p=argparse.ArgumentParser(description="Melon UI Automation read-only diagnostic")
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--serve-worker",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--action",choices=sorted(ACTIONS),help=argparse.SUPPRESS)
    p.add_argument("--test-action",choices=sorted(ACTIONS),help="Send one explicit transport command and read status again")
    p.add_argument("--legacy-check",action="store_true",help="Read-only previous PowerShell diagnostic, including stderr")
    args=p.parse_args()
    if args.serve_worker: return serve_worker()
    if args.worker:
        try: print(json.dumps(inspect_uia(args.action),ensure_ascii=False),flush=True); return 0
        except Exception as e: print(json.dumps({"error":f"{type(e).__name__}: {e}"},ensure_ascii=False),flush=True); return 1
    if args.action: p.error("diagnostic is read-only")
    print("ECL Melon desktop transport v8",flush=True)
    if args.test_action:
        try:
            print(json.dumps({"command":query(action=args.test_action)},ensure_ascii=False,indent=2),flush=True)
            time.sleep(.5)
            print(json.dumps({"after":query()},ensure_ascii=False,indent=2),flush=True)
            return 0
        except Exception as e:
            print(json.dumps({"error":str(e)},ensure_ascii=False),flush=True)
            return 1
    if args.legacy_check:
        try:
            r=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-File",str(Path(__file__).with_name("melon_uia.ps1")),"-Action","status"],capture_output=True,encoding="utf-8",errors="replace",timeout=8)
            print(json.dumps({"exit":r.returncode,"stdout":r.stdout,"stderr":r.stderr},ensure_ascii=False,indent=2),flush=True)
        except Exception as e: print(str(e),flush=True)
        return 0
    print("Reading Melon window / Python UI Automation...",flush=True)
    try: print(json.dumps(query(),ensure_ascii=False,indent=2),flush=True)
    except Exception as e: print(json.dumps({"error":str(e)},ensure_ascii=False),flush=True)
    return 0
if __name__=="__main__": sys.exit(main())

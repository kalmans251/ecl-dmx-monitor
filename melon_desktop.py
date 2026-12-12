"""Melon desktop control via Python UI Automation, isolated from the server."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from melon_media import desktop_check

ACTIONS=frozenset(("play","pause","stop","next","previous"))
ALL_ACTIONS=ACTIONS|{"shuffle_on","shuffle_off","repeat_all","repeat_one","repeat_off","seek"}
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

def run_worker(action=None):
    cmd=[sys.executable,"-u",str(Path(__file__).resolve()),"--worker"]
    if action: cmd+=["--action",action]
    r=subprocess.run(cmd,capture_output=True,encoding="utf-8",errors="replace",timeout=10,
                     env={**os.environ,"PYTHONIOENCODING":"utf-8"},creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return parse_result(r)

def clean_name(s):
    return " ".join(str(s or "").split()).casefold()

def matches_action(name,action):
    return clean_name(name) in NAMES[action]

def inspect_uia(action=None):
    state,win,pids=desktop_state(desktop_check())
    if win is None:
        if action: raise RuntimeError(state["error"])
        return state
    try:
        from pywinauto import Desktop
        root=Desktop(backend="uia").window(handle=win["hwnd"]).wrapper_object()
        if root.element_info.process_id!=win["pid"]: raise RuntimeError("대상 창 프로세스 불일치")
        state["backend"]="Python UI Automation"
        matches={k:[] for k in ACTIONS}
        dump=[]
        # Chromium/Electron accessibility may be hosted by a renderer process.
        # Restrict every element to the selected window subtree and Melon Player.exe PIDs.
        from pywinauto import uia_defines
        # Inspect the raw tree as well as the normal control tree: custom web
        # controls need not advertise the Button control type.
        uia=uia_defines.IUIA()
        state["root"]={"name":str(root.element_info.name or ""),"class":str(root.element_info.class_name or "")}
        nodes=root.descendants()
        state["descendant_count"]=len(nodes)
        state["tree_view"]="control"
        if not nodes:
            try:
                raw=uia.iuia.RawViewWalker
                children=[]
                queue=[root.element_info.element]
                while queue and len(children)<200:
                    parent=queue.pop(0)
                    child=raw.GetFirstChildElement(parent)
                    while child and len(children)<200:
                        from pywinauto.uia_element_info import UIAElementInfo
                        from pywinauto.controls.uiawrapper import UIAWrapper
                        children.append(UIAWrapper(UIAElementInfo(child)))
                        queue.append(child)
                        child=raw.GetNextSiblingElement(child)
                nodes=children
                state["tree_view"]="raw"
                state["descendant_count"]=len(nodes)
            except Exception as e: state["raw_tree_error"]=str(e)[:300]
        for node in nodes[:350]:
            try:
                el=node.element_info
                name=str(el.name or "")
                enabled=bool(node.is_enabled())
                visible=bool(node.is_visible())
                pid=el.process_id
                try:
                    _=node.iface_invoke
                    invoke=True
                except Exception:
                    invoke=False
                try: help_text=str(el.element.CurrentHelpText or "")
                except Exception: help_text=""
                if len(dump)<200:
                    dump.append({"name":name,"type":str(el.control_type or ""),"class":str(el.class_name or ""),"id":str(el.automation_id or ""),"help":help_text,"pid":pid,"enabled":enabled,"offscreen":not visible,"invoke":invoke})
                if pid not in pids or not enabled or not visible or not invoke or el.control_type not in ("Button","Custom"): continue
                for k in ACTIONS:
                    if matches_action(name,k): matches[k].append(node)
            except Exception:
                continue
        state["controls"]=dump
        state["candidate_capabilities"]={k:len(v)==1 for k,v in matches.items()}
        # Chart rows may expose "재생"; no confirmed transport scope yet.
        # Keep control disabled until the actual footer controls are identified.
        state["capabilities"]={k:False for k in ACTIONS}
        state["control_ready"]=state["capabilities"]["play"] or state["capabilities"]["pause"]
        # Only an unambiguous single named button is evidence; not proof of playback.
        if len(matches["pause"])==1 and not matches["play"]:
            state.update(state="PLAYING",state_source="pause button (inferred)")
        elif len(matches["play"])==1 and not matches["pause"]:
            state.update(state="PAUSED",state_source="play button (inferred)")
        if not state["control_ready"]:
            state["error"]="멜론 창 인식 성공 · 하단 재생 제어 식별 필요 (melon_transport_scan.py)"
        if not action: return state
        if not state["capabilities"].get(action): raise RuntimeError("해당 명령의 활성 접근성 버튼이 유일하지 않습니다.")
        target=matches[action][0]
        el=target.element_info
        if el.process_id not in pids or el.control_type not in ("Button","Custom") or not target.is_enabled() or not target.is_visible() or not matches_action(el.name,action):
            raise RuntimeError("버튼 상태 변경")
        target.iface_invoke.Invoke()
        return {"accepted":True,"message":"멜론 접근성 버튼 호출 완료 · 실제 상태 확인 필요"}
    except Exception as e:
        if action: raise
        state["error"]=f"{type(e).__name__}: {e}"[:800]
        return state

def query(configured="",action=None,value=None):
    if sys.platform!="win32": raise RuntimeError("Windows 10/11 전용")
    if action and action not in ACTIONS: raise RuntimeError("현재 UI Automation에서 지원하지 않는 명령")
    try: return run_worker(action)
    except (subprocess.TimeoutExpired,ValueError,OSError,RuntimeError) as e:
        error=("UI Automation 10초 응답 시간 초과" if isinstance(e,subprocess.TimeoutExpired) else "UI Automation 오류: "+str(e))[:800]
        if action: raise RuntimeError(error+" · 실제 상태 확인 후 다시 요청") from e
        return title_fallback(error)

def main():
    p=argparse.ArgumentParser(description="Melon UI Automation read-only diagnostic")
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--action",choices=sorted(ACTIONS),help=argparse.SUPPRESS)
    p.add_argument("--legacy-check",action="store_true",help="Read-only previous PowerShell diagnostic, including stderr")
    args=p.parse_args()
    if args.worker:
        try: print(json.dumps(inspect_uia(args.action),ensure_ascii=False),flush=True); return 0
        except Exception as e: print(json.dumps({"error":f"{type(e).__name__}: {e}"},ensure_ascii=False),flush=True); return 1
    if args.action: p.error("diagnostic is read-only")
    print("ECL Melon desktop diagnostic v5",flush=True)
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

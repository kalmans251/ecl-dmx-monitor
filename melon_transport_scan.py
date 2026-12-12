"""Read-only compact scan of Melon's transport candidates, including the footer.

No clicks, media messages, account data dump, or coordinate-based control.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from melon_desktop import desktop_state, parse_result
from melon_media import desktop_check

MEDIA=re.compile(r"재생|일시\s*(?:정지|중지)|정지|다음|이전|반복|셔플|랜덤|무작위|순서|볼륨|음량|음소거|play|pause|stop|next|prev|repeat|shuffle|volume|mute|seek",re.I)
PRIVACY=re.compile(r"프로필|로그인|로그아웃|계정|회원|profile|account|password|login",re.I)
KINDS={"Button","Custom","Hyperlink","Slider","CheckBox","RadioButton","MenuItem"}

def relative(rect,base):
    return [int(rect.left-base.left),int(rect.top-base.top),int(rect.right-base.left),int(rect.bottom-base.top)]

def scan():
    state,win,pids=desktop_state(desktop_check())
    if not win: return state
    from pywinauto import Desktop
    root=Desktop(backend="uia").window(handle=win["hwnd"]).wrapper_object()
    if root.element_info.process_id!=win["pid"]: raise RuntimeError("Window process changed")
    base=root.rectangle()
    height=base.height()
    width=base.width()
    if min(height,width)<=0: raise RuntimeError("Open or restore Melon window first")
    nodes=root.descendants()
    # Query filtered types if the first call only initializes Chromium UIA.
    if not nodes:
        nodes=root.descendants()
    total=len(nodes)
    candidates=[]
    footer=[]
    counts={}
    for node in nodes:
        try:
            el=node.element_info
            kind=el.control_type
            if kind not in KINDS or el.process_id not in pids: continue
            name=str(el.name or "").strip()
            if PRIVACY.search(name): continue
            ident=str(el.automation_id or "")
            if PRIVACY.search(ident): ident=""
            rect=node.rectangle()
            visible=bool(node.is_visible()) and rect.width()>0 and rect.height()>0
            if not visible: continue
            bottom=rect.top>=base.top+height*.72 and rect.bottom<=base.bottom+5
            named=bool(MEDIA.search(name) or MEDIA.search(ident))
            if not bottom and not named: continue
            counts[kind]=counts.get(kind,0)+1
            # Prioritize the footer and non-generic transport labels; omit chart row noise.
            try: invoke=bool(node.iface_invoke)
            except Exception: invoke=False
            try:
                help_text=str(el.element.CurrentHelpText or "")
                if PRIVACY.search(help_text): help_text=""
            except Exception: help_text=""
            row={"name":name[:140],"type":kind,"id":ident[:100],"help":help_text[:140],"rect":relative(rect,base),"enabled":bool(node.is_enabled()),"invoke":invoke}
            if bottom:
                if len(footer)<50: footer.append(row)
            elif named and len(candidates)<35:
                candidates.append(row)
        except Exception:
            continue
    return {"connected":True,"window":state.get("window_title"),"size":[width,height],"descendant_count":total,
            "footer_controls":footer,"other_media_candidates":candidates,"candidate_counts":counts,
            "note":"Read only. Footer position is diagnostic evidence, not a click coordinate."}

def main():
    if "--worker" in sys.argv:
        try:
            print(json.dumps(scan(),ensure_ascii=False),flush=True)
            return 0
        except Exception as e:
            print(json.dumps({"error":f"{type(e).__name__}: {e}"},ensure_ascii=False),flush=True)
            return 1
    print("ECL Melon transport scan v6 (read only)",flush=True)
    try:
        r=subprocess.run([sys.executable,"-u",str(Path(__file__).resolve()),"--worker"],
                         capture_output=True,encoding="utf-8",errors="replace",timeout=25,
                         env={**os.environ,"PYTHONIOENCODING":"utf-8"},creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        data=parse_result(r)
        print(json.dumps(data,ensure_ascii=False,indent=2),flush=True)
        return 0
    except Exception as e:
        print(json.dumps({"error":str(e)},ensure_ascii=False,indent=2),flush=True)
        return 1

if __name__=="__main__": sys.exit(main())

"""Read Melon window titles and invoke uniquely identified Windows UIA buttons."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from melon_media import desktop_check

ACTIONS=frozenset(("play","pause","stop","next","previous"))
ALL_ACTIONS=ACTIONS|{"shuffle_on","shuffle_off","repeat_all","repeat_one","repeat_off","seek"}

def title_fallback(error):
    state={"provider":"Melon","backend":"Window title","connected":False,"state":"UNKNOWN","capabilities":{},"controls":[],"error":error}
    info=desktop_check()
    pids={int(p["pid"]) for p in info.get("processes",[]) if p["pid"].isdigit() and p["exe"].casefold()=="melon player.exe"}
    wins=[w for w in info.get("windows",[]) if w["pid"] in pids and w["visible"] and w["title"]]
    state["sessions"]=[f'{w["pid"]}: {w["title"]}' for w in wins]
    if len(wins)==1:
        title=wins[0]["title"]
        song,sep,artist=title.rpartition(" - ")
        state.update(connected=True,title=song if sep else title,artist=artist if sep else "",window_title=title)
    return state

def query(configured="",action=None,value=None):
    if sys.platform!="win32": raise RuntimeError("Windows 10/11 전용")
    if action and action not in ACTIONS: raise RuntimeError("현재 UI Automation에서 지원하지 않는 명령")
    cmd=["powershell.exe","-NoProfile","-NonInteractive","-File",str(Path(__file__).with_name("melon_uia.ps1")),"-Action",action or "status"]
    try:
        r=subprocess.run(cmd,capture_output=True,encoding="utf-8",errors="replace",timeout=8,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        result=json.loads(r.stdout.strip())
        if r.returncode or not isinstance(result,dict): raise RuntimeError(str(result.get("error","UI Automation 실패")) if isinstance(result,dict) else "UI Automation 실패")
        return result
    except (subprocess.TimeoutExpired,ValueError,OSError,RuntimeError) as e:
        error=("UI Automation 8초 응답 시간 초과" if isinstance(e,subprocess.TimeoutExpired) else "UI Automation 오류: "+str(e))[:250]
        if action: raise RuntimeError(error+" · 실제 상태 확인 후 다시 요청") from e
        return title_fallback(error)

def main():
    p=argparse.ArgumentParser(description="Melon UI Automation read-only diagnostic")
    p.parse_args()
    print("ECL Melon desktop diagnostic v3",flush=True)
    print("Reading Melon window / accessibility buttons...",flush=True)
    try:
        print(json.dumps(query(),ensure_ascii=False,indent=2),flush=True)
    except Exception as e: print(json.dumps({"error":str(e)},ensure_ascii=False),flush=True)
if __name__=="__main__": main()

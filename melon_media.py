"""Melon desktop playback via Windows GSMTC, not a music streaming API."""
import asyncio
import argparse
import json
import sys
import os
import subprocess
import csv
from pathlib import Path

CAPS={
    "play":"is_play_enabled","pause":"is_pause_enabled","stop":"is_stop_enabled",
    "next":"is_next_enabled","previous":"is_previous_enabled",
    "shuffle_on":"is_shuffle_enabled","shuffle_off":"is_shuffle_enabled",
    "repeat_all":"is_repeat_enabled","repeat_one":"is_repeat_enabled","repeat_off":"is_repeat_enabled",
    "seek":"is_playback_position_enabled",
}
METHODS={"play":"try_play_async","pause":"try_pause_async","stop":"try_stop_async","next":"try_skip_next_async","previous":"try_skip_previous_async"}
ACTIONS=frozenset(CAPS)

def select_session(sessions, configured=""):
    """Never fall back to current session or generic Chrome/other audio."""
    target=configured.strip().casefold()
    matches=[s for s in sessions if (str(s.source_app_user_model_id).casefold()==target if target else "melon" in str(s.source_app_user_model_id).casefold())]
    if len(matches)!=1: return None,len(matches)
    return matches[0],1

def enum_name(value):
    return str(getattr(value,"name",value)).upper().split(".")[-1] if value is not None else ""

def snapshot(info):
    controls=getattr(info,"controls",None)
    shuffle=getattr(info,"is_shuffle_active",None)
    repeat={"NONE":"off","TRACK":"one","LIST":"all"}.get(enum_name(getattr(info,"auto_repeat_mode",None)))
    return {"state":enum_name(getattr(info,"playback_status",None)) or "UNKNOWN",
            "shuffle":shuffle if isinstance(shuffle,bool) else None,"repeat":repeat,
            "capabilities":{k:bool(getattr(controls,v,False)) for k,v in CAPS.items()}}

async def manager():
    if sys.platform!="win32": raise RuntimeError("Windows 10/11 전용 미디어 제어입니다.")
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
    return await asyncio.wait_for(GlobalSystemMediaTransportControlsSessionManager.request_async(),3)

async def status_of(session):
    info=session.get_playback_info()
    state=snapshot(info)
    timeline=session.get_timeline_properties()
    start=timeline.start_time.total_seconds()
    state.update(app=str(session.source_app_user_model_id),connected=True,
                 position=max(0.,timeline.position.total_seconds()-start),
                 duration=max(0.,timeline.end_time.total_seconds()-start))
    try:
        props=await asyncio.wait_for(session.try_get_media_properties_async(),2)
        state.update(title=props.title or "",artist=props.artist or "",album=props.album_title or "")
    except Exception:
        state["metadata_warning"]="곡 정보 조회 실패"
    return state

async def query(configured="",action=None,value=None,manager_factory=manager):
    mgr=await manager_factory()
    sessions=list(mgr.get_sessions())
    ids=[str(s.source_app_user_model_id)[:250] for s in sessions][:30]
    session,count=select_session(sessions,configured)
    base={"provider":"Melon","sessions":ids,"match_count":count,"connected":False,"capabilities":{}}
    if session is None:
        base["error"]="멜론 세션이 여러 개입니다. 다른 멜론 창을 닫으세요." if count>1 else "멜론 미디어 세션 없음: PC 플레이어에서 곡을 먼저 재생하세요."
        if action: raise RuntimeError(base["error"])
        return base
    if action is None:
        return {**base,**await status_of(session)}
    if action not in ACTIONS: raise ValueError("지원하지 않는 음악 명령")
    before=snapshot(session.get_playback_info())
    if not before["capabilities"][action]: raise RuntimeError("멜론이 이 제어 명령을 지원하지 않습니다.")
    if action=="play" and before["state"]=="PLAYING" or action=="pause" and before["state"]=="PAUSED":
        return {"accepted":True,"message":"이미 요청한 재생 상태입니다.","state":await status_of(session)}
    if action in METHODS:
        operation=getattr(session,METHODS[action])()
    elif action.startswith("shuffle_"):
        operation=session.try_change_shuffle_active_async(action=="shuffle_on")
    elif action.startswith("repeat_"):
        from winrt.windows.media import MediaPlaybackAutoRepeatMode as Mode
        operation=session.try_change_auto_repeat_mode_async({"repeat_all":Mode.LIST,"repeat_one":Mode.TRACK,"repeat_off":Mode.NONE}[action])
    elif action=="seek":
        if type(value) not in (int,float) or not 0<=value<=86400: raise ValueError("재생 위치 범위 오류")
        timeline=session.get_timeline_properties()
        start=timeline.start_time.total_seconds()
        if value>timeline.end_time.total_seconds()-start: raise ValueError("곡 길이 초과")
        operation=session.try_change_playback_position_async(round((start+value)*10000000))
    try: accepted=await asyncio.wait_for(operation,3)
    except TimeoutError as e: raise RuntimeError("멜론 명령 응답 시간 초과: 실제 상태를 확인하세요. 자동 재시도하지 않습니다.") from e
    if not accepted: raise RuntimeError("멜론에서 명령을 거부했습니다.")
    # API acceptance is distinct from the actual subsequent playback state.
    return {"accepted":True,"message":"멜론 명령 수락 · 실제 재생 상태는 모니터링에서 확인"}

def isolated_query(configured="",action=None,value=None):
    """Hard wall-clock deadline even if native WinRT blocks before an await."""
    cmd=[sys.executable,"-u",str(Path(__file__).resolve()),"--worker","--session-id",configured]
    if action:
        cmd+=["--action",action]
        if value is not None: cmd+=["--value",str(value)]
    env={**os.environ,"PYTHONIOENCODING":"utf-8"}
    try:
        r=subprocess.run(cmd,capture_output=True,encoding="utf-8",errors="replace",env=env,timeout=9,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("Windows 미디어 조회/명령 9초 시간 초과. 실제 재생 상태 확인 후 다시 시도하세요.") from e
    try: result=json.loads(r.stdout)
    except (ValueError,TypeError) as e:
        raise RuntimeError("미디어 진단 프로세스 오류: "+(r.stderr or r.stdout or "출력 없음")[-250:]) from e
    if r.returncode or not isinstance(result,dict):
        raise RuntimeError(str(result.get("error","미디어 진단 실패")) if isinstance(result,dict) else "미디어 진단 실패")
    return result

def desktop_check():
    if sys.platform!="win32": return {"error":"Windows 전용"}
    result={"processes":[],"windows":[]}
    try:
        r=subprocess.run(["tasklist","/FO","CSV","/NH"],capture_output=True,text=True,errors="replace",timeout=4,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if r.returncode: raise RuntimeError("tasklist 실패")
        result["processes"]=[{"exe":row[0],"pid":row[1]} for row in csv.reader(r.stdout.splitlines()) if len(row)>1 and "melon" in row[0].casefold()]
    except Exception as e: result["process_error"]=str(e)
    try:
        import ctypes
        from ctypes import wintypes as w
        user=ctypes.WinDLL("user32",use_last_error=True)
        callback=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
        user.EnumWindows.argtypes=[callback,w.LPARAM]
        user.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
        user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
        user.IsWindowVisible.argtypes=[w.HWND]
        pids={int(p["pid"]) for p in result["processes"] if p["pid"].isdigit()}
        @callback
        def visit(hwnd,_):
            pid=w.DWORD()
            user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            title=ctypes.create_unicode_buffer(512)
            user.GetWindowTextW(hwnd,title,len(title))
            if pid.value in pids or "melon" in title.value.casefold() or "멜론" in title.value:
                result["windows"].append({"pid":pid.value,"hwnd":int(hwnd),"title":title.value,"visible":bool(user.IsWindowVisible(hwnd))})
            return True
        user.EnumWindows(visit,0)
    except Exception as e: result["window_error"]=str(e)
    return result

def main():
    p=argparse.ArgumentParser(description="Melon read-only diagnostic")
    p.add_argument("--session-id",default="")
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--action",choices=sorted(ACTIONS),help=argparse.SUPPRESS)
    p.add_argument("--value",type=float,help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.worker:
        try:
            result=asyncio.run(query(args.session_id,args.action,args.value))
            print(json.dumps(result,ensure_ascii=False),flush=True)
            return 0
        except Exception as e:
            print(json.dumps({"connected":False,"error":f"{type(e).__name__}: {e}"},ensure_ascii=False),flush=True)
            return 1
    if args.action: p.error("diagnostic is read-only")
    print("ECL Melon diagnostic v2",flush=True)
    print("[1/2] Melon process / window check",flush=True)
    print(json.dumps(desktop_check(),ensure_ascii=False,indent=2),flush=True)
    print("[2/2] Windows GSMTC session check (max 9 seconds)",flush=True)
    try:
        result=isolated_query(args.session_id)
        print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
        return 0 if result.get("connected") else 1
    except Exception as e:
        print(json.dumps({"connected":False,"error":str(e)},ensure_ascii=False,indent=2),flush=True)
        return 1
if __name__=="__main__": sys.exit(main())

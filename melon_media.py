"""Melon desktop playback via Windows GSMTC, not a music streaming API."""
import asyncio
import argparse
import json
import sys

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

def main():
    p=argparse.ArgumentParser(description="Read-only Melon GSMTC diagnostic")
    p.add_argument("--session-id",default="")
    args=p.parse_args()
    try:
        result=asyncio.run(query(args.session_id))
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if result.get("connected") else 1
    except Exception as e:
        print(json.dumps({"connected":False,"error":str(e)},ensure_ascii=False,indent=2))
        return 1
if __name__=="__main__": sys.exit(main())

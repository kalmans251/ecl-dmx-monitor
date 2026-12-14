"""Daily operating window in the server's local wall-clock time."""
from datetime import datetime,timedelta
import json
import os
from pathlib import Path
import re
import tempfile

DEFAULT_SCHEDULE={"schedule_enabled":False,"schedule_start":"19:00","schedule_end":"01:00"}

def minutes(value):
    if not isinstance(value,str) or re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",value) is None:
        raise ValueError("운용 시간은 HH:MM (24시간제) 형식이어야 합니다.")
    h,m=map(int,value.split(":"))
    return h*60+m

def validate(settings):
    if type(settings["schedule_enabled"]) is not bool:raise ValueError("시간 예약 설정 오류")
    a=minutes(settings["schedule_start"]);b=minutes(settings["schedule_end"])
    if a==b:raise ValueError("시작과 종료 시간은 달라야 합니다. 24시간 운용은 예약 OFF로 설정하세요.")

def window(settings,wall=None):
    wall=datetime.now() if wall is None else wall
    start=minutes(settings["schedule_start"]);end=minutes(settings["schedule_end"])
    current=wall.hour*60+wall.minute
    enabled=settings["schedule_enabled"]
    allowed=not enabled or (start<=current<end if start<end else current>=start or current<end)
    nxt=None
    if enabled:
        minute=end if allowed else start
        nxt=wall.replace(hour=minute//60,minute=minute%60,second=0,microsecond=0)
        if nxt<=wall:nxt+=timedelta(days=1)
    return {"schedule_allowed":allowed,"schedule_now":wall.strftime("%Y-%m-%d %H:%M:%S"),
            "schedule_next":nxt.strftime("%Y-%m-%d %H:%M") if nxt else None,
            "schedule_next_action":("종료" if allowed else "시작") if enabled else None,
            "schedule_overnight":start>end}

def load(path):
    path=Path(path)
    if not path.exists():return {}
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or set(data)!=set(DEFAULT_SCHEDULE):
        raise ValueError("운용 시간 저장 파일 형식 오류: "+str(path))
    validate(data)
    return data

def save(path,settings):
    """Write only schedule settings; no credentials or other config mutations."""
    path=Path(path)
    data={k:settings[k] for k in DEFAULT_SCHEDULE}
    validate(data)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=path.name+".",suffix=".tmp",delete=False) as stream:
            tmp=Path(stream.name)
            json.dump(data,stream,ensure_ascii=False,indent=2);stream.write("\n");stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None and tmp.exists():tmp.unlink()

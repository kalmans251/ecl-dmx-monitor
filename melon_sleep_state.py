"""Local durable pause ownership. No playback commands or credentials."""
import json
import os
from pathlib import Path
import tempfile

STAGES=("pause_pending","paused","play_pending")
IDENTITY_KEYS={"pid","hwnd","title","process_start"}

class PauseJournal:
    def __init__(self,path):
        self.path=Path(path)

    def read(self):
        try:data=json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:return None
        if (not isinstance(data,dict) or data.get("version")!=1 or
            data.get("stage") not in STAGES or not isinstance(data.get("identity"),dict) or
            set(data["identity"])!=IDENTITY_KEYS):
            raise RuntimeError("멜론 상태 저장 파일 오류 · 수동 확인 필요")
        return data

    def write(self,stage,identity):
        if stage not in STAGES or set(identity)!=IDENTITY_KEYS:raise ValueError("멜론 상태 형식 오류")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=self.path.parent,
                 prefix=self.path.name+".",suffix=".tmp",delete=False) as stream:
                tmp=Path(stream.name)
                json.dump({"version":1,"stage":stage,"identity":identity},stream,ensure_ascii=False)
                stream.flush();os.fsync(stream.fileno())
            os.replace(tmp,self.path)
        finally:
            if tmp is not None and tmp.exists():tmp.unlink()

    def clear(self):
        try:self.path.unlink()
        except FileNotFoundError:pass

def process_start(pid):
    """Prevent reusing a recycled PID/window handle after a reboot."""
    import ctypes
    from ctypes import wintypes as w
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
    k.GetProcessTimes.argtypes=[w.HANDLE]+[ctypes.POINTER(w.FILETIME)]*4
    k.GetProcessTimes.restype=w.BOOL
    k.CloseHandle.argtypes=[w.HANDLE]
    handle=k.OpenProcess(0x1000,False,pid)
    if not handle:raise RuntimeError("멜론 프로세스 식별 실패")
    try:
        times=[w.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(handle,*[ctypes.byref(t) for t in times]):
            raise RuntimeError("멜론 프로세스 시작 시각 확인 실패")
        return (times[0].dwHighDateTime<<32)|times[0].dwLowDateTime
    finally:k.CloseHandle(handle)

def identity_of(cache,state):
    if not cache.win or not state.get("window_title"):raise RuntimeError("멜론 창 식별 실패")
    pid=cache.win["pid"]
    return {"pid":pid,"hwnd":cache.win["hwnd"],"title":state["window_title"],"process_start":process_start(pid)}

def same_window(a,b):
    return all(a[k]==b[k] for k in ("pid","hwnd","process_start"))

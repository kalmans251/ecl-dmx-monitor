"""Melon transport only at sleep/wake edges; no UI polling or metadata worker."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent

def worker(action,expected=None):
    from melon_desktop import TransportCache
    cache=TransportCache()
    before=cache.inspect()
    if not before.get("control_ready") or not cache.win:
        raise RuntimeError(before.get("error","멜론 제어 불가"))
    identity={"pid":cache.win["pid"],"hwnd":cache.win["hwnd"],"title":before.get("window_title","")}
    if action=="pause" and before.get("state")=="PAUSED":
        return {"state":"PAUSED","owned":False,"message":"이미 일시정지됨"}
    if action=="play" and identity!=expected:
        raise RuntimeError("멜론 창 또는 곡 변경 · 자동 재생하지 않음")
    if action=="play" and before.get("state")=="PLAYING":
        return {"state":"PLAYING","owned":False,"message":"이미 재생 중"}
    if before.get("state")!=("PLAYING" if action=="pause" else "PAUSED"):
        raise RuntimeError("멜론 재생 상태 미확인")
    cache.inspect(action)
    wanted="PAUSED" if action=="pause" else "PLAYING"
    until=time.monotonic()+4
    while time.monotonic()<until:
        time.sleep(.25)
        after=cache.inspect()
        if cache.win and (cache.win["pid"],cache.win["hwnd"])==(identity["pid"],identity["hwnd"]) and after.get("control_ready") and after.get("state")==wanted:
            return {"state":wanted,"owned":action=="pause","identity":identity,"message":"재생 버튼 상태 확인"}
    raise RuntimeError("명령 호출 후 재생 상태 확인 실패 · 자동 재시도 안 함")

class SleepPlayer:
    def __init__(self,enabled=True,runner=None):
        self.enabled=enabled;self.runner=runner or self.run_worker
        self.lock=threading.Lock();self.pending=None;self.result=None;self.owned=None
        self.attempted=False;self.phase="idle";self.message="슬립 전환 대기" if enabled else "자동 재생 제어 OFF"
    @staticmethod
    def run_worker(action,expected):
        p=subprocess.run([sys.executable,str(ROOT/"sleep_player.py"),"--worker",action,json.dumps(expected)],
            capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=20,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),cwd=str(ROOT))
        result=json.loads(p.stdout.strip().splitlines()[-1])
        if p.returncode or result.get("error"):raise RuntimeError(result.get("error","멜론 명령 실패"))
        return result
    def launch(self,action):
        self.pending=action;self.phase="pausing" if action=="pause" else "resuming"
        expected=self.owned
        def job():
            try:r=self.runner(action,expected)
            except Exception as e:r={"error":str(e)[:240]}
            with self.lock:self.result=r
        threading.Thread(target=job,daemon=True).start()
    def tick(self,sleep,fade_complete):
        """Return whether the endpoint must remain muted while waking."""
        if not self.enabled:return False
        with self.lock:
            if self.result is not None:
                r=self.result;action=self.pending;self.result=None;self.pending=None
                if r.get("error"):
                    self.phase="error";self.message=r["error"]
                    if action=="play":self.owned=None
                else:
                    self.phase=r["state"].lower();self.message=r.get("message","")
                    self.owned=r.get("identity") if r.get("owned") else None
            if self.pending:return not sleep
            if sleep:
                if fade_complete and not self.attempted:
                    self.attempted=True;self.launch("pause")
                return False
            if self.owned is not None:
                self.launch("play");return True
            self.attempted=False
            return False
    def state(self):
        with self.lock:return {"enabled":self.enabled,"phase":self.phase,"message":self.message}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--worker",choices=("pause","play"),required=True);p.add_argument("expected")
    args=p.parse_args()
    try:
        result=worker(args.worker,json.loads(args.expected))
        print(json.dumps(result,ensure_ascii=True),flush=True)
    except Exception as e:
        print(json.dumps({"error":str(e)},ensure_ascii=True),flush=True);sys.exit(1)

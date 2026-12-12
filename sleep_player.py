"""Melon transport only at sleep/wake edges; no UI polling or metadata worker."""
import argparse
import json
import queue
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent

def worker(action,expected=None,cache=None):
    if cache is None:
        from melon_desktop import TransportCache
        cache=TransportCache()
    before=cache.inspect()
    if action=="warm":
        if not before.get("control_ready"):raise RuntimeError(before.get("error","멜론 제어 불가"))
        return {"state":"READY","message":"멜론 재생 버튼 캐시 준비","lookup_ms":before.get("lookup_ms")}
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
        time.sleep(.10)
        after=cache.inspect()
        if cache.win and (cache.win["pid"],cache.win["hwnd"])==(identity["pid"],identity["hwnd"]) and after.get("control_ready") and after.get("state")==wanted:
            return {"state":wanted,"owned":action=="pause","identity":identity,"message":"재생 버튼 상태 확인","lookup_ms":after.get("lookup_ms")}
    raise RuntimeError("명령 호출 후 재생 상태 확인 실패 · 자동 재시도 안 함")

class PersistentTransport:
    """One child process, one UIA cache, one outstanding command.
    An ambiguous timeout kills the child; never replay an action.
    """
    def __init__(self):
        self.lock=threading.Lock();self.process=None;self.closed=False
    def request(self,action,expected):
        with self.lock:
            if self.closed:raise RuntimeError("멜론 제어 종료")
            p=self.process
            if p is None or p.poll() is not None:
                p=subprocess.Popen([sys.executable,"-u",str(ROOT/"sleep_player.py"),"--serve"],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    text=True,encoding="utf-8",errors="replace",bufsize=1,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),cwd=str(ROOT))
                self.process=p
                self.responses=queue.Queue()
                q=self.responses
                def read():
                    try:
                        for line in p.stdout:
                            try:q.put(json.loads(line))
                            except ValueError:continue
                    finally:q.put({"error":"멜론 제어 프로세스 종료"})
                threading.Thread(target=read,daemon=True).start()
            try:
                p.stdin.write(json.dumps({"action":action,"expected":expected},ensure_ascii=True)+"\n");p.stdin.flush()
                result=self.responses.get(timeout=12 if action=="warm" else 15)
            except (queue.Empty,OSError,ValueError) as e:
                self.kill()
                raise RuntimeError("멜론 제어 응답 시간 초과 · 실제 상태 확인 필요") from e
            if result.get("error"):raise RuntimeError(result["error"])
            return result
    def kill(self):
        p=self.process;self.process=None
        if p is not None:
            try:p.kill()
            except OSError:pass
            try:p.wait(timeout=1)
            except Exception:pass
    def close(self):
        self.closed=True
        # Interrupt a blocked read on shutdown without waiting for UIA.
        p=self.process
        if p is not None:
            try:p.kill()
            except OSError:pass

class SleepPlayer:
    def __init__(self,enabled=True,runner=None):
        self.enabled=enabled;self.transport=PersistentTransport() if runner is None else None
        self.runner=runner or self.transport.request
        self.lock=threading.Lock();self.pending=None;self.result=None;self.owned=None
        self.attempted=False;self.phase="idle";self.message="슬립 전환 대기" if enabled else "자동 재생 제어 OFF"
        self.warmed=False;self.last_warm=-1e9;self.elapsed_ms=None;self.warm_error=""
    def launch(self,action):
        self.pending=action
        if action!="warm":self.phase="pausing" if action=="pause" else "resuming"
        else:self.last_warm=time.monotonic()
        expected=self.owned
        def job():
            start=time.monotonic()
            try:r=self.runner(action,expected)
            except Exception as e:r={"error":str(e)[:240]}
            r["elapsed_ms"]=round((time.monotonic()-start)*1000)
            with self.lock:self.result=r
        threading.Thread(target=job,daemon=True).start()
    def tick(self,sleep,fade_complete,prepare=False):
        """Hold silence during actual wake commands, not a background warm-up."""
        if not self.enabled:return False
        with self.lock:
            if self.result is not None:
                r=self.result;action=self.pending;self.result=None;self.pending=None
                self.elapsed_ms=r.get("elapsed_ms")
                if action=="warm":
                    self.warmed=not bool(r.get("error"))
                    self.warm_error=r.get("error","")
                elif r.get("error"):
                    self.phase="error";self.message=r["error"];self.warmed=False
                    if action=="play":self.owned=None
                else:
                    self.phase=r["state"].lower();self.message=r.get("message","")
                    self.owned=r.get("identity") if r.get("owned") else None
                    self.warmed=True
            if self.pending:
                return not sleep and self.pending in ("pause","play")
            if sleep:
                if fade_complete and not self.attempted:
                    self.attempted=True;self.launch("pause")
                elif not fade_complete and not self.warmed and time.monotonic()-self.last_warm>20:
                    self.launch("warm")
                return False
            if self.owned is not None:
                self.launch("play");return True
            self.attempted=False
            # Warm only once per successful cache lifetime, not every poll.
            # Never do metadata or full-time UIA scans.
            if prepare and not self.warmed and time.monotonic()-self.last_warm>20:
                self.launch("warm")
            return False
    def state(self):
        with self.lock:return {"enabled":self.enabled,"phase":self.phase,"message":self.message,
            "cache":"ready" if self.warmed else "warming" if self.pending=="warm" else "waiting",
            "elapsed_ms":self.elapsed_ms,"warm_error":self.warm_error}
    def close(self):
        if self.transport is not None:self.transport.close()

def serve():
    from melon_desktop import TransportCache
    cache=TransportCache()
    for line in sys.stdin:
        try:
            req=json.loads(line)
            action=req["action"]
            if action not in ("warm","pause","play"):raise ValueError("invalid command")
            result=worker(action,req.get("expected"),cache)
        except Exception as e:result={"error":str(e)}
        print(json.dumps(result,ensure_ascii=True),flush=True)

if __name__=="__main__":
    if "--serve" in sys.argv:serve()
    else:
        p=argparse.ArgumentParser();p.add_argument("--worker",choices=("pause","play"),required=True);p.add_argument("expected")
        args=p.parse_args()
        try:print(json.dumps(worker(args.worker,json.loads(args.expected)),ensure_ascii=True),flush=True)
        except Exception as e:
            print(json.dumps({"error":str(e)},ensure_ascii=True),flush=True);sys.exit(1)

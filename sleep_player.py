"""Persistent Melon transport with bounded sleep-state watchdog."""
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

from melon_sleep_state import PauseJournal,identity_of,same_window

DEFAULT_JOURNAL=ROOT/"config.melon-state.json"

def worker(action,expected=None,cache=None,journal=None):
    if cache is None:
        from melon_desktop import TransportCache
        cache=TransportCache()
    journal=journal or PauseJournal(DEFAULT_JOURNAL)
    before=cache.inspect()
    if not before.get("control_ready") or not cache.win or before.get("state") not in ("PLAYING","PAUSED"):
        raise RuntimeError(before.get("error","멜론 재생 상태 미확인 · 창을 열어주세요"))
    identity=identity_of(cache,before)
    actual=before["state"]
    record=journal.read()
    # Never apply old ownership to another track or another process.
    changed=record is not None and record["identity"]!=identity
    if changed:
        journal.clear();record=None
    # Reconcile an ambiguous previous Invoke using a fresh read, before
    # considering another command. A pending pause was written only after
    # observing PLAYING on this exact Melon window/track.
    if record is not None:
        if actual=="PAUSED":
            if record["stage"]!="paused":journal.write("paused",identity)
        else:
            journal.clear();record=None
    owned=actual=="PAUSED" and record is not None
    if action=="warm":
        return {"state":"READY","actual":actual,"owned":owned,"identity":identity if owned else None,
                "message":"멜론 재생 버튼 캐시 준비","lookup_ms":before.get("lookup_ms")}
    if action=="pause" and actual=="PAUSED":
        return {"state":"PAUSED","owned":owned,"identity":identity if owned else None,
                "message":"일시정지 상태 확인" if owned else "이미 수동 일시정지됨"}
    if action=="play" and not owned:
        return {"state":actual,"owned":False,"message":"창/곡 변경 · 자동 재생 제외" if changed else
                "이미 재생 중" if actual=="PLAYING" else "수동 일시정지 유지 · 자동 재생 제외"}
    wanted="PAUSED" if action=="pause" else "PLAYING"
    # Persist the intent before entering native UIA. On timeout, the next
    # command reads the actual button state before deciding whether to retry.
    journal.write("pause_pending" if action=="pause" else "play_pending",identity)
    invoke_error=None
    try:cache.inspect(action,expected=identity)
    except Exception as e:invoke_error=str(e)
    until=time.monotonic()+3
    while time.monotonic()<until:
        time.sleep(.10)
        after=cache.inspect()
        if not after.get("control_ready") or not cache.win:continue
        current=identity_of(cache,after)
        if not same_window(current,identity):raise RuntimeError("명령 중 멜론 창 변경 · 실제 상태 확인 필요")
        if after.get("state")==wanted:
            if action=="pause":journal.write("paused",current)
            else:journal.clear()
            return {"state":wanted,"owned":action=="pause","identity":current if action=="pause" else None,
                    "message":"재생 버튼 상태 확인","lookup_ms":after.get("lookup_ms")}
    raise RuntimeError("멜론 "+action+" 상태 확인 실패 · "+(invoke_error or "응답 지연"))

class PersistentTransport:
    """One child process, one UIA cache, one outstanding command.
    An ambiguous timeout kills the child; never replay an action.
    """
    def __init__(self,journal_path=DEFAULT_JOURNAL):
        self.lock=threading.Lock();self.process=None;self.closed=False;self.journal_path=Path(journal_path)
    def request(self,action,expected):
        with self.lock:
            if self.closed:raise RuntimeError("멜론 제어 종료")
            p=self.process
            if p is None or p.poll() is not None:
                p=subprocess.Popen([sys.executable,"-u",str(ROOT/"sleep_player.py"),"--serve","--journal",str(self.journal_path)],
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
                result=self.responses.get(timeout=10 if action=="warm" else 12)
            except (queue.Empty,OSError,ValueError) as e:
                self.kill()
                raise RuntimeError("멜론 제어 응답 시간 초과 · 실제 상태 확인 필요") from e
            if result.get("error"):
                if p.poll() is not None:self.kill()
                raise RuntimeError(result["error"])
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
    """Reconcile desired state, one in-flight command, bounded retry/backoff.

    Auto-resume only a pause owned by the journal. Keep the audio/LED silent
    until the resume command is verified or no owned pause remains.
    """
    def __init__(self,enabled=True,runner=None,journal_path=DEFAULT_JOURNAL):
        self.enabled=enabled
        self.transport=PersistentTransport(journal_path) if runner is None else None
        self.runner=runner or self.transport.request
        self.lock=threading.Lock();self.pending=None;self.result=None;self.owned=None
        self.resume_check=Path(journal_path).exists() if runner is None else False
        self.desired=None;self.next_due=0.;self.failures=0;self.phase="idle"
        self.message="이전 일시정지 확인 대기" if self.resume_check else "슬립 전환 대기" if enabled else "자동 재생 제어 OFF"
        self.warmed=False;self.last_warm=-1e9;self.elapsed_ms=None;self.warm_error=""
        self.actual="UNKNOWN";self.retry_at=None;self.hold=False
    def launch(self,action):
        self.pending=action
        if action!="warm":
            if action=="play":self.phase="resuming"
            elif self.actual!="PAUSED":self.phase="pausing"
        else:self.last_warm=time.monotonic()
        if action=="pause":self.resume_check=True
        expected=self.owned
        def job():
            start=time.monotonic()
            try:r=self.runner(action,expected)
            except Exception as e:r={"error":str(e)[:240]}
            r["elapsed_ms"]=round((time.monotonic()-start)*1000)
            with self.lock:self.result=r
        threading.Thread(target=job,daemon=True).start()
    def tick(self,sleep,fade_complete,prepare=False,now=None):
        if not self.enabled:return False
        now=time.monotonic() if now is None else now
        with self.lock:
            if sleep!=self.desired:
                self.desired=sleep;self.next_due=now;self.failures=0;self.retry_at=None
            if self.result is not None:
                r=self.result;action=self.pending;self.result=None;self.pending=None
                self.elapsed_ms=r.get("elapsed_ms")
                relevant=(action=="pause" and sleep) or (action=="play" and not sleep)
                if r.get("error"):
                    self.warmed=False;self.actual="UNKNOWN"
                    if action=="warm":self.warm_error=r["error"]
                    else:
                        self.phase="error";self.message=r["error"]
                        # Never discard possible pause ownership after failure.
                        self.resume_check=True
                        if relevant:
                            self.failures+=1
                            self.next_due=now+min(30,2**min(self.failures,5))
                            self.retry_at=self.next_due
                        else:self.next_due=now
                else:
                    self.warmed=True;self.warm_error="";self.failures=0;self.retry_at=None
                    self.actual=r.get("actual",r["state"])
                    self.owned=r.get("identity") if r.get("owned") else None
                    self.resume_check=bool(self.owned)
                    if action!="warm":
                        self.phase=r["state"].lower();self.message=r.get("message","")
                        # A successful pause becomes a low-rate state watchdog.
                        # The worker reads actual state before invoking anything.
                        self.next_due=now+.5 if relevant and sleep else now
            if self.pending:
                self.hold=not sleep and (self.pending in ("pause","play") or self.resume_check)
                return self.hold
            if sleep:
                self.hold=False
                if fade_complete and now>=self.next_due:self.launch("pause")
                elif not fade_complete and not self.warmed and now-self.last_warm>20:self.launch("warm")
                return False
            if self.resume_check:
                self.hold=True
                # A recovered server may have a nonzero endpoint volume.
                # Complete the mute first, then allow the player to resume.
                if fade_complete and now>=self.next_due:self.launch("play")
                return True
            self.hold=False
            if prepare and not self.warmed and now-self.last_warm>20:self.launch("warm")
            return False
    def state(self):
        with self.lock:return {"enabled":self.enabled,"phase":self.phase,"message":self.message,
            "cache":"ready" if self.warmed else "warming" if self.pending=="warm" else "waiting",
            "elapsed_ms":self.elapsed_ms,"warm_error":self.warm_error,"actual":self.actual,
            "resume_hold":self.hold,"failures":self.failures,
            "retry_seconds":max(0,round(self.retry_at-time.monotonic(),1)) if self.retry_at is not None else None}
    def close(self):
        if self.transport is not None:self.transport.close()

def serve(journal_path=DEFAULT_JOURNAL):
    from melon_desktop import TransportCache
    cache=TransportCache();journal=PauseJournal(journal_path)
    for line in sys.stdin:
        try:
            req=json.loads(line)
            action=req["action"]
            if action not in ("warm","pause","play"):raise ValueError("invalid command")
            result=worker(action,req.get("expected"),cache,journal)
        except Exception as e:result={"error":str(e)}
        print(json.dumps(result,ensure_ascii=True),flush=True)

if __name__=="__main__":
    if "--serve" in sys.argv:
        p=argparse.ArgumentParser();p.add_argument("--serve",action="store_true");p.add_argument("--journal",default=str(DEFAULT_JOURNAL))
        serve(p.parse_args().journal)
    else:
        p=argparse.ArgumentParser();p.add_argument("--worker",choices=("pause","play"),required=True);p.add_argument("expected")
        args=p.parse_args()
        try:print(json.dumps(worker(args.worker,json.loads(args.expected)),ensure_ascii=True),flush=True)
        except Exception as e:
            print(json.dumps({"error":str(e)},ensure_ascii=True),flush=True);sys.exit(1)

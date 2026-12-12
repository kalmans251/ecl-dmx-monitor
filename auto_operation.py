"""Local operation control; never interacts with a music application's UI."""
import math
import threading
import time

DEFAULTS={"auto":False,"sleep_enabled":True,"wake_delay":2,"sleep_delay":60,"mute_sleep":True,"blackout_sleep":True}

class Operation:
    def __init__(self,settings=None):
        self.lock=threading.RLock()
        self.settings=DEFAULTS.copy()
        self.sleep=False
        self.present_since=None
        self.absent_since=None
        self.reason="수동 운전"
        self.apply(settings or {})
    def apply(self,p):
        if not isinstance(p,dict) or set(p)-set(DEFAULTS)-{"manual"}: raise ValueError("자동 운전 설정 오류")
        for k,v in p.items():
            if k in ("auto","sleep_enabled","mute_sleep","blackout_sleep") and type(v) is not bool: raise ValueError(k+" 설정 오류")
            if k in ("wake_delay","sleep_delay") and (type(v) is not int or not (1 if k=="wake_delay" else 5)<=v<=(60 if k=="wake_delay" else 600)): raise ValueError(k+" 범위 오류")
            if k=="manual" and v not in ("active","sleep"): raise ValueError("수동 운전 명령 오류")
        with self.lock:
            old=self.settings.copy()
            self.settings.update({k:v for k,v in p.items() if k in DEFAULTS})
            if "manual" in p:
                self.settings["auto"]=False
                self.sleep=p["manual"]=="sleep"
                self.reason="수동 슬립" if self.sleep else "수동 활성"
            elif old["auto"]!=self.settings["auto"]:
                self.sleep=False
                self.reason="자동 운전 감지 대기" if self.settings["auto"] else "수동 운전"
            if self.settings["auto"] and not self.settings["sleep_enabled"]:
                self.sleep=False
                self.reason="자동 슬립 비활성"
            if old!=self.settings or "manual" in p:
                self.present_since=self.absent_since=None
    def tick(self,det,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            if self.settings["auto"] and self.settings["sleep_enabled"]:
                if not det.get("fresh"):
                    self.present_since=self.absent_since=None
                    self.reason="감지 정보 없음 · 현재 상태 유지"
                elif det.get("count",0)>0:
                    self.absent_since=None
                    if self.present_since is None:self.present_since=now
                    if self.sleep and now-self.present_since>=self.settings["wake_delay"]:
                        self.sleep=False
                    self.reason="사람 감지 · 활성 전환 대기" if self.sleep else "사람 감지 · 활성"
                else:
                    self.present_since=None
                    if self.absent_since is None:self.absent_since=now
                    if not self.sleep and now-self.absent_since>=self.settings["sleep_delay"]:
                        self.sleep=True
                    self.reason="사람 미감지 · 슬립" if self.sleep else "사람 미감지 · 슬립 전환 대기"
            return self.snapshot(now)
    def snapshot(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            remaining=None
            if self.settings["auto"] and self.settings["sleep_enabled"]:
                if self.sleep and self.present_since is not None:
                    remaining=max(0,math.ceil(self.settings["wake_delay"]-(now-self.present_since)))
                elif not self.sleep and self.absent_since is not None:
                    remaining=max(0,math.ceil(self.settings["sleep_delay"]-(now-self.absent_since)))
            return {**self.settings,"sleeping":self.sleep,"mode":"SLEEP" if self.sleep else "ACTIVE" if self.settings["auto"] else "MANUAL",
                    "reason":self.reason,"remaining":remaining,
                    "mute_requested":self.sleep and self.settings["mute_sleep"],
                    "blackout_requested":self.sleep and self.settings["blackout_sleep"]}

from person_detection import PersonDetector

class AudioOutput:
    """Own only a mute that we applied, and restore it when leaving sleep."""
    def __init__(self):
        self.owned=None
        self.last={"volume":None,"muted":None,"error":"PC 오디오 초기화 중"}
    def restore(self):
        if self.owned is None:return
        endpoint=self.owned
        endpoint.SetMute(0,None)
        self.owned=None
    def update(self,request_mute):
        try:
            from pycaw.pycaw import AudioUtilities
            device=AudioUtilities.GetSpeakers()
            endpoint=device.EndpointVolume
            if request_mute:
                # Retain the actual endpoint object we muted. Do not unmute an
                # endpoint that was already muted before sleep.
                if not endpoint.GetMute():
                    if self.owned is not None:self.restore()
                    endpoint.SetMute(1,None)
                    self.owned=endpoint
            else:self.restore()
            self.last={"volume":round(endpoint.GetMasterVolumeLevelScalar()*100),"muted":bool(endpoint.GetMute()),"error":""}
        except Exception as e:
            self.last={"volume":None,"muted":None,"error":"PC 오디오: "+type(e).__name__}
        return self.last.copy()

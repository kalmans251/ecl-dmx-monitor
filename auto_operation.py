"""Local operation control; never interacts with a music application's UI."""
import math
import threading
import time
from operation_schedule import DEFAULT_SCHEDULE, validate as validate_schedule, window as schedule_window, load as load_schedule, save as save_schedule

DEFAULTS={"auto":False,"sleep_enabled":True,"wake_delay":0.3,"sleep_delay":60,"mute_sleep":True,"blackout_sleep":True,"fade_out":3,"fade_in":3,**DEFAULT_SCHEDULE}

class Operation:
    def __init__(self,settings=None,schedule_path=None):
        self.lock=threading.RLock()
        self.schedule_path=schedule_path
        self.settings=DEFAULTS.copy()
        self.schedule_blocked=False
        self.sleep=False
        self.present_since=None
        self.absent_since=None
        self.reason="수동 운전"
        # Do not write the default file on startup. Persist only explicit changes.
        self.apply({**(settings or {}),**(load_schedule(schedule_path) if schedule_path is not None else {})},persist=False)
        self.schedule_blocked=not schedule_window(self.settings)["schedule_allowed"]
    def apply(self,p,persist=True):
        if not isinstance(p,dict) or set(p)-set(DEFAULTS)-{"manual"}: raise ValueError("자동 운전 설정 오류")
        for k,v in p.items():
            if k in ("auto","sleep_enabled","mute_sleep","blackout_sleep") and type(v) is not bool: raise ValueError(k+" 설정 오류")
            if k=="wake_delay" and (type(v) not in (int,float) or not math.isfinite(v) or not .3<=v<=60):raise ValueError(k+" 범위 오류")
            if k=="sleep_delay" and (type(v) is not int or not 5<=v<=600):raise ValueError(k+" 범위 오류")
            if k in ("fade_out","fade_in") and (type(v) is not int or not 1<=v<=10): raise ValueError(k+" 1~10초")
            if k=="manual" and v not in ("active","sleep"): raise ValueError("수동 운전 명령 오류")
        with self.lock:
            old=self.settings.copy()
            candidate={**old,**{k:v for k,v in p.items() if k in DEFAULTS}}
            validate_schedule(candidate)
            if p.get("manual")=="active" and not schedule_window(candidate)["schedule_allowed"]:
                raise ValueError("운용 시간 외에는 수동 활성 불가 · 시간 예약을 해제하거나 시간을 변경하세요.")
            if persist and self.schedule_path is not None and any(candidate[k]!=old[k] for k in DEFAULT_SCHEDULE):
                save_schedule(self.schedule_path,candidate)
            self.settings=candidate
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
    def tick(self,det,now=None,wall=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            schedule=schedule_window(self.settings,wall)
            if not schedule["schedule_allowed"]:
                self.schedule_blocked=True
                self.present_since=self.absent_since=None
                self.reason="예약 운용 시간 외 · 음악 및 LED 정지"
                return self.snapshot(now,wall)
            if self.schedule_blocked:
                self.schedule_blocked=False
                self.present_since=self.absent_since=None
                if self.settings["auto"]:
                    self.sleep=self.settings["sleep_enabled"]
                    self.reason="예약 운용 시작 · 사람 감지 대기" if self.sleep else "예약 운용 시작"
                else:self.reason="예약 운용 시작 · 수동 운전"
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
            return self.snapshot(now,wall)
    def snapshot(self,now=None,wall=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            schedule=schedule_window(self.settings,wall)
            blocked=not schedule["schedule_allowed"]
            remaining=None
            if not blocked and self.settings["auto"] and self.settings["sleep_enabled"]:
                if self.sleep and self.present_since is not None:
                    remaining=max(0.,round(self.settings["wake_delay"]-(now-self.present_since),1))
                elif not self.sleep and self.absent_since is not None:
                    remaining=max(0,math.ceil(self.settings["sleep_delay"]-(now-self.absent_since)))
            return {**self.settings,**schedule,"sleeping":blocked or self.sleep,
                    "mode":"SCHEDULE OFF" if blocked else "SLEEP" if self.sleep else "ACTIVE" if self.settings["auto"] else "MANUAL",
                    "reason":"예약 운용 시간 외 · 음악 및 LED 정지" if blocked else self.reason,"remaining":remaining,
                    "mute_requested":blocked or (self.sleep and self.settings["mute_sleep"]),
                    "blackout_requested":blocked or (self.sleep and self.settings["blackout_sleep"])}

from person_detection import PersonDetector

def smoothstep(t):
    t=max(0.,min(1.,t))
    return t*t*(3-2*t)

class AudioOutput:
    """Fade the existing Windows endpoint without controlling a player.

    Keep the original volume and mute ownership on the operation worker.
    The clock is monotonic; a reversed transition starts at current volume.
    """
    def __init__(self,endpoint_factory=None):
        self.endpoint_factory=endpoint_factory or self.default_endpoint
        self.dynamic_endpoint=endpoint_factory is None
        self.device_id=None;self.last_device_check=-1e9;self.retired=[];self.device_warning=''
        self.endpoint=None
        self.saved=None
        self.original_mute=False
        self.own_mute=False
        self.phase="active"
        self.requested=False
        self.started=0.
        self.duration=3.
        self.origin=0.
        self.target=0.
        self.last={"volume":None,"target_volume":None,"muted":None,"phase":"active","progress":0.,"error":"PC 오디오 초기화 중"}
    @staticmethod
    def default_endpoint():
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetSpeakers().EndpointVolume
    def refresh_endpoint(self,now,request):
        if not self.dynamic_endpoint:return
        if self.endpoint is not None and now-self.last_device_check<.25:return
        self.last_device_check=now
        from pycaw.pycaw import AudioUtilities
        raw=AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(0,1)
        key=raw.GetId()
        if self.endpoint is not None and key==self.device_id:return
        new=AudioUtilities.CreateDevice(raw).EndpointVolume
        new_saved=float(new.GetMasterVolumeLevelScalar())
        new_muted=bool(new.GetMute())
        previous=next((r for r in self.retired if r[0]==key),None)
        if previous is not None:
            # A device that becomes default again during sleep still has its
            # original baseline, not the zero-volume locked value.
            new_saved=previous[2];new_muted=not previous[3] and new_muted
        old=self.endpoint
        # If changing output mid-sleep, lock the new device before restoring old.
        locked=request or self.phase in ("sleep","fading_in","fading_out")
        if locked:
            if not new_muted:new.SetMute(1,None)
            try:new.SetMasterVolumeLevelScalar(0.,None)
            except Exception:
                if not new_muted:new.SetMute(0,None)
                raise
        if previous is not None:self.retired.remove(previous)
        if old is not None and self.saved is not None:
            # Keep the former endpoint silent until wake, too.
            try:
                old.SetMasterVolumeLevelScalar(0.,None)
                if not old.GetMute():old.SetMute(1,None);self.own_mute=True
            except Exception:pass
            self.retired.append((self.device_id,old,self.saved,self.own_mute))
        self.endpoint=new;self.device_id=key
        self.saved=new_saved if locked else None
        self.original_mute=new_muted
        self.own_mute=locked and not new_muted
        self.requested=locked
        self.phase="sleep" if locked else "active"
    def restore_retired(self):
        remaining=[]
        for key,ep,saved,own in self.retired:
            try:
                ep.SetMasterVolumeLevelScalar(saved,None)
                if own:ep.SetMute(0,None)
            except Exception:remaining.append((key,ep,saved,own))
        self.retired=remaining
        self.device_warning="이전 출력 장치 복원 대기" if remaining else ""
    def restore(self):
        self.restore_retired()
        # Graceful shutdown restores only the endpoint we changed, including
        # its original mute state. Never unmute a pre-existing user mute.
        if self.endpoint is not None and self.saved is not None:
            self.endpoint.SetMasterVolumeLevelScalar(self.saved,None)
            if self.own_mute:self.endpoint.SetMute(0,None)
        self.endpoint=None;self.saved=None;self.own_mute=False
        self.phase="active";self.requested=False
    def begin(self,request,now,fade_out,fade_in):
        ep=self.endpoint
        if self.saved is None:
            self.saved=float(ep.GetMasterVolumeLevelScalar())
            self.original_mute=bool(ep.GetMute())
        self.origin=float(ep.GetMasterVolumeLevelScalar())
        self.target=0. if request else self.saved
        self.started=now
        # Shorten a reversed ramp according to remaining volume difference.
        full=max(.001,self.saved)
        self.duration=max(.05,(fade_out if request else fade_in)*abs(self.target-self.origin)/full)
        self.phase="fading_out" if request else "fading_in"
        self.requested=request
        if not request and self.own_mute:
            ep.SetMute(0,None);self.own_mute=False
    def update(self,request_mute,fade_out=3,fade_in=3,now=None):
        now=time.monotonic() if now is None else now
        progress=0.
        try:
            # Do not create new endpoint objects at every 50 ms while fading.
            self.refresh_endpoint(now,request_mute)
            if not request_mute and self.phase=="active":self.restore_retired()
            if self.endpoint is None:self.endpoint=self.endpoint_factory()
            ep=self.endpoint
            if request_mute!=self.requested:self.begin(request_mute,now,fade_out,fade_in)
            if self.phase in ("fading_out","fading_in"):
                progress=max(0.,min(1.,(now-self.started)/self.duration))
                value=self.origin+(self.target-self.origin)*smoothstep(progress)
                ep.SetMasterVolumeLevelScalar(value,None)
                if progress>=1.:
                    if self.phase=="fading_out":
                        if not ep.GetMute():
                            ep.SetMute(1,None);self.own_mute=True
                        self.phase="sleep"
                    else:
                        self.phase="active";self.saved=None
                        self.own_mute=False
            elif self.phase=="sleep":
                # Maintain silence if the endpoint is changed outside the UI.
                if ep.GetMasterVolumeLevelScalar()>0.0001:ep.SetMasterVolumeLevelScalar(0.,None)
                if not ep.GetMute():ep.SetMute(1,None);self.own_mute=True
                progress=1.
            volume=round(ep.GetMasterVolumeLevelScalar()*100)
            self.last={"volume":volume,"target_volume":round(self.saved*100) if self.saved is not None else volume,
                       "muted":bool(ep.GetMute()),"phase":self.phase,"progress":round(progress,3),"error":"","device_id":self.device_id,"device_warning":self.device_warning}
        except Exception as e:
            # Recheck default device on the next tick. Preserve mute ownership.
            self.last_device_check=-1e9
            # Preserve recovery bookkeeping for retry/normal shutdown.
            self.last={"volume":None,"target_volume":round(self.saved*100) if self.saved is not None else None,
                       "muted":None,"phase":"error","progress":0.,"error":"PC 오디오: "+str(e)[:180]}
        return self.last.copy()

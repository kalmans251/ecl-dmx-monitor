"""Independent, Melon-only Core Audio session mute watchdog.

No media keys or UI calls. All COM interfaces stay on this worker thread.
Master endpoint fade/ownership remains in AudioOutput, not here.
"""
import threading
import time

def melon_sessions():
    from pycaw.pycaw import AudioUtilities, AudioSession, IAudioSessionControl2
    import psutil
    # Enumerate active render endpoints, including non-default devices to
    # which the user may have routed Melon via Windows volume mixer.
    enum=AudioUtilities.GetDeviceEnumerator()
    collection=enum.EnumAudioEndpoints(0,1)
    result={};errors=[]
    for i in range(collection.GetCount()):
        try:
            raw=collection.Item(i)
            device=AudioUtilities.CreateDevice(raw)
            manager=device.AudioSessionManager
            sessions=manager.GetSessionEnumerator()
            for j in range(sessions.GetCount()):
                try:
                    ctl=sessions.GetSession(j).QueryInterface(IAudioSessionControl2)
                    session=AudioSession(ctl)
                    if int(session.State)==2 or not session.ProcessId:continue
                    process=session.Process
                    # Exact process name only; never mute browser/system sounds.
                    if process is None or process.name().casefold()!="melon player.exe":continue
                    key=(raw.GetId(),session.InstanceIdentifier,session.ProcessId,process.create_time())
                    result[key]=(session.SimpleAudioVolume,session)
                except (psutil.NoSuchProcess,psutil.ZombieProcess):continue
                except Exception as e:errors.append("세션 조회: "+str(e)[:100])
        except Exception as e:errors.append("출력 장치 조회: "+str(e)[:100])
    return result,errors

class SessionMuteGuard:
    def __init__(self,scanner=None):
        self.scanner=scanner or melon_sessions
        self.owned={}
    def step(self,locked):
        if not locked and not self.owned:
            return {"locked":False,"sessions":0,"muted_sessions":0,"owned":0,"ready":True,"error":""}
        try:sessions,errors=self.scanner()
        except Exception as e:
            sessions={};errors=[str(e)[:160]]
        errors=list(errors)
        muted=0
        if locked:
            for key,(vol,session) in sessions.items():
                try:
                    if not vol.GetMute():
                        # Register intent before muting, preserve pre-existing mutes.
                        self.owned[key]=(vol,session)
                        vol.SetMute(1,None)
                    if vol.GetMute():muted+=1
                    else:errors.append("멜론 세션 음소거 확인 실패")
                except Exception as e:errors.append("멜론 세션 음소거: "+str(e)[:100])
            # Expired sessions no longer produce audio. Keep disconnected
            # but non-expired ownership for recovery when they return.
            for key,(vol,session) in list(self.owned.items()):
                if key not in sessions:
                    try:
                        if int(session.State)==2:self.owned.pop(key,None)
                    except Exception:pass
        else:
            for key,(vol,session) in list(self.owned.items()):
                vol,session=sessions.get(key,(vol,session))
                try:
                    if int(session.State)!=2:
                        if vol.GetMute():vol.SetMute(0,None)
                        if vol.GetMute():raise RuntimeError("음소거 해제 미확인")
                    self.owned.pop(key,None)
                except Exception as e:errors.append("멜론 세션 복원: "+str(e)[:100])
        return {"locked":locked,"sessions":len(sessions),"muted_sessions":muted,
                "owned":len(self.owned),"ready":(not errors and muted==len(sessions)) if locked else not self.owned,
                "error":" · ".join(errors)[:240]}

class AudioGuard:
    def __init__(self,enabled=True,scanner=None,interval=.25):
        self.enabled=enabled;self.core=SessionMuteGuard(scanner);self.interval=interval
        self.stop=threading.Event();self.changed=threading.Event();self.lock=threading.Lock()
        self.desired=False;self.generation=0;self.completed=-1
        self.last={"enabled":enabled,"locked":False,"ready":not enabled,"sessions":0,"muted_sessions":0,"owned":0,"error":""}
    def request(self,locked):
        if not self.enabled:return
        with self.lock:
            if bool(locked)!=self.desired:
                self.desired=bool(locked);self.generation+=1;self.changed.set()
    def state(self):
        with self.lock:
            return {**self.last,"requested":self.desired,"ready":self.last["ready"] and (not self.enabled or self.completed==self.generation)}
    def released(self):
        s=self.state()
        return not self.enabled or (not s["requested"] and not s["locked"] and s["ready"])
    def run(self):
        if not self.enabled:return
        com=None
        try:
            import comtypes
            comtypes.CoInitialize()
            com=comtypes
            while not self.stop.is_set():
                with self.lock:
                    desired=self.desired;generation=self.generation
                try:
                    # No session scan when idle with no outstanding ownership.
                    if desired or self.core.owned or self.completed!=generation:
                        result=self.core.step(desired)
                    else:result={"locked":False,"sessions":0,"muted_sessions":0,"owned":0,"ready":True,"error":""}
                except Exception as e:result={"locked":desired,"sessions":0,"muted_sessions":0,"owned":len(self.core.owned),"ready":False,"error":str(e)[:240]}
                with self.lock:
                    self.last={"enabled":True,**result};self.completed=generation
                self.changed.wait(self.interval);self.changed.clear()
        except Exception as e:
            with self.lock:self.last.update(ready=False,error="Core Audio 초기화: "+str(e)[:180])
        finally:
            try:
                if self.core.owned:self.core.step(False)
            except Exception:pass
            if com is not None:com.CoUninitialize()
    def close(self):
        self.stop.set();self.changed.set()

"""RP-52P output. Capture and HTTP threads never wait on a network operation."""
import contextlib
import ipaddress
import threading
import time
from collections import deque

import numpy as np
import rp52p as wire


class Frames:
    """Turn variable-sized mono float capture blocks into 20 ms 48 kHz frames."""
    def __init__(self):
        self.samples = np.empty(0)
        self.rate = None

    def add(self, samples, rate):
        if rate not in (44100, 48000):
            raise ValueError('Windows 기본 출력 형식을 48 kHz 또는 44.1 kHz로 설정하세요')
        if self.rate != rate:
            self.samples = np.empty(0)
            self.rate = rate
        self.samples = np.concatenate((self.samples, samples))
        size = rate // 50
        while len(self.samples) >= size:
            frame, self.samples = self.samples[:size], self.samples[size:]
            if size != 960:
                frame = np.interp(np.arange(960)*size/960, np.arange(size), frame)
            yield frame


def adapter_mac(pc, override):
    if override:
        value=override
    else:
        import psutil
        value=next((a.address for group in psutil.net_if_addrs().values()
                    if any(entry.address==pc for entry in group)
                    for a in group if a.family==psutil.AF_LINK), '')
    mac=bytes.fromhex(value.replace(':','').replace('-',''))
    if len(mac)!=6:
        raise ValueError('송신 랜카드 확인 필요 · speaker_pc_ip 또는 speaker_pc_mac 설정')
    return mac


class Speaker:
    def __init__(self, cfg):
        self.disabled = cfg.get('_simulate', False)
        self.pc = str(ipaddress.IPv4Address(cfg.get('speaker_pc_ip','192.168.1.31')))
        self.ip = str(ipaddress.IPv4Address(cfg.get('speaker_ip','192.168.1.104')))
        self.mac = cfg.get('speaker_pc_mac','')
        self.lock = threading.Lock()
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.blocks = deque(maxlen=10)
        self.mode = 'off'
        self.action = None
        self.level = 15
        self.gain = 10
        self.until = 0
        self.fade = 0
        self.status = '꺼짐'
        self.error = ''
        self.report = None
        self.ack = None
        self.count = 0

    def permit(self, allowed, fade):
        with self.lock:
            self.until = time.monotonic()+.6 if allowed else 0
            self.fade = fade
            if not allowed:
                self.blocks.clear()

    def push(self, samples, rate):
        with self.lock:
            now = time.monotonic()
            if self.mode=='live' and now<self.until:
                self.blocks.append((now, samples.copy(), rate))

    def apply(self, p):
        if self.disabled:
            raise ValueError('시뮬레이션에서는 스피커 송출이 꺼져 있습니다')
        if not isinstance(p,dict) or set(p)-{'action','level','gain'}:
            raise ValueError('스피커 설정 오류')
        act = p.get('action')
        if act not in ('live','test','volume','stop','gain'):
            raise ValueError('스피커 명령 오류')
        with self.lock:
            level, gain = p.get('level',self.level), p.get('gain',self.gain)
            if any(type(x)!=int or not 0<=x<=100 for x in (level,gain)):
                raise ValueError('스피커 범위 0~100')
            if act in ('test','live') and (time.monotonic()>=self.until or self.mode!='off' or self.action=='stop'):
                raise ValueError('슬립 또는 송출 중입니다. 정지 후 다시 시도하세요')
            if act=='gain':
                self.gain=gain
                return
            if act=='volume' and self.action=='stop':
                raise ValueError('정지 처리 중')
            self.error=''
            self.ack=None
            if act=='stop':
                self.mode='off'
                self.blocks.clear()
            elif act in ('test','live'):
                self.mode=act
                self.level,self.gain=level,gain
                self.count=0
            else:
                self.level=level
            self.action=act

    def state(self):
        with self.lock:
            fresh = self.report and time.monotonic()-self.report[0]<15
            return dict(ip=self.ip, mode=self.mode, status=self.status, error=self.error,
                        level=self.level, gain=self.gain, disabled=self.disabled,
                        permitted=time.monotonic()<self.until, packets=self.count,
                        reported=self.report[1] if fresh else None, ack=self.ack,
                        broadcasting=self.report[2]==9 if fresh else None)

    def close(self):
        self.halt.set()
        if self.thread.is_alive():
            self.thread.join(2)

    def run(self):
        while not self.halt.is_set():
            with self.lock:
                pending=self.action is not None or self.mode!='off'
            if not pending:
                self.halt.wait(.03)
                continue
            link=None
            try:
                link=wire.Link(self.pc,self.ip,adapter_mac(self.pc,self.mac))
                self.session(link)
            except Exception as exc:
                with self.lock:
                    self.error=str(exc)[:220]
                    self.status='오류'
                    self.mode='off'
                    self.blocks.clear()
                    if self.action!='stop':
                        self.action=None
                    elif link is None or link.sock is None:
                        self.action=None
            finally:
                if link is not None: link.close()

    def session(self, link):
        frames=Frames()
        queue=deque(maxlen=12)
        started=False
        stack=contextlib.ExitStack()
        codec=None
        deadline=0
        last_sound=0
        tone=0
        idle_until=0
        try:
            while not self.halt.is_set():
                now=time.monotonic()
                with self.lock:
                    action,self.action=self.action,None
                    mode,level,gain=self.mode,self.level,self.gain
                    allowed,fade=now<self.until,self.fade
                    batch=list(self.blocks)
                    self.blocks.clear()
                if action=='stop':
                    if not started:
                        link.open()
                        self.end(link)
                    return
                if action=='volume':
                    link.open()
                    link.send(wire.volume,level)
                    idle_until=now+.75
                link.poll()
                with self.lock:
                    self.report,self.ack=link.report,link.last_ack
                if mode=='off':
                    if now>=idle_until:
                        self.status='음량 응답 확인' if link.last_ack==5 else '음량 응답 미확인'
                        return
                    self.halt.wait(.01)
                    continue
                if not allowed:
                    if started:
                        started=False
                        self.end(link)
                    if mode=='test':
                        with self.lock:
                            if self.mode=='test': self.mode='off'
                        return
                    self.status='슬립 · 송출 보류'
                    frames=Frames()
                    queue.clear()
                    last_sound=0
                    self.halt.wait(.04)
                    continue
                for stamp, samples, rate in batch:
                    if now-stamp<.25:
                        for frame in frames.add(samples,rate):
                            if np.max(np.abs(frame))>.0003:
                                last_sound=stamp
                            queue.append(frame)
                if mode=='live' and (not last_sound or now-last_sound>2):
                    if started:
                        started=False
                        self.end(link)
                    self.status='PC 소리 대기'
                    queue.clear()
                    self.halt.wait(.01)
                    continue
                if not started:
                    link.open()
                    if codec is None:
                        codec=stack.enter_context(wire.encoder())
                    link.send(wire.start,level)
                    started=True
                    deadline=time.monotonic()+.19
                    lead=True
                    self.status='방송 시작 요청'
                if now<deadline:
                    self.halt.wait(min(.005,deadline-now))
                    continue
                if lead:
                    link.send(wire.audio,bytes(320))
                    lead=False
                if mode=='test':
                    if tone>=150:
                        with self.lock:
                            if self.mode=='test': self.mode='off'
                        return
                    hz=440 if 10<=tone<50 else 880 if 65<=tone<105 else 0
                    pcm=950*np.sin(2*np.pi*hz*(tone*960+np.arange(960))/48000)
                    tone+=1
                else:
                    pcm=(queue.popleft() if queue else np.zeros(960))*32767*gain/100
                data=np.clip(pcm*fade,-32768,32767).astype('<i2').tobytes()
                link.send(wire.audio,codec(data))
                self.count+=1
                self.status='테스트음 송신' if mode=='test' else 'PC 소리 송신'
                deadline=max(deadline+.02,now+.005)
        finally:
            try:
                if started:
                    self.end(link)
            finally:
                stack.close()

    def end(self,link):
        ok=link.finish()
        with self.lock:
            self.report,self.ack=link.report,link.last_ack
            self.status='정지 응답 확인' if ok else '정지 응답 미확인'

# -*- coding: utf-8 -*-
"""Art-Net RGBW light show. Python 3.8+, no external packages."""
import argparse
import colorsys
import math
import socket
import struct
import threading
import time

LINE_ADDR = [89, 129, 9, 169, 49, 149, 29, 69, 109, 189]
COLS, ROWS = 10, 5  # x=0 rightmost, y=0 bottom
FPS = 30
TAU = 2 * math.pi
BLACK = (0., 0., 0., 0.)

NAMES = {
    0: '전체 소등',
    1: '왕복 스캐너',
    2: '우측 → 좌측 누적 점등 / 좌측 → 우측 소등 (왕복)',
    3: '푸른 바다 물결', 4: '오로라',
    5: '체스판 컬러 교대', 6: '지그재그 러너',
    7: 'RGBW 전체 색상 테스트',
    8: '우측 → 좌측 누적 점등 / 같은 방향 소등',
    9: '중앙 → 양끝 누적 점등 / 양끝 → 중앙 소등',
    10: '수직 커튼 (위 → 아래 점등 / 아래 → 위 소등)',
    11: '대각선 네온 파동',
    12: '컬러 폭포 (위 → 아래)',
    13: '컬러 셔터 (교대 개폐)',
    99: '자동 쇼 (테스트 모드 제외)',
}
AUTO_MODES = (1,2,3,5,6,8,4,9,10,11,12,13)
PALETTE = ((0.,.65,1.,0.),(.8,0.,1.,0.),(1.,.32,0.,0.),
           (0.,1.,.38,0.),(0.,0.,0.,1.),(1.,0.,.16,0.))

def cycle_color(cycle):
    return PALETTE[cycle % len(PALETTE)]


def clamp(v): return max(0., min(1., v))
def wave(v): return .5 + .5 * math.sin(v * TAU)
def hue(h, v=1., s=1., w=0.):
    return (*colorsys.hsv_to_rgb(h % 1., clamp(s), clamp(v)), clamp(w))
def rgb(r, g, b, w=0.): return tuple(clamp(v) for v in (r,g,b,w))
def noise(x,y,k):
    v = math.sin(x*127.1 + y*311.7 + k*74.7)*43758.5453
    return v - math.floor(v)
def tri(t): return 1 - abs(2*(t % 1)-1)
def pulse(d, width): return math.exp(-((d/width)**2))
def ringdist(a,b,period): return abs((a-b+period/2) % period-period/2)

def gate(a, cutoff, power=0.8):
    """Exact black below cutoff; smoothly rise to full brightness above it."""
    if a <= cutoff:
        return 0.
    return clamp((a-cutoff)/(1-cutoff))**power


def effect(mode, x, y, t):
    u, v = x/9, y/4
    dx, dy = (u-.5)*2, (v-.5)*2
    radius = math.hypot(dx,dy)
    if mode == 0: return BLACK
    if mode == 1:
        # Slow only the scanner to 70% of its V8 speed.
        t *= .7
        p = tri(t*.42)*9
        d = abs(x-p)
        if d >= 1.5:
            return BLACK
        a = pulse(d, .9)
        return hue(t*.10+y*.07, a, w=.12*a)
    if mode == 2:
        # x=0 rightmost; illuminate from right, then erase from left.
        cycle,k = divmod(int(t*5 + 1e-9),24)
        if k == 0 or k == 23: return BLACK
        if k <= 10: on = x < k
        elif k <= 12: on = True
        else: on = x < 22-k
        return cycle_color(cycle) if on else BLACK
    if mode == 3:
        a = gate(wave(u*1.4+v*.55-t*.45), .46)
        b = wave(v*1.2-u*.6+t*.23)
        return rgb(.015*a,.60*a*b,a,.12*a*b)
    if mode == 4:
        center = .5+.34*math.sin(TAU*(u*.8-t*.20))
        a = gate(pulse(v-center,.32), .32)
        return hue(.30+.25*wave(u*.8+t*.15)+.14*v,a,.86,.08*a)
    if mode == 5:
        # Alternate the two groups; never leave the inactive group glowing.
        a = gate(wave(t*.60+(x+y)%2*.5), .50, .65)
        return hue(t*.10+(x+y)%2*.5,a)
    if mode == 6:
        i = x*5+(y if x%2==0 else 4-y)
        p = (t*12)%50
        a = gate(pulse(ringdist(i,p,50),2.2), .16)
        return hue(t*.12+i*.025,.95*a,w=.10*a)
    if mode == 7:
        c = int(t/2)%4
        return tuple(1. if i==c else 0. for i in range(4))
    if mode == 8:
        # Whole columns accumulate right-to-left, then clear in the SAME direction.
        step = int(t*5 + 1e-9)
        cycle, k = divmod(step, 24)
        if k == 0 or k == 23: return BLACK
        if k <= 10: on = x < k
        elif k <= 12: on = True
        else: on = x >= k-12
        return cycle_color(cycle) if on else BLACK
    if mode == 9:
        # Center pair first; expand outward. Then outer pairs turn off first.
        step = int(t*4 + 1e-9)
        cycle, k = divmod(step, 14)
        d = min(abs(x-4), abs(x-5))
        if k == 0 or k == 13: return BLACK
        if k <= 5: on = d < k
        elif k <= 7: on = True
        else: on = d < 12-k
        return cycle_color(cycle+1) if on else BLACK
    if mode == 10:
        # Top-to-bottom accumulated rows, then bottom-to-top clearing.
        cycle,k = divmod(int(t*4 + 1e-9),14)
        if k == 0 or k == 13: return BLACK
        if k <= 5: on = (ROWS-1-y) < k
        elif k <= 7: on = True
        else: on = (ROWS-1-y) < 12-k
        return cycle_color(cycle+2) if on else BLACK
    if mode == 11:
        # Two separated diagonal neon bands travelling across the matrix.
        d = ringdist(x+y*1.25,t*5,15)
        if d < 1.35: return hue(.78+t*.07, pulse(d,.9))
        d2 = ringdist(x+y*1.25,t*5-5,15)
        if d2 < 1.1: return hue(.48+t*.07,pulse(d2,.75))
        return BLACK
    if mode == 12:
        # Staggered falling droplets with a finite two-pixel tail.
        q = (6 - t*(2.6+.2*(x%3)) + x*1.6)%9 - 2
        d = y-q
        if abs(d) < .55: return hue(x*.09+t*.08,1.,.75,.22)
        if .55 <= d < 1.55: return hue(x*.09+t*.08,.50)
        if 1.55 <= d < 2.25: return hue(x*.09+t*.08,.20)
        return BLACK
    if mode == 13:
        # Wide shutters: alternating odd/even columns, clear gaps, then swap.
        cycle,k = divmod(int(t*4 + 1e-9),8)
        if k in (0,4): return BLACK
        group = 0 if k < 4 else 1
        if x%2 != group: return BLACK
        return cycle_color(cycle+group+3)
    return BLACK

class Show:
    def __init__(self, ip, universe):
        self.sock = socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        self.target = (ip,6454)
        self.universe = universe
        self.mode, self.speed, self.brightness = 8, 1., .35
        self.order = 'RGBW'  # logical channel order in the physical fixture
        self.flip = [False]*10
        self.phase = 0.
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.error = None
        self.seq = 0
        self.last_auto = None

    def packet(self,data):
        self.seq = self.seq%255+1
        return (b'Art-Net\x00'+struct.pack('<H',0x5000)+struct.pack('>H',14)
                +bytes([self.seq,0])+struct.pack('<H',self.universe)
                +struct.pack('>H',512)+data)

    def send(self,data): self.sock.sendto(self.packet(data),self.target)

    def frame(self,mode,t,brightness,order,flip):
        data = bytearray(512)
        if mode == 99:
            mode = AUTO_MODES[int(t//12)%len(AUTO_MODES)]
            t %= 12
        for x, base in enumerate(LINE_ADDR):
            for y in range(ROWS):
                c = effect(mode,x,y,t)
                # Cut very dim whole pixels in show modes (RGBW all zero).
                # Preserve the v2 scanner and exact diagnostic channel values.
                if mode in AUTO_MODES and mode != 1 and max(c)*brightness < 3/255:
                    c = BLACK
                # If bottom address is confirmed, normal is +4 per LED.
                # flip reverses the visual pattern inside the known 20-channel block.
                physical_y = 4-y if flip[x] else y
                addr = base-1+physical_y*4
                for j,ch in enumerate(order):
                    data[addr+j] = round(255*brightness*clamp(c['RGBW'.index(ch)]))
        return bytes(data)

    def run(self):
        last = time.monotonic()
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                dt = now-last
                last = now
                with self.lock:
                    self.phase += dt*self.speed
                    mode,t,b,order,flip = self.mode,self.phase,self.brightness,self.order,self.flip[:]
                self.send(self.frame(mode,t,b,order,flip))
                self.stop.wait(max(0,1/FPS-(time.monotonic()-now)))
        except Exception as e:
            self.error = e
            print('\nDMX 송신 오류:',e,flush=True)
            self.stop.set()

    def menu(self):
        print('\n========== RGBW LIGHT SHOW ==========')
        for k,v in NAMES.items(): print(f'{k:>2} : {v}')
        print('-------------------------------------')
        print('숫자 입력: 효과 변경 | + / - : 속도 조절')
        print('s 2 : 속도 2배 | b 50 : 밝기 50% | off : 소등')
        print('order GRBW : 실제 채널 순서 변경 | flip 1 : 1번 줄 상하 반전')
        print('flip all : 모든 줄 상하 반전 | status : 상태 | h : 메뉴 | q : 종료')
        print('=====================================\n')

    def command(self,cmd):
        p = cmd.lower().split()
        if not p: return True
        k = p[0]
        if k in ('q','quit','exit'): return False
        if k in ('h','help','menu'): self.menu(); return True
        with self.lock:
            if k.isdigit() and len(p)==1 and int(k) in NAMES:
                self.mode = int(k); self.phase = 0.
            elif k=='off': self.mode=0; self.phase=0.
            elif k in ('+','-'):
                self.speed = max(.1,min(5.,self.speed*(1.25 if k=='+' else .8)))
            elif k in ('s','speed') and len(p)==2:
                val = float(p[1])
                if not math.isfinite(val) or not .1<=val<=5: raise ValueError('속도: 0.1~5')
                self.speed=val
            elif k in ('b','brightness') and len(p)==2:
                val = float(p[1])
                if not math.isfinite(val) or not 0<=val<=100: raise ValueError('밝기: 0~100')
                self.brightness=val/100
            elif k=='order' and len(p)==2 and sorted(p[1].upper())==sorted('RGBW'):
                self.order=p[1].upper()
            elif k=='flip' and len(p)==2:
                if p[1]=='all': self.flip=[not a for a in self.flip]
                else:
                    n=int(p[1]);
                    if not 1<=n<=10: raise ValueError('줄 번호: 1~10')
                    self.flip[n-1]=not self.flip[n-1]
            elif k!='status': raise ValueError('명령을 확인하세요. h: 메뉴')
            print(f'효과 {self.mode}: {NAMES[self.mode]} | 속도 {self.speed:.2f}x | 밝기 {self.brightness*100:.0f}% | {self.order} | 반전 줄 {[i+1 for i,a in enumerate(self.flip) if a]}')
        return True

    def main(self):
        self.menu()
        print(f'Art-Net: {self.target[0]}:{self.target[1]} / Universe {self.universe}')
        print('V10 고대비 효과 | 초기 효과 8번, 속도 1.0배, 밝기 35% (1번 전용 속도 70%)')
        worker=threading.Thread(target=self.run,daemon=True)
        worker.start()
        try:
            while not self.stop.is_set():
                try:
                    if not self.command(input('SHOW > ')): break
                except ValueError as e: print(e)
        except (KeyboardInterrupt,EOFError): pass
        finally:
            self.stop.set(); worker.join()
            try:
                for _ in range(10):
                    self.send(bytes(512)); time.sleep(1/FPS)
            except OSError as e: print('소등 송신 오류:',e)
            finally: self.sock.close()
            print('종료: 전체 소등 패킷 송신 시도 완료')

def selftest():
    show=Show('127.0.0.1',0)
    flip=[False]*10
    try:
        assert sorted(a for base in LINE_ADDR for a in range(base,base+20))==list(range(9,209))
        for m in NAMES:
            for t in (0.,.1,1.,3.7,12.,67.,168.):
                d=show.frame(m,t,.35,'RGBW',flip)
                assert len(d)==512 and not any(d[:8]) and not any(d[208:]) and max(d)<=89
        for m in AUTO_MODES:
            lo,hi=50,0
            for i in range(360):
                d=show.frame(m,i/30,.35,'RGBW',flip)
                off=sum(not any(d[a:a+4]) for a in range(8,208,4))
                lo,hi=min(lo,off),max(hi,off)
                assert not any(d[:8]) and not any(d[208:]) and max(d)<=89
                if m not in (2,8,9,10): assert off>0,(m,i)
            assert lo<50 and hi>0,(m,lo,hi)
            print(f'Mode {m:2}: fully dark pixels {lo}~{hi} / 50')
        def columns(mode,k,freq):
            d=show.frame(mode,(k+.1)/freq,1,'RGBW',flip)
            return [x+1 for x,a in enumerate(LINE_ADDR) if any(d[a-1:a+19])]
        for k in range(24):
            expected = list(range(1,k+1)) if k<=10 else list(range(1,11)) if k<=12 else list(range(k-11,11)) if k<=22 else []
            assert columns(8,k,5)==expected,(8,k,columns(8,k,5),expected)
            expected_return = list(range(1,k+1)) if k<=10 else list(range(1,11)) if k<=12 else list(range(1,23-k)) if k<=22 else []
            assert columns(2,k,5)==expected_return,(2,k,columns(2,k,5),expected_return)
        for k in range(14):
            n=k if k<=5 else 5 if k<=7 else max(0,12-k)
            assert columns(9,k,4)==list(range(6-n,6+n)),(9,k,columns(9,k,4))
            d=show.frame(10,(k+.1)/4,1,'RGBW',flip)
            assert all(bool(any(d[a-1+y*4:a+3+y*4]))==((4-y)<n) for a in LINE_ADDR for y in range(5))
        for c in range(4):
            d=show.frame(7,2*c,1,'RGBW',flip)
            assert sum(v==255 for v in d)==50
            assert all(d[a-1+c]==255 for a in LINE_ADDR)
        assert show.frame(0,0,1,'RGBW',flip)==bytes(512)
        for i,m in enumerate(AUTO_MODES):
            assert show.frame(99,i*12+1,.35,'RGBW',flip)==show.frame(m,1,.35,'RGBW',flip)
        p=show.packet(bytes(512))
        assert len(p)==530 and p[:8]==b'Art-Net\x00' and p[8:10]==b'\x00P' and p[16:18]==b'\x02\x00'
        assert set(NAMES) == set(range(14)) | {99}
        assert set(AUTO_MODES) == set(range(1,14)) - {7}
        assert abs(AUTO_MODES.index(3)-AUTO_MODES.index(4)) > 1
        print(f'PASS: {len(AUTO_MODES)*360} animation frames, directional sequences, RGBW, auto show, exact black, ArtDmx. No network data sent.')
    finally: show.sock.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='RGBW Art-Net light show')
    parser.add_argument('--ip',default='192.168.1.100')
    parser.add_argument('--universe',type=int,default=0)
    parser.add_argument('--selftest',action='store_true')
    args=parser.parse_args()
    if not 0<=args.universe<=32767: parser.error('Universe must be 0~32767')
    if args.selftest: selftest()
    else: Show(args.ip,args.universe).main()

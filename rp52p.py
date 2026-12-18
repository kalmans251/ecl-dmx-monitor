"""RP-52P LAN protocol inferred from a single firmware build. No network on import."""
import contextlib
import ctypes as C
import ctypes.util
from functools import reduce
from operator import xor
import socket
import struct
import sys
import time

DEST = ('230.230.231.12', 52052)
TAG = b'C00604'  # observed channel tag, not a device identifier


@contextlib.contextmanager
def encoder():
    if sys.platform=='win32':
        from importlib.metadata import distribution
        folder=distribution('discord.py').locate_file('discord/bin')
        lib=C.CDLL(str(folder / ('libopus-0.x64.dll' if C.sizeof(C.c_void_p)==8 else 'libopus-0.x86.dll')))
    else: lib=C.CDLL(ctypes.util.find_library('opus'))
    lib.opus_encoder_create.restype=C.c_void_p
    err=C.c_int()
    enc=C.c_void_p(lib.opus_encoder_create(48000,1,2049,C.byref(err)))
    if not enc.value: raise RuntimeError(err.value)
    try:
        for key,val in [(4002,128000),(4006,0)]:
            if lib.opus_encoder_ctl(enc,key,val)!=0: raise RuntimeError('opus ctl')
        buf=C.create_string_buffer(320)
        def encode(pcm):
            if len(pcm)!=1920: raise ValueError('960 samples required')
            size=lib.opus_encode(enc,pcm,960,buf,320)
            if size!=320: raise RuntimeError(size)
            return buf.raw
        yield encode
    finally: lib.opus_encoder_destroy(enc)

def pack(cmd,seq,payload):
    return struct.pack('!HBHBH',cmd,seq%256,1,0,len(payload))+payload+bytes([reduce(xor,payload,0)])

def volume(seq,level):
    return pack(5,seq,bytes((8,level)))

def start(seq,level):
    return pack(0x77,seq,b'\x08'+TAG+bytes([16,level])+bytes.fromhex('00bb80100104c345'))

def stop(seq,mac):
    return pack(0x18,seq,b'\x10'+mac)

def audio(seq,frame):
    if len(frame)!=320: raise ValueError('Opus frame length')
    return pack(0x178,seq,TAG+frame)

class Link:
    """One socket owns the captured source port for both control and audio."""
    def __init__(self, pc, target, mac):
        self.pc, self.target, self.mac = pc, (target,48888), mac
        self.seq = 16
        self.sock = None
        self.monitor = None
        self.report = None
        self.last_ack = None
        self.pending = None

    def open(self):
        if self.sock is not None:
            return
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind((self.pc, 48888))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self.pc))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            s.setblocking(False)
        except OSError as exc:
            s.close()
            raise OSError(f'{self.pc}:48888 확인 · IPServer 종료 필요 ({exc})') from exc
        self.sock = s
        m = socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            m.bind(('',52074))
            group = socket.inet_aton('230.230.231.11') + socket.inet_aton(self.pc)
            m.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,group)
            m.setblocking(False)
            self.monitor = m
        except OSError:
            m.close()  # Optional telemetry, unicast ACK is still available.

    def close(self):
        for s in (self.sock,self.monitor):
            if s is not None:
                s.close()
        self.sock = self.monitor = None

    def send(self, builder, arg):
        media = builder is audio
        data = builder(self.seq,arg)
        self.sock.sendto(data,DEST if media else self.target)
        self.seq = (self.seq + (2 if media else 1)) % 256
        if not media:
            self.last_ack = None
            self.pending = data[:3]

    def poll(self):
        for s in (self.sock,self.monitor):
            if s is None:
                continue
            for _ in range(16):
                try:
                    data, src = s.recvfrom(2048)
                except BlockingIOError:
                    break
                if src[0]!=self.target[0] or len(data)<9 or reduce(xor,data[8:],0):
                    continue
                if src==self.target and data[:3]==self.pending and len(data)==9:
                    self.last_ack = data[1]
                    self.pending = None
                elif len(data)==15 and data[:2]==b'\x00\x06':
                    self.report=(time.monotonic(), data[8],data[9])
                elif len(data)==48 and data[:2]==b'\xff\xaa':
                    self.report=(time.monotonic(),data[21],data[22])

    def finish(self):
        self.send(stop,self.mac)
        until=time.monotonic()+.45
        while time.monotonic()<until:
            self.poll()
            if self.last_ack==24:
                return True
            time.sleep(.01)
        return False

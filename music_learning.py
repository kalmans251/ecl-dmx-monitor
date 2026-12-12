"""Local acoustic memory. No PCM, lyrics, titles or model weights written to disk.

Fingerprints are time-offset spectral landmarks. IDs describe observed audio
profiles, not verified songs. Predictions remain gated by live AI confidence.
"""
from collections import Counter, deque, defaultdict
from pathlib import Path
from statistics import median
import math
import queue
import sqlite3
import threading
import time
import uuid
import numpy as np

TICK=.04
MAX_SECONDS=600
MAX_PROFILES=100
MIN_VOTES=20
MIN_SPAN=40
MIN_OBSERVATIONS=2

def peak_codes(samples,rate):
    """Level-invariant quantized spectral peaks; no raw audio retained."""
    x=np.asarray(samples,dtype=np.float32)
    if len(x)<32 or float(np.sqrt(np.mean(x*x)))<.001:return ()
    mag=np.abs(np.fft.rfft((x-x.mean())*np.hanning(len(x))))
    freq=np.fft.rfftfreq(len(x),1/rate)
    inds=np.flatnonzero((mag[1:-1]>mag[:-2])&(mag[1:-1]>=mag[2:]))+1
    inds=inds[(freq[inds]>=100)&(freq[inds]<=4500)]
    if not len(inds):return ()
    selected=[]
    strongest=float(np.max(mag[inds]))
    if strongest<1e-6:return ()
    for i in inds[np.argsort(mag[inds])[::-1]]:
        if mag[i]<strongest*.13:break
        # quarter-tone spacing; separate local harmonic peaks.
        code=round(24*math.log2(float(freq[i])/55))
        if all(abs(code-p)>=3 for p in selected):selected.append(code)
        if len(selected)==3:break
    return tuple(sorted(selected))

def landmarks(history,tick,codes):
    out=[]
    for delta in (5,10):
        previous=history.get(tick-delta,())
        for a in previous[:3]:
            for b in codes[:3]:
                # Hash only two quantized frequencies and their time difference.
                out.append((f"{delta}:{a}:{b}",tick-delta))
    return out

def best_match(db,points,excluded=None):
    """Vote for a profile AND an offset; require diverse anchors over time."""
    by_hash=defaultdict(set)
    for h,t in points:by_hash[h].add(t)
    votes=defaultdict(set)
    # Bound per-search CPU/SQL cost. Deterministically distribute the
    # query across diverse hashes, preferring less repetitive landmarks.
    eligible=sorted((h,times) for h,times in by_hash.items() if len(times)<=16)
    if len(eligible)>640:
        eligible=[eligible[i*len(eligible)//640] for i in range(640)]
    for h,times in eligible:
        rows=db.execute("SELECT profile,tick FROM fingerprints WHERE hash=? LIMIT 81",(h,)).fetchall()
        if len(rows)>80:continue  # ubiquitous/repetitive landmarks have little value
        for pid,old in rows:
            if pid==excluded:continue
            for t in times:
                votes[(pid,old-t)].add(t)
    if not votes:return None
    scored=[]
    for (pid,offset),anchors in votes.items():
        if len(anchors)<8:continue
        support=set(anchors)
        for dx in (-1,1):support.update(votes.get((pid,offset+dx),()))
        if len(support)>=MIN_VOTES and max(support)-min(support)>=MIN_SPAN:
            scored.append((len(support),pid,offset))
    if not scored:return None
    scored.sort(reverse=True)
    n,pid,offset=scored[0]
    rival=max((v for v,p,o in scored[1:] if p!=pid or abs(o-offset)>2),default=0)
    if rival and n<rival*1.35:return None
    return pid,offset,n,rival

def memory_intervals(rows):
    """Use independent prior observation sessions, not repeated frames."""
    sessions=defaultdict(list)
    for run,tick,confidence in rows:
        if confidence>=.75:sessions[run].append(float(tick))
    result=[]
    for seq in sessions.values():seq.sort()
    # Candidate intervals anchored on a previous confirmed beat.
    for seq in sessions.values():
        for anchor in seq[:-1]:
            periods=[]
            for other in sessions.values():
                nearest=min(range(len(other)),key=lambda i:abs(other[i]-anchor),default=-1)
                if nearest<0 or nearest+1>=len(other) or abs(other[nearest]-anchor)>.10:continue
                gap=other[nearest+1]-other[nearest]
                if .25<=gap<=1.2:periods.append(gap)
            if len(periods)>=MIN_OBSERVATIONS and max(periods)-min(periods)<=.07:
                result.append((anchor,median(periods),len(periods),max(periods)-min(periods)))
    return tuple(result)

def blend_period(hints,position,live):
    if live is None or not .25<=live<=1.2:return None
    candidates=[h for h in hints if abs(h[0]-position)<=.10 and h[2]>=MIN_OBSERVATIONS and h[3]<=.07]
    if not candidates:return None
    anchor,period,support,spread=min(candidates,key=lambda h:abs(h[0]-position))
    if abs(period-live)>min(.06,live*.10):return None
    # Never replace the live estimate or extrapolate freely.
    return .65*live+.35*period,support

class MusicMemory:
    def __init__(self,cfg=None):
        cfg=cfg or {}
        self.enabled=bool(cfg.get("music_learning_enabled",True))
        self.path=Path(cfg.get("music_learning_db","learning/music_memory.sqlite3"))
        self.stop=threading.Event()
        self.inbox=queue.Queue(maxsize=256)
        self.lock=threading.Lock()
        self.epoch=0
        self.dropped=0
        self.snapshot_data={"status":"waiting" if self.enabled else "disabled","profiles":0,"sessions":0,"profile":None,
                            "observations":0,"matches":0,"error":"","mode":"LIVE AI","applied":0}
        self.hint=None
        self.onset_cache=None
        self.applied=0
        self.db=None
        self.capture_id=uuid.uuid4().hex

    def state(self):
        with self.lock:
            s={**self.snapshot_data,"enabled":self.enabled,"dropped":self.dropped,"applied":self.applied}
            if (self.hint is None or time.monotonic()-self.hint[0]>2.0) and (self.onset_cache is None or time.monotonic()-self.onset_cache[0]>1.5):s["mode"]="LIVE AI"
            return s

    def set_enabled(self,value):
        if type(value) is not bool:raise ValueError("학습 설정 오류")
        with self.lock:
            if self.enabled==value:return
            self.enabled=value;self.epoch+=1;self.hint=None;self.onset_cache=None
            self.snapshot_data.update(status="waiting" if value else "disabled",profile=None,observations=0,matches=0,onsets=0,mode="LIVE AI",error="")

    def enqueue(self,item):
        # No SQL, FFT or blocking queue operations on audio/inference threads.
        if not self.enabled or self.stop.is_set():return
        try:self.inbox.put_nowait((self.epoch,item))
        except queue.Full:
            with self.lock:self.dropped+=1;self.hint=None;self.onset_cache=None

    def audio(self,x,rate,generation,start):
        self.enqueue(("audio",generation,start,rate,x))

    def beat(self,generation,source,probability,downbeat):
        if probability>=.75:self.enqueue(("beat",generation,source,float(probability),bool(downbeat)))

    def onset(self,generation,source,group,strength):
        if group in (0,1,2,3,4,5) and .30<=strength<=1.:
            self.enqueue(("onset",generation,float(source),int(group),float(strength)))

    def onset_hint(self,generation,source,group,strength):
        with self.lock:
            cache=self.onset_cache
            if not self.enabled or cache is None or time.monotonic()-cache[0]>1.5 or generation!=cache[1]:return None
            _,_,offset,rows=cache
        pos=source+offset*TICK
        # One nearest observation per prior capture session. Require agreement
        # of two sessions and never synthesize a hit from memory alone.
        by_run={}
        for run,stamp,g,amp in rows:
            if g!=group or abs(stamp-pos)>.075:continue
            prev=by_run.get(run)
            if prev is None or abs(stamp-pos)<prev[0]:by_run[run]=(abs(stamp-pos),amp)
        if len(by_run)<2:return None
        strengths=[v[1] for v in by_run.values()]
        if max(strengths)-min(strengths)>.25:return None
        target=median(strengths)
        if abs(target-strength)>.30:return None
        return .65*strength+.35*target,len(by_run)

    def period_hint(self,generation,source,live):
        with self.lock:
            hint=self.hint
            if not self.enabled or hint is None or time.monotonic()-hint[0]>2.0 or generation!=hint[1]:return None
            _,_,offset,anchors=hint
            result=blend_period(anchors,source+offset*TICK,live)
            if result is not None:self.applied+=1
            return result

    def open(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path,timeout=2)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS profiles(id INTEGER PRIMARY KEY,created REAL,last_seen REAL);
        CREATE TABLE IF NOT EXISTS observations(profile INTEGER REFERENCES profiles(id) ON DELETE CASCADE,run TEXT,PRIMARY KEY(profile,run));
        CREATE TABLE IF NOT EXISTS fingerprints(hash TEXT,profile INTEGER REFERENCES profiles(id) ON DELETE CASCADE,tick INTEGER,PRIMARY KEY(hash,profile,tick));
        CREATE TABLE IF NOT EXISTS beats(profile INTEGER REFERENCES profiles(id) ON DELETE CASCADE,run TEXT,tick REAL,confidence REAL,downbeat INTEGER,PRIMARY KEY(profile,run,tick));
        CREATE INDEX IF NOT EXISTS beats_by_position ON beats(profile,tick);
        CREATE TABLE IF NOT EXISTS onsets(profile INTEGER REFERENCES profiles(id) ON DELETE CASCADE,run TEXT,tick REAL,band INTEGER,strength REAL,PRIMARY KEY(profile,run,tick,band));
        CREATE INDEX IF NOT EXISTS onsets_by_position ON onsets(profile,tick);
        """)
        self.db.commit()

    def totals(self):
        return (self.db.execute("SELECT COUNT(*) FROM profiles").fetchone()[0],
                self.db.execute("SELECT COUNT(*) FROM observations").fetchone()[0])

    def reset(self,generation=None,rate=0,start=0):
        self.generation=generation;self.rate=rate;self.expected=start
        self.buffer=np.zeros(0,dtype=np.float32);self.buffer_start=start
        self.history={};self.points=deque();self.pending_beats=deque();self.pending_onsets=deque()
        self.last_search=0.;self.profile=None;self.offset=0;self.new=False
        self.run_id=f'{self.capture_id}:{generation}';self.started=start/max(1,rate)
        self.last_match=0.;self.last_saved_tick=-1;self.suspect=False
        self.last_audio_at=0.
        with self.lock:
            self.hint=None;self.onset_cache=None
            self.snapshot_data.update(profile=None,observations=0,matches=0,onsets=0,mode="LIVE AI",status="listening" if self.enabled else "disabled")

    def enroll(self):
        db=self.db;now=time.time()
        count=db.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
        if count>=MAX_PROFILES:
            db.execute("DELETE FROM profiles WHERE id=(SELECT id FROM profiles ORDER BY last_seen LIMIT 1)")
        self.profile=db.execute("INSERT INTO profiles(created,last_seen) VALUES(?,?)",(now,now)).lastrowid
        self.offset=-round(self.started/TICK)
        self.new=True
        self.register()

    def register(self):
        self.db.execute("INSERT OR IGNORE INTO observations(profile,run) VALUES(?,?)",(self.profile,self.run_id))
        self.db.execute("UPDATE profiles SET last_seen=? WHERE id=?",(time.time(),self.profile))

    def store(self):
        if self.profile is None:return
        db=self.db
        # Only learn fingerprints for a newly enrolled continuous profile.
        # A matched profile is not extended across unknown/song-transition audio.
        if self.new:
            # Store only fully matured anchors: pairs up to 10 ticks into the
            # future must have arrived. Downsample anchors on disk, not queries.
            ready=round(self.expected/max(1,self.rate)/TICK)-13
            points=[(h,self.profile,t+self.offset) for h,t in self.points
                    if self.last_saved_tick<t<=ready and t%2==0 and 0<=t+self.offset<=MAX_SECONDS/TICK]
            db.executemany("INSERT OR IGNORE INTO fingerprints VALUES(?,?,?)",points)
            self.last_saved_tick=max(self.last_saved_tick,ready)
        while self.pending_beats:
            source,confidence,downbeat=self.pending_beats.popleft()
            pos=round((source+self.offset*TICK)*50)/50
            if 0<=pos<=MAX_SECONDS:
                db.execute("INSERT OR IGNORE INTO beats VALUES(?,?,?,?,?)",(self.profile,self.run_id,pos,confidence,int(downbeat)))
        while self.pending_onsets:
            source,group,strength=self.pending_onsets.popleft()
            pos=round((source+self.offset*TICK)*100)/100
            if 0<=pos<=MAX_SECONDS:
                db.execute('INSERT OR IGNORE INTO onsets VALUES(?,?,?,?,?)',(self.profile,self.run_id,pos,group,strength))
        db.commit()

    def publish(self,now,source,matches=0):
        db=self.db
        count,sessions=self.totals()
        observations=0;hint=None;onset_cache=None;onset_count=0
        if self.profile is not None:
            observations=db.execute("SELECT COUNT(*) FROM observations WHERE profile=?",(self.profile,)).fetchone()[0]
            onset_count=db.execute('SELECT COUNT(*) FROM onsets WHERE profile=?',(self.profile,)).fetchone()[0]
            if not self.new and now-self.last_match<=1.5 and not self.suspect:
                pos=source+self.offset*TICK
                rows=db.execute("SELECT run,tick,confidence FROM beats WHERE profile=? AND run<>? AND tick BETWEEN ? AND ?",
                                (self.profile,self.run_id,pos-2,pos+5)).fetchall()
                hints=memory_intervals(rows)
                if hints:hint=(now,self.generation,self.offset,hints)
                onset_rows=db.execute('SELECT run,tick,band,strength FROM onsets WHERE profile=? AND run<>? AND tick BETWEEN ? AND ? LIMIT 2048',(self.profile,self.run_id,pos-2,pos+3)).fetchall()
                if onset_rows:onset_cache=(now,self.generation,self.offset,tuple(onset_rows))
        with self.lock:
            if not self.enabled:return
            self.hint=hint;self.onset_cache=onset_cache
            self.snapshot_data.update(status="recording" if self.new else "matched" if self.profile is not None and not self.suspect else "listening",
                profiles=count,sessions=sessions,profile=self.profile if not self.suspect else None,
                observations=observations,matches=matches,onsets=onset_count,mode="MEMORY READY" if hint or onset_cache else "LIVE AI",error="")

    def search(self,source):
        now=time.monotonic()
        if now-self.last_search<1.:return
        self.last_search=now
        # Match only recent 6 seconds, not the entire session.
        cutoff=round((source-6)/TICK)
        recent=[(h,t) for h,t in self.points if t>=cutoff]
        if self.new:
            self.store();self.publish(now,source);return
        matched=best_match(self.db,recent) if recent else None
        matches=0
        if matched:
            pid,offset,matches,_=matched
            if self.profile!=pid or abs(self.offset-offset)>2:
                # Re-align within the same capture generation without counting
                # the same playback twice as independent evidence.
                self.pending_beats.clear();self.pending_onsets.clear()
                self.profile=pid
                self.offset=offset
                self.register()
            self.last_match=now;self.suspect=False
            self.store()
        elif self.profile is not None:
            # Do not write unaligned beats or use memory on a lost match.
            self.suspect=True;self.pending_beats.clear();self.pending_onsets.clear()
        elif source-self.started>=8 and len({t for _,t in recent})>=MIN_VOTES:
            self.enroll();self.store()
        self.publish(now,source,matches)

    def feed(self,generation,start,rate,x):
        if self.generation!=generation or self.rate!=rate or start!=self.expected:
            if getattr(self,"profile",None) is not None and (self.new or not self.suspect):self.store()
            self.reset(generation,rate,start)
        self.expected=start+len(x)
        self.last_audio_at=time.monotonic()
        self.buffer=np.concatenate((self.buffer,x))
        hop=max(1,round(rate*TICK));n=max(hop,round(rate*.096))
        while len(self.buffer)>=n:
            center=(self.buffer_start+n/2)/rate
            tick=round(center/TICK)
            codes=peak_codes(self.buffer[:n],rate)
            self.points.extend(landmarks(self.history,tick,codes))
            self.history[tick]=codes
            self.history.pop(tick-11,None)
            self.buffer=self.buffer[hop:];self.buffer_start+=hop
            while self.points and self.points[0][1]<tick-250:self.points.popleft()
        source=self.expected/rate
        # Bound a profile's duration; continuous gapless playback may contain
        # multiple songs, so do not claim verified track identity.
        if source-self.started>MAX_SECONDS:
            self.reset(generation,rate,self.expected)
            return
        self.search(source)

    def run(self):
        try:
            self.open();self.reset()
            p,s=self.totals()
            with self.lock:self.snapshot_data.update(profiles=p,sessions=s)
            active_epoch=-1
            while not self.stop.is_set() or not self.inbox.empty():
                try:epoch,item=self.inbox.get(timeout=.15)
                except queue.Empty:
                    if getattr(self,"last_audio_at",0.) and time.monotonic()-self.last_audio_at>2:
                        with self.lock:
                            self.hint=None;self.onset_cache=None
                            if self.enabled:self.snapshot_data.update(profile=None,status="listening",mode="LIVE AI",observations=0,matches=0)
                    continue
                if epoch!=self.epoch or not self.enabled:continue
                if epoch!=active_epoch:self.reset();active_epoch=epoch
                if item[0]=="audio":
                    self.feed(*item[1:])
                elif item[0]=="beat" and item[1]==self.generation:
                    self.pending_beats.append(item[2:])
                    while len(self.pending_beats)>128:self.pending_beats.popleft()
                elif item[0]=='onset' and item[1]==self.generation:
                    self.pending_onsets.append(item[2:])
                    while len(self.pending_onsets)>768:self.pending_onsets.popleft()
            if self.profile is not None and (self.new or not self.suspect):self.store()
        except Exception as e:
            with self.lock:
                self.hint=None;self.onset_cache=None;self.snapshot_data.update(status="error",error=str(e)[:180],mode="LIVE AI")
        finally:
            if self.db is not None:self.db.close()

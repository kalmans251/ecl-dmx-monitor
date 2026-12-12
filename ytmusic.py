"""Local authenticated bridge to a user-installed Chrome extension; no browser automation login."""
import math
import re
import time
import secrets
import threading
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit
from uuid import uuid4

BASE="https://music.youtube.com"
CHARTS={
    "charts":("인기차트", BASE+"/charts"),
    "explore":("둘러보기 · 최신 음악", BASE+"/explore"),
    "home":("추천 믹스", BASE+"/"),
    "library":("보관함", BASE+"/library"),
}
ACTIONS={"open","list","search","track","all","shuffle","playlist","current"}
MEDIA_ACTIONS={"play","pause","next","previous","shuffle_on","shuffle_off","shuffle_toggle","repeat_all","repeat_one","repeat_off","repeat_toggle"}
ID=re.compile(r"[A-Za-z0-9_-]{1,150}\Z")
TOKEN=re.compile(r"[0-9a-f]{32}\Z")
ROWS="ytmusic-responsive-list-item-renderer, ytmusic-two-row-item-renderer, ytmusic-playlist-panel-video-renderer"
PLAYLIST_ROWS="ytmusic-responsive-list-item-renderer"
BAR="ytmusic-player-bar"

def allowed_page(url):
    try:
        u=urlsplit(url)
        return u.scheme=="https" and u.hostname=="music.youtube.com" and not u.username and not u.password and u.port in (None,443)
    except (ValueError,TypeError):
        return False

def music_link(url):
    if not isinstance(url,str): return ""
    if url.startswith("/") and not url.startswith("//"): url=BASE+url
    if not allowed_page(url): return ""
    u=urlsplit(url); q=parse_qs(u.query)
    if u.path=="/watch" and len(q.get("v",[]))==1 and re.fullmatch(r"[A-Za-z0-9_-]{11}",q["v"][0]):
        params={"v":q["v"][0]}
        if len(q.get("list",[]))==1 and ID.fullmatch(q["list"][0]): params["list"]=q["list"][0]
        return BASE+"/watch?"+urlencode(params)
    if u.path=="/playlist" and len(q.get("list",[]))==1 and ID.fullmatch(q["list"][0]):
        return BASE+"/playlist?"+urlencode({"list":q["list"][0]})
    return ""

def cover_url(url):
    if not isinstance(url,str): return ""
    try:
        u=urlsplit(url)
        if u.scheme=="https" and u.hostname in {"i.ytimg.com","lh3.googleusercontent.com","lh3.google.com","yt3.googleusercontent.com","yt3.ggpht.com"} and not u.username and not u.password and u.port in (None,443):
            return url[:1000]
    except ValueError: pass
    return ""

def validate_request(data):
    if not isinstance(data,dict): raise ValueError("잘못된 요청")
    chart,action=data.get("chart"),data.get("action")
    if not isinstance(chart,str) or not isinstance(action,str) or chart not in CHARTS or action not in ACTIONS: raise ValueError("지원하지 않는 음악 요청")
    fields={"chart","action"}
    if action=="search":
        fields.add("query"); q=data.get("query")
        if not isinstance(q,str) or not 1<=len(q.strip())<=100: raise ValueError("검색어 1~100자 입력")
    if action=="track":
        fields.update(("song_id","catalog"))
        if not isinstance(data.get("song_id"),str) or not TOKEN.fullmatch(data["song_id"]) or not isinstance(data.get("catalog"),str) or not TOKEN.fullmatch(data["catalog"]): raise ValueError("목록을 다시 조회하세요")
    if action=="playlist":
        fields.add("url")
        u=music_link(data.get("url"))
        if not u.startswith(BASE+"/playlist?"): raise ValueError("YouTube Music 재생목록 링크를 입력하세요")
    if set(data)!=fields: raise ValueError("잘못된 요청 항목")
    return chart,action

def normalize_rows(raw):
    out=[]; seen=set()
    for row in raw:
        href=music_link(row.get("href")); title=str(row.get("title","")).strip()
        if not href or not title or href in seen: continue
        seen.add(href)
        kind="playlist" if "/playlist?" in href else "track"
        out.append({"song_id":uuid4().hex,"title":title[:200],"artist":str(row.get("artist","")).strip()[:200],
                    "album":"","cover":cover_url(row.get("cover")),"rank":None,"kind":kind,"playable":True,"href":href})
        if len(out)>=100: break
    return out


def bridge_token(root):
    path=Path(root)/".music-bridge-token"
    if path.exists():
        token=path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{43}",token): return token
        raise ValueError("Invalid .music-bridge-token; delete locally to regenerate")
    token=secrets.token_urlsafe(32)
    with path.open("x",encoding="utf-8") as handle: handle.write(token+"\n")
    return token

def clean_state(data):
    if not isinstance(data,dict): return {"error":"YouTube Music 탭 연결 대기"}
    out={"app":"YouTube Music"}
    for k in ("title","artist","album","error","playlist_title","extension_version"):
        v=data.get(k)
        if isinstance(v,str): out[k]=v[:200]
    out["tab_ready"]=data.get("tab_ready") is True or ("tab_ready" not in data and not out.get("error"))
    out["state"]=data.get("state") if data.get("state") in ("PLAYING","PAUSED","BUFFERING","AD","UNKNOWN") else "UNKNOWN"
    for k in ("position","duration"):
        v=data.get(k)
        out[k]=float(v) if type(v) in (int,float) and math.isfinite(v) and 0<=v<=864000 else 0
    caps=data.get("capabilities")
    out["capabilities"]={k:isinstance(caps,dict) and caps.get(k) is True for k in MEDIA_ACTIONS}
    out["page_type"]=data.get("page_type") if data.get("page_type") in ("playlist","watch","other") else None
    out["shuffle"]=data.get("shuffle") if type(data.get("shuffle")) is bool else None
    out["repeat"]=data.get("repeat") if data.get("repeat") in ("off","all","one") else None
    return out

class YouTubeMusic:
    def __init__(self, root):
        self.token=bridge_token(root)
        self.lock=threading.Lock()
        self.request_lock=threading.Lock()
        self.closed=False
        self.snapshot={"error":"Chrome 확장 연결 대기"}
        self.last_seen=0.
        self.pending=None
        self.catalog=""
        self.catalog_chart=None
        self.songs=[]
        self.playlist=""

    def state(self):
        with self.lock:
            fresh=time.monotonic()-self.last_seen<45 and bool(self.last_seen)
            p=self.pending
            request={"stage":"idle"} if not p else {"stage":"executing" if p["sent"] else "queued","action":p["command"]["action"],"remaining_s":max(0,round(p["deadline"]-time.monotonic(),1))}
            if not fresh: return {"error":"Chrome 확장 연결 대기: YouTube Music 탭과 확장 설정 확인","bridge_connected":False,"request":request}
            return {**self.snapshot,"bridge_connected":True,"request":request}

    def poll(self, data):
        if not isinstance(data,dict) or set(data)!={"state"}: raise ValueError("Invalid bridge poll")
        with self.lock:
            self.snapshot=clean_state(data["state"]); self.last_seen=time.monotonic()
            p=self.pending
            if self.closed or not p or p["sent"] or time.monotonic()>=p["deadline"]: return {"command":None}
            p["sent"]=True
            p["delivery"].set()
            return {"command":{"id":p["id"],"expires":time.time()+max(0,p["deadline"]-time.monotonic()),**p["command"]}}

    def complete(self,data):
        if not isinstance(data,dict) or set(data)!={"id","result"} or not isinstance(data["result"],dict): raise ValueError("Invalid bridge completion")
        with self.lock:
            p=self.pending
            if not p or not p["sent"] or p["id"]!=data["id"] or p["event"].is_set() or time.monotonic()>=p["deadline"]: return {"accepted":False}
            result=data["result"]
            if isinstance(result.get("state"),dict):
                self.snapshot=clean_state({**result["state"],"tab_ready":True}); self.last_seen=time.monotonic()
            p["result"]=result; p["event"].set()
            return {"accepted":True}

    def _request(self, command):
        with self.lock:
            if self.closed or not self.last_seen or time.monotonic()-self.last_seen>=45: raise RuntimeError("Chrome 확장 미연결: 일반 Chrome에서 YouTube Music을 열고 확장을 연결하세요")
            if self.pending: raise RuntimeError("이전 음악 명령 처리 중")
            timeout=12 if command["action"] in ("current","transport") else 35
            p={"id":uuid4().hex,"command":command,"event":threading.Event(),"delivery":threading.Event(),"deadline":time.monotonic()+timeout,"sent":False,"result":None}
            self.pending=p
        try:
            if not p["delivery"].wait(5):
                with self.lock:
                    if not p["sent"]:
                        if self.pending is p: self.pending=None
                        raise RuntimeError("Chrome 확장이 5초 내 명령을 받지 못했습니다. 확장 1.2.2 및 모니터링 탭 새로고침 확인")
            if not p["event"].wait(max(0,p["deadline"]-time.monotonic())) or p["result"] is None:
                raise RuntimeError("Chrome 명령 응답 시간 초과: 실제 재생 상태를 확인하세요. 자동 재시도하지 않습니다.")
            result=p["result"]
            if result.get("ok") is not True: raise RuntimeError(str(result.get("error","Chrome 명령 실패"))[:200])
            return result
        finally:
            with self.lock:
                if self.pending is p: self.pending=None

    def submit(self,data):
        chart,action=validate_request(data); name,url=CHARTS[chart]
        if not self.request_lock.acquire(blocking=False): raise RuntimeError("이전 음악 명령 처리 중")
        try:
            if action=="current":
                result=self._request({"action":"current"})
                return {"chart":chart,"name":"현재 재생 탭","status":"connected","message":str(result.get("message","음악 탭 연결"))[:200]}
            if action in ("list","search","playlist","open"):
                if action=="search": url=BASE+"/search?"+urlencode({"q":data["query"].strip()}); name="검색 결과"
                elif action=="playlist": url=music_link(data["url"]); name="선택한 재생목록"
                result=self._request({"action":"open" if action=="open" else "list","url":url})
                self.catalog=""; self.songs=[]; self.playlist=""
                if action=="open": return {"chart":chart,"name":name,"status":"opened","message":"일반 Chrome 공식 창에서 로그인/계정을 확인하세요"}
                return self._listed(chart,name,result)
            if action=="track":
                if data["catalog"]!=self.catalog or chart!=self.catalog_chart: raise RuntimeError("목록이 변경되었습니다. 다시 조회하세요")
                item=next((s for s in self.songs if s["song_id"]==data["song_id"]),None)
                if item is None: raise RuntimeError("목록에 없는 곡입니다")
                if item["kind"]=="playlist":
                    return self._listed(chart,item["title"],self._request({"action":"list","url":item["href"]}))
                link=item["href"]
                if self.playlist and "list=" not in link: link+="&"+urlencode({"list":parse_qs(urlsplit(self.playlist).query)["list"][0]})
                self._request({"action":"track","url":link})
            else:
                if chart!=self.catalog_chart or not self.playlist: raise RuntimeError("먼저 재생목록을 선택하세요")
                self._request({"action":action,"url":self.playlist})
            return {"chart":chart,"name":name,"status":"requested","message":"공식 플레이어 재생 요청 · 실제 상태 확인"}
        finally: self.request_lock.release()

    def _listed(self,chart,name,result):
        rows=result.get("rows")
        if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows): raise RuntimeError("곡 목록 형식 오류")
        self.songs=normalize_rows(rows[:300])
        if not self.songs: raise RuntimeError("표시할 곡/재생목록을 찾지 못했습니다")
        self.catalog=uuid4().hex; self.catalog_chart=chart
        self.playlist=music_link(result.get("url",""))
        if not self.playlist.startswith(BASE+"/playlist?"): self.playlist=""
        return {"chart":chart,"name":name,"status":"listed","songs":[{k:v for k,v in s.items() if k!="href"} for s in self.songs],"catalog":self.catalog,"playlist":bool(self.playlist),"message":f"{len(self.songs)}개 조회"}

    def transport(self,action):
        if action not in MEDIA_ACTIONS: raise ValueError("지원하지 않는 음악 명령")
        if not self.request_lock.acquire(blocking=False): raise RuntimeError("이전 음악 명령 처리 중")
        try:
            result=self._request({"action":"transport","media":action})
            return {**self.state(),"command_message":str(result.get("message") or "플레이어 명령 요청 완료")[:200]}
        finally: self.request_lock.release()

    def close(self):
        with self.lock:
            self.closed=True
            if self.pending: self.pending["delivery"].set(); self.pending["event"].set()

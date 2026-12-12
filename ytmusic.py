"""YouTube Music control via the official visible web player; no extraction of streams."""
import math
import re
import time
from concurrent.futures import Future, TimeoutError
from pathlib import Path
from queue import Queue, Empty, Full
from threading import Thread, Lock
from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit
from uuid import uuid4

BASE="https://music.youtube.com"
CHARTS={
    "charts":("인기차트", BASE+"/charts"),
    "explore":("둘러보기 · 최신 음악", BASE+"/explore"),
    "home":("추천 믹스", BASE+"/"),
    "library":("보관함", BASE+"/library"),
}
ACTIONS={"open","list","search","track","all","shuffle","playlist"}
MEDIA_ACTIONS={"play","pause","next","previous","shuffle_on","shuffle_off","repeat_all","repeat_off"}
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

def read_rows(page):
    # Only read rendered public/user-authorized UI, not internal API responses.
    page.locator(ROWS).first.wait_for(state="attached",timeout=12000)
    # Lazy list pages may load more as the operator scrolls; cap work to 100 visible items.
    for _ in range(6):
        n=page.locator(ROWS).count()
        if n>=100: break
        try: page.locator(ROWS).last.scroll_into_view_if_needed(timeout=1500)
        except Exception: break
        page.wait_for_timeout(250)
        if page.locator(ROWS).count()==n: break
    raw=page.locator(ROWS).evaluate_all(r"""rows=>rows.map(row=>{
      const txt=e=>e?.textContent.trim()||'';
      const title=row.querySelector('.title a, .title yt-formatted-string, .title, .flex-column:first-child a, yt-formatted-string.flex-column:first-child');
      const links=[...row.querySelectorAll('a[href]')];
      const a=(title?.matches('a[href]')?title:null)||title?.querySelector('a[href]')||links.find(e=>e.getAttribute('href')?.startsWith('watch?')||e.getAttribute('href')?.startsWith('/watch?')||e.getAttribute('href')?.startsWith('playlist?')||e.getAttribute('href')?.startsWith('/playlist?'));
      const img=row.querySelector('ytmusic-thumbnail-renderer img, img');
      const subtitle=row.querySelector('.subtitle,.secondary-flex-columns,.flex-column:nth-child(2),.byline');
      return {href:a?.href||'',title:txt(title)||txt(a),artist:txt(subtitle),cover:img?.currentSrc||img?.src||''};
    })""")
    return normalize_rows(raw)

def click_first(page, selectors):
    for selector in selectors:
        loc=page.locator(selector)
        for i in range(min(loc.count(),8)):
            el=loc.nth(i)
            if el.is_visible() and el.is_enabled():
                el.click(timeout=4000)
                return
    raise RuntimeError("공식 플레이어의 해당 버튼을 찾을 수 없습니다")

def player_state(page):
    if page is None or page.is_closed() or not allowed_page(page.url): return {"error":"YouTube Music 재생 대기"}
    d=page.evaluate(r"""()=> {
      const bar=document.querySelector('ytmusic-player-bar');
      const v=document.querySelector('video.html5-main-video')||document.querySelector('video');
      const md=navigator.mediaSession?.metadata;
      const text=(s)=>bar?.querySelector(s)?.textContent.trim()||'';
      const visible=e=>!!e&&e.getClientRects().length>0;
      const controls={};
      for(const [k,s] of Object.entries({play:'#play-pause-button',pause:'#play-pause-button',next:'.next-button',previous:'.previous-button'})){
        const e=bar?.querySelector(s);controls[k]=visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true';
      }
      // Some layouts place repeat/shuffle controls in the queue; use explicit state only.
      const sh=bar?.querySelector('.shuffle'),rep=bar?.querySelector('.repeat');
      const shPressed=sh?.getAttribute('aria-pressed');
      const repLabel=(rep?.getAttribute('aria-label')||rep?.getAttribute('title')||'').toLowerCase();
      controls.shuffle_on=controls.shuffle_off=visible(sh)&&(shPressed==='true'||shPressed==='false');
      controls.repeat_all=controls.repeat_off=visible(rep)&&/repeat|반복/.test(repLabel);
      return {title:md?.title||text('.title'),artist:md?.artist||text('.byline'),album:md?.album||'',
        state:v?(v.paused?'PAUSED':v.readyState<3?'BUFFERING':'PLAYING'):'UNKNOWN',
        position:v&&Number.isFinite(v.currentTime)?v.currentTime:0,duration:v&&Number.isFinite(v.duration)?v.duration:0,
        capabilities:controls,ad:!!document.querySelector('.ad-showing')};
    }""")
    d["app"]="YouTube Music"
    if d.pop("ad",False):
        d["state"]="AD"; d["title"]="광고 재생 중"; d["artist"]=""
    if not d.get("title"): d["state"]="UNKNOWN"
    return d

def control_player(page,action):
    before=player_state(page)
    if before.get("error"): raise RuntimeError(before["error"])
    caps=before.get("capabilities",{})
    if not caps.get(action): raise RuntimeError("현재 플레이어에서 지원하지 않는 명령")
    if action in ("play","pause"):
        target="PLAYING" if action=="play" else "PAUSED"
        if before["state"]==target: return before
        # Avoid toggling an unknown state in the wrong direction.
        if before["state"] not in ("PLAYING","PAUSED","BUFFERING"): raise RuntimeError("재생 상태 확인 후 다시 시도하세요")
        click_first(page,[BAR+" #play-pause-button"])
    elif action in ("next","previous"):
        click_first(page,[BAR+(" .next-button" if action=="next" else " .previous-button")])
    elif action.startswith("shuffle"):
        el=page.locator(BAR+" .shuffle").first
        pressed=el.get_attribute("aria-pressed",timeout=2000)
        desired="true" if action=="shuffle_on" else "false"
        if pressed!=desired: el.click(timeout=4000)
    elif action.startswith("repeat"):
        # Labels vary by language/site version; only change when the mode is identifiable.
        el=page.locator(BAR+" .repeat").first
        desired="all" if action=="repeat_all" else "off"
        def mode():
            label=(el.get_attribute("aria-label",timeout=2000) or el.get_attribute("title",timeout=2000) or "").lower()
            if any(v in label for v in ("repeat one","repeat song","한 곡 반복","한곡 반복","한 곡만 반복")): return "one"
            if any(v in label for v in ("repeat all","repeat playlist","전체 반복","재생목록 반복")): return "all"
            if any(v in label for v in ("repeat off","반복 사용 안 함","반복 해제","반복 안 함")): return "off"
            return None
        for _ in range(3):
            current=mode()
            if current==desired: break
            if current is None: raise RuntimeError("반복 상태를 판별할 수 없습니다. 공식 플레이어에서 설정하세요")
            el.click(timeout=4000); page.wait_for_timeout(200)
        if mode()!=desired: raise RuntimeError("반복 설정 확인 실패")
    page.wait_for_timeout(150)
    return player_state(page)

class YouTubeMusic:
    def __init__(self,profile):
        self.profile=str(Path(profile).resolve()); self.queue=Queue(maxsize=1)
        self.lock=Lock(); self.thread=None; self.closed=False
        self.snapshot={"error":"YouTube Music 재생 대기"}; self.snapshot_time=0

    def state(self):
        with self.lock:
            if time.monotonic()-self.snapshot_time>5: return {"error":"YouTube Music 재생 상태 대기"}
            return dict(self.snapshot)

    def publish(self,page):
        try: s=player_state(page)
        except Exception: s={"error":"YouTube Music 재생 상태 확인 불가"}
        with self.lock: self.snapshot=s; self.snapshot_time=time.monotonic()

    def submit(self,data):
        validate_request(data); return self.enqueue(dict(data))

    def transport(self,action):
        if action not in MEDIA_ACTIONS: raise ValueError("지원하지 않는 음악 명령")
        with self.lock:
            if self.thread is None or not self.thread.is_alive(): raise RuntimeError("먼저 음악을 재생하세요")
        return self.enqueue({"transport":action})

    def enqueue(self,data):
        with self.lock:
            if self.closed: raise RuntimeError("음악 브라우저 종료 중")
            if self.thread is None or not self.thread.is_alive():
                self.thread=Thread(target=self.run,daemon=True); self.thread.start()
            future=Future()
            try: self.queue.put_nowait((data,future))
            except Full: raise RuntimeError("이전 음악 요청 처리 중")
        try: return future.result(timeout=65)
        except TimeoutError:
            future.cancel(); raise RuntimeError("응답 시간 초과: 실제 재생 상태를 확인하세요")

    def run(self):
        context=pw=browse=player=None; catalog=""; catalog_chart=None; songs=[]; playlist=""; last=0
        try:
            while not self.closed:
                try: data,future=self.queue.get(timeout=.25)
                except Empty:
                    if player is not None and not player.is_closed():
                        try: player.wait_for_timeout(25)
                        except Exception: pass
                    if time.monotonic()-last>.7: self.publish(player); last=time.monotonic()
                    continue
                if not future.set_running_or_notify_cancel(): continue
                try:
                    if "transport" in data:
                        result=control_player(player,data["transport"]); self.publish(player)
                        future.set_result(result); continue
                    chart,action=validate_request(data); name,url=CHARTS[chart]
                    if pw is None:
                        from playwright.sync_api import sync_playwright
                        pw=sync_playwright().start()
                    if context is None or not context.pages:
                        if context is not None:
                            try: context.close()
                            except Exception: pass
                        context=pw.chromium.launch_persistent_context(self.profile,channel="chrome",headless=False,chromium_sandbox=True,viewport=None,timeout=15000)
                        browse=context.pages[0] if context.pages else context.new_page()
                        player=None; catalog=""; songs=[]; playlist=""
                    if browse is None or browse.is_closed():
                        browse=context.new_page(); catalog=""; songs=[]; playlist=""
                    result={"chart":chart,"name":name,"status":"opened","message":"공식 YouTube Music 창에서 로그인하세요"}
                    def list_at(link,label):
                        nonlocal songs,catalog,catalog_chart,playlist
                        browse.goto(link,wait_until="domcontentloaded",timeout=15000)
                        if not allowed_page(browse.url): raise RuntimeError("공식 창에서 로그인 또는 지역 설정을 확인하세요")
                        songs=read_rows(browse)
                        if not songs: raise RuntimeError("곡/재생목록을 찾지 못했습니다. 공식 창에서 확인하세요")
                        catalog=uuid4().hex; catalog_chart=chart
                        playlist=music_link(browse.url)
                        if not playlist.startswith(BASE+"/playlist?"): playlist=""
                        result.update(name=label,status="listed",songs=[{k:v for k,v in s.items() if k!="href"} for s in songs],catalog=catalog,playlist=bool(playlist),message=f"{len(songs)}개 조회")
                    if action=="open":
                        # Keep the existing player tab untouched.
                        browse.goto(url,wait_until="domcontentloaded",timeout=15000); browse.bring_to_front()
                        catalog=""; songs=[]; playlist=""
                    elif action=="list":
                        catalog=""; songs=[]; playlist=""; list_at(url,name)
                    elif action=="search":
                        catalog=""; songs=[]; playlist=""
                        list_at(BASE+"/search?"+urlencode({"q":data["query"].strip()}),"검색 결과")
                    elif action=="playlist":
                        catalog=""; songs=[]; playlist=""
                        list_at(music_link(data["url"]),"선택한 재생목록")
                    elif action=="track":
                        if catalog!=data["catalog"] or chart!=catalog_chart: raise RuntimeError("목록이 변경되었습니다. 다시 조회하세요")
                        item=next((s for s in songs if s["song_id"]==data["song_id"]),None)
                        if not item: raise RuntimeError("목록에 없는 곡입니다")
                        if item["kind"]=="playlist":
                            list_at(item["href"],item["title"])
                        else:
                            if player is None or player.is_closed(): player=context.new_page()
                            link=item["href"]
                            if playlist and "list=" not in link: link+="&"+urlencode({"list":parse_qs(urlsplit(playlist).query)["list"][0]})
                            player.goto(link,wait_until="domcontentloaded",timeout=15000)
                            result.update(status="requested",message="선택 곡 재생 요청 · 실제 재생 상태 확인")
                    else:
                        if chart!=catalog_chart or not playlist: raise RuntimeError("먼저 인기차트 또는 검색에서 재생목록을 선택하세요")
                        if player is None or player.is_closed(): player=context.new_page()
                        player.goto(playlist,wait_until="domcontentloaded",timeout=15000)
                        if not allowed_page(player.url): raise RuntimeError("공식 창에서 로그인 상태를 확인하세요")
                        if action=="all":
                            click_first(player,["ytmusic-responsive-header-renderer ytmusic-play-button-renderer", "ytmusic-detail-header-renderer ytmusic-play-button-renderer", "ytmusic-responsive-header-renderer button[aria-label='Play']", "ytmusic-responsive-header-renderer button[aria-label='재생']", "ytmusic-responsive-header-renderer yt-button-shape button[aria-label='Play']", "ytmusic-responsive-header-renderer yt-button-shape button[aria-label='재생']"])
                        else:
                            click_first(player,["ytmusic-responsive-header-renderer button[aria-label*='Shuffle' i]", "ytmusic-responsive-header-renderer button[aria-label*='셔플']", "ytmusic-responsive-header-renderer button[aria-label*='무작위']", "ytmusic-detail-header-renderer button[aria-label*='Shuffle' i]", "ytmusic-detail-header-renderer button[aria-label*='셔플']"])
                        result.update(status="requested",message="재생목록 재생 요청 · 실제 재생 상태 확인")
                    self.publish(player); future.set_result(result)
                except RuntimeError as e: future.set_exception(e)
                except Exception: future.set_exception(RuntimeError("YouTube Music 연결/제어 실패: Chrome, 로그인, 공식 페이지의 버튼을 확인하세요"))
        finally:
            if context is not None:
                try: context.close()
                except Exception: pass
            if pw is not None:
                try: pw.stop()
                except Exception: pass

    def close(self): self.closed=True

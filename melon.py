"""Operate the official Melon pages via a persistent, visible Edge session."""
from concurrent.futures import Future, TimeoutError
from pathlib import Path
from queue import Queue, Empty, Full
from threading import Thread, Lock
from urllib.parse import urlsplit, urlencode
from uuid import uuid4
import re

CHARTS = {
    "top100": ("TOP100", "https://www.melon.com/chart/"),
    "hot100": ("HOT100", "https://www.melon.com/chart/hot100/"),
    "daily": ("일간 차트", "https://www.melon.com/chart/day/"),
    "weekly": ("주간 차트", "https://www.melon.com/chart/week/"),
    "new": ("최신 음악", "https://www.melon.com/new/index.htm"),
    "my": ("내 플레이리스트", "https://www.melon.com/"),
}
ACTIONS = {"open", "all", "shuffle", "list", "search", "track"}
SONG_ID = re.compile(r"[0-9]{1,16}\Z")
TOKEN = re.compile(r"[0-9a-f]{32}\Z")
ROW_SELECTOR = "tr[data-song-no], tr.lst50, tr.lst100, tr:has(input[name=input_check])"

def validate_request(data):
    if not isinstance(data, dict):
        raise ValueError("잘못된 요청")
    chart, action = data.get("chart"), data.get("action")
    if not isinstance(chart,str) or not isinstance(action,str) or chart not in CHARTS or action not in ACTIONS:
        raise ValueError("지원하지 않는 차트/동작")
    fields = {"chart", "action"}
    if action == "search":
        fields.add("query")
        q = data.get("query")
        if not isinstance(q,str) or not 1 <= len(q.strip()) <= 100:
            raise ValueError("검색어 1~100자 입력")
    if action == "track":
        fields.update(("song_id", "catalog"))
        if not isinstance(data.get("song_id"),str) or not SONG_ID.fullmatch(data["song_id"]):
            raise ValueError("곡 ID 오류")
        if not isinstance(data.get("catalog"),str) or not TOKEN.fullmatch(data["catalog"]):
            raise ValueError("목록을 다시 조회하세요")
    if set(data) != fields:
        raise ValueError("잘못된 요청 항목")
    if chart == "my" and action not in ("open","search"):
        raise ValueError("마이뮤직에서 직접 재생목록을 선택하세요")
    return chart, action

def allowed_page(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.hostname == "www.melon.com" and not u.username and not u.password and u.port in (None,443)

def cover_url(url):
    if not isinstance(url,str):
        return ""
    if url.startswith("//"):
        url = "https:" + url
    try:
        u=urlsplit(url)
        if u.scheme=="https" and u.hostname in ("cdnimg.melon.co.kr","cdnimg.melon.com") and not u.username and not u.password and u.port in (None,443):
            return url[:1000]
    except ValueError:
        pass
    return ""

def normalize_rows(raw):
    songs=[]; seen=set()
    for row in raw:
        sid=str(row.get("song_id",""))
        title=str(row.get("title","")).strip()
        if not SONG_ID.fullmatch(sid) or not title or sid in seen:
            continue
        seen.add(sid)
        rank=str(row.get("rank","")).strip()
        songs.append({"song_id":sid,"rank":int(rank) if rank.isdigit() and len(rank)<5 else None,
                      "title":title[:200],"artist":str(row.get("artist","")).strip()[:200],
                      "album":str(row.get("album","")).strip()[:200],"cover":cover_url(row.get("cover","")),
                      "playable":row.get("playable") is True})
        if len(songs)>=100: break
    return songs

def read_rows(page):
    page.locator(ROW_SELECTOR).first.wait_for(state="attached",timeout=7000)
    raw=page.locator(ROW_SELECTOR).evaluate_all(r"""rows=>rows.map(row=>{
      const txt=(s)=>row.querySelector(s)?.textContent.trim()||'';
      const song=row.querySelector('.rank01 a,.rank01');
      const artists=[...row.querySelectorAll('.rank02 > a,.rank02 > span > a')].map(a=>a.textContent.trim()).filter(Boolean);
      const img=row.querySelector('a.image_typeAll img,a.image_typeAll2 img,img[src*="/album/"]');
      const play=row.querySelector('button.play,button[title="듣기"],a[title$=" 재생"].btn,.rank01 a[title$=" 재생"]');
      return {song_id:row.dataset.songNo||row.querySelector('input[name=input_check]')?.value||row.querySelector('button[data-song-no]')?.dataset.songNo||'',
        rank:txt('.rank'),title:song?.textContent.trim()||'',artist:[...new Set(artists)].join(', ')||txt('.rank02'),album:txt('.rank03'),
        cover:img?.getAttribute('src')||img?.getAttribute('data-src')||'',playable:!!play};
    })""")
    return normalize_rows(raw)

def select_track(page, song_id):
    # Never synthesize a song ID playback endpoint. Click the matching public row.
    rows=page.locator(ROW_SELECTOR).filter(has=page.locator(f'input[name="input_check"][value="{song_id}"]'))
    direct=page.locator(f'tr[data-song-no="{song_id}"]')
    row=direct if direct.count()==1 else rows
    if row.count()!=1:
        raise RuntimeError("곡 목록이 변경되었습니다. 다시 조회하세요")
    button=row.locator('button.play,button[title="듣기"],a[title$=" 재생"].btn,.rank01 a[title$=" 재생"]').first
    button.wait_for(state="visible",timeout=4000)
    button.click(timeout=5000)

def click_chart(page,action):
    label="전체듣기" if action=="all" else "셔플듣기"
    candidates=page.get_by_text(label,exact=True).and_(page.locator(":visible"))
    if candidates.count()==0:
        candidates=page.locator(f'button[title="{label}"]:visible,a[title="{label}"]:visible')
    if candidates.count()==0:
        raise RuntimeError(label+" 버튼을 찾지 못했습니다. 공식 창에서 확인하세요")
    candidates.first.click(timeout=5000)
    return label

class MelonBrowser:
    def __init__(self,profile):
        self.profile=str(Path(profile).resolve()); self.queue=Queue(maxsize=1)
        self.lock=Lock(); self.thread=None; self.closed=False

    def submit(self,data):
        chart,action=validate_request(data)
        with self.lock:
            if self.closed: raise RuntimeError("음악 브라우저 종료 중")
            if self.thread is None or not self.thread.is_alive():
                self.thread=Thread(target=self.run,daemon=True); self.thread.start()
            future=Future()
            try: self.queue.put_nowait((dict(data),future))
            except Full: raise RuntimeError("이전 차트 요청 처리 중")
        try: return future.result(timeout=60)
        except TimeoutError:
            future.cancel()
            raise RuntimeError("응답 시간 초과: 실제 재생 여부를 먼저 확인하세요")

    def run(self):
        context=pw=page=None; catalog=""; catalog_chart=None; songs=[]
        try:
            while not self.closed:
                try: data,future=self.queue.get(timeout=.25)
                except Empty:
                    # Pump Playwright events while idle so the visible player remains responsive.
                    if page is not None and not page.is_closed():
                        try: page.wait_for_timeout(25)
                        except Exception: pass
                    continue
                if not future.set_running_or_notify_cancel(): continue
                chart,action=validate_request(data); name,url=CHARTS[chart]
                try:
                    if pw is None:
                        from playwright.sync_api import sync_playwright
                        pw=sync_playwright().start()
                    if context is None or not context.pages:
                        if context is not None:
                            try: context.close()
                            except Exception: pass
                        context=pw.chromium.launch_persistent_context(self.profile,channel="msedge",headless=False,viewport=None,timeout=15000)
                        page=None; catalog=""; songs=[]
                    if page is None or page.is_closed():
                        page=context.new_page(); catalog=""; songs=[]
                    result={"chart":chart,"name":name,"status":"opened","message":"공식 멜론 창에서 로그인하세요"}
                    if action=="track":
                        if not allowed_page(page.url) or data["catalog"]!=catalog or chart!=catalog_chart or not any(s["song_id"]==data["song_id"] and s["playable"] for s in songs):
                            raise RuntimeError("목록이 변경되었습니다. 다시 조회하세요")
                        select_track(page,data["song_id"])
                        result.update(status="requested",message="선택 곡 재생 요청 · 실제 재생 상태 확인")
                    else:
                        catalog=""; songs=[]
                        if action=="search":
                            url="https://www.melon.com/search/song/index.htm?"+urlencode({"q":data["query"].strip()})
                            result["name"]="검색 결과"
                        page.goto(url,wait_until="domcontentloaded",timeout=15000)
                        if action=="open":
                            page.bring_to_front()
                            if chart=="my": result["message"]="마이뮤직에서 재생목록을 직접 선택하세요"
                        else:
                            if not allowed_page(page.url):
                                raise RuntimeError("멜론 공식 창에서 로그인/이용권을 확인하세요")
                            if action in ("list","search"):
                                songs=read_rows(page)
                                if not songs: raise RuntimeError("표시할 곡을 찾지 못했습니다. 공식 창을 확인하세요")
                                catalog=uuid4().hex; catalog_chart=chart
                                result.update(status="listed",songs=songs,catalog=catalog,message=f"{len(songs)}곡 조회 완료")
                            elif action in ("all","shuffle"):
                                label=click_chart(page,action)
                                result.update(status="requested",message=label+" 요청 · 실제 재생 상태 확인")
                    future.set_result(result)
                except RuntimeError as e:
                    future.set_exception(e)
                except Exception:
                    future.set_exception(RuntimeError("멜론 페이지 연결/제어 실패: Edge, 로그인, 이용권, 공식 페이지를 확인하세요"))
        finally:
            if context is not None:
                try: context.close()
                except Exception: pass
            if pw is not None:
                try: pw.stop()
                except Exception: pass
    def close(self):
        self.closed=True

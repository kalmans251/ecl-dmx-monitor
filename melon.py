"""Visible, user-authorized Melon browser controls; no private API or credential handling."""
from concurrent.futures import Future, TimeoutError
from pathlib import Path
from queue import Queue, Empty, Full
from threading import Thread, Lock
from urllib.parse import urlsplit

CHARTS = {
    "top100": ("TOP100", "https://www.melon.com/chart/"),
    "hot100": ("HOT100", "https://www.melon.com/chart/hot100/"),
    "daily": ("일간 차트", "https://www.melon.com/chart/day/"),
    "weekly": ("주간 차트", "https://www.melon.com/chart/week/"),
    "new": ("최신 음악", "https://www.melon.com/new/index.htm"),
    "my": ("내 플레이리스트", "https://www.melon.com/"),
}
ACTIONS = {"open", "all", "shuffle"}

def validate_request(data):
    if not isinstance(data, dict) or set(data) != {"chart", "action"}:
        raise ValueError("차트와 동작을 선택하세요")
    chart, action = data["chart"], data["action"]
    if not isinstance(chart, str) or not isinstance(action, str) or chart not in CHARTS or action not in ACTIONS:
        raise ValueError("지원하지 않는 차트/동작")
    if chart == "my" and action != "open":
        raise ValueError("마이뮤직에서 직접 재생목록을 선택하세요")
    return chart, action

def allowed_page(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.hostname == "www.melon.com"

class MelonBrowser:
    def __init__(self, profile):
        self.profile = str(Path(profile).resolve())
        self.queue = Queue(maxsize=1)
        self.lock = Lock()
        self.thread = None
        self.closed = False

    def submit(self, data):
        chart, action = validate_request(data)
        with self.lock:
            if self.closed:
                raise RuntimeError("음악 브라우저 종료 중")
            if self.thread is None or not self.thread.is_alive():
                self.thread = Thread(target=self.run, daemon=True)
                self.thread.start()
            future = Future()
            try:
                self.queue.put_nowait((chart, action, future))
            except Full:
                raise RuntimeError("이전 차트 요청 처리 중")
        try:
            return future.result(timeout=45)
        except TimeoutError:
            future.cancel()
            raise RuntimeError("응답 시간 초과: 멜론 창에서 재생 여부 확인 후 다시 요청하세요")

    def run(self):
        # Playwright objects stay on a single owning thread.
        context = None
        pw = None
        chart_page = None
        try:
            while not self.closed:
                try:
                    chart, action, future = self.queue.get(timeout=.5)
                except Empty:
                    continue
                if not future.set_running_or_notify_cancel():
                    continue
                try:
                    if pw is None:
                        from playwright.sync_api import sync_playwright
                        pw = sync_playwright().start()
                    if context is None or not context.pages:
                        if context is not None:
                            try: context.close()
                            except Exception: pass
                        context = pw.chromium.launch_persistent_context(
                            self.profile, channel="msedge", headless=False,
                            viewport=None, timeout=15000)
                        chart_page = None
                    if chart_page is None or chart_page.is_closed():
                        chart_page = context.new_page()
                    name, url = CHARTS[chart]
                    chart_page.goto(url, wait_until="domcontentloaded", timeout=15000)
                    chart_page.bring_to_front()
                    result = {"chart": chart, "name": name, "status": "opened",
                              "message": "멜론 창에서 로그인 후 재생하세요"}
                    if chart == "my":
                        result["message"] = "멜론 창에서 마이뮤직 → 플레이리스트 선택"
                    elif action != "open":
                        if not allowed_page(chart_page.url):
                            result["message"] = "로그인/이용권 확인 후 다시 시도하세요"
                        else:
                            label = "전체듣기" if action == "all" else "셔플듣기"
                            # Use only the public, visible chart UI. Never call private playback endpoints.
                            # Some pages do not offer these buttons; leave the page open for manual use.
                            candidates = chart_page.get_by_text(label, exact=True)
                            candidates.first.wait_for(state="visible", timeout=5000)
                            candidates.first.click(timeout=5000)
                            result["status"] = "requested"
                            result["message"] = label + " 클릭 요청 완료 · 실제 재생/로그인/이용권은 멜론 창에서 확인"
                    future.set_result(result)
                except Exception:
                    # No automatic retries: a click may already have happened.
                    if context is None:
                        msg = "멜론 전용 Edge 창 실행 실패: Edge 및 playwright 설치 확인"
                    else:
                        msg = "차트 자동 재생 확인 불가: 멜론 창에서 로그인 또는 전체듣기/셔플듣기를 직접 실행하세요"
                    future.set_exception(RuntimeError(msg))
        finally:
            if context is not None:
                try: context.close()
                except Exception: pass
            if pw is not None:
                try: pw.stop()
                except Exception: pass

    def close(self):
        self.closed = True

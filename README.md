# ECL DMX Monitor

Windows 10/11 현장 PC 한 대에서 DMX, 음악, CCTV를 통합 관리하는 경량 로컬 웹 앱. 기존 `ecl_project/monitoring-server`의 네온 블루/다크 네이비 디자인 언어를 승계하여 별도로 재구성. Java, DB, MediaMTX, 클라우드 불필요.

## Windows 실행 (Python 3.11/3.12 64-bit 권장)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config.example.json config.json
.\.venv\Scripts\python.exe server.py --simulate
```

브라우저에서 http://127.0.0.1:8080 접속. `--simulate`는 실제 UDP 전송을 차단하지만 화면, 오디오, CCTV 제어는 실행한다. 실제 조명은 `--simulate` 없이 실행. 기존 V10 콘솔을 종료하고 **하나의 DMX 송신기만** 실행한다. 시작은 전체 소등, 기본 35%, 종료 시 전체 소등 패킷 전송(강제 종료/전원 단절 시 보장되지 않음). 컨버터 DMX Hold 설정을 운영 상황에 맞게 검토.

## CCTV (TP-Link VIGI)

기본 IP는 `192.168.1.60`, 사용자 이름은 `admin`, RTSP 포트는 554, 고화질 경로는 `/stream1`이다. TP-Link 공식 안내: https://www.tp-link.com/kr/support/faq/4201/

기존 PC에서 `git pull origin main` 후 `python server.py`를 실행하면 카메라 비밀번호가 없는 경우 콘솔에서 최초 한 번 입력을 요청한다. 입력값은 화면에 표시하지 않으며 Git에서 제외된 로컬 `config.json`에 평문으로 저장한다. 해당 PC의 파일 접근 권한을 보호한다. Enter로 건너뛸 수 있다. 비밀번호를 변경하려면 `python server.py --camera-setup`을 실행한다.

기존 `camera_url`이 비어 있지 않으면 우선 사용한다. 직접 URL 입력 대신 로컬 `camera_password` 또는 환경변수 `ECL_CAMERA_PASSWORD`를 사용할 수 있다. 저화질 영상은 `camera_stream`을 `stream2`로 바꾼다. 기존 설정 파일은 삭제하거나 덮어쓸 필요가 없다. 실제 비밀번호가 포함된 설정 파일을 Git에 올리지 않는다.

OpenCV/FFmpeg가 RTSP를 받아 JPEG로 변환하고 브라우저가 최신 영상만 읽는다. 약 8~10 FPS, 최대 가로 1280px. 연결에 실패하면 카메라의 RTSP 포트와 실제 카메라 계정을 확인한다. 영상은 녹화하지 않는다.

## 음악 (YouTube Music)

1. Google Chrome 설치, `python -m pip install -r requirements.txt` 후 서버 실행.
2. **YouTube Music 로그인 / 창 열기**로 공식 웹 플레이어에서 로그인한다. Google 로그인 보안 정책이 자동화 브라우저를 거부할 수 있으며 이 경우 로그인 우회는 하지 않는다. 공식 창에서 로그인 또는 계정 확인이 필요하다.
3. 인기차트, 둘러보기, 추천 믹스, 보관함에서 표시되는 곡/재생목록을 조회한다. 인기차트 지역은 공식 YouTube Music 창의 지역 선택을 따른다. 목록에 재생목록이 나타나면 **열기**로 곡을 조회한다. 또는 공식 YouTube Music 재생목록 공유 URL을 입력한다. 곡명/가수 검색과 개별 재생 요청을 지원한다. 목록 번호는 표시 순서이며 공식 순위로 간주하지 않는다. 최대 100개, 동적 목록/지역/로그인/DOM에 따라 일부만 표시될 수 있다.
4. 재생목록 선택 이후 **전체듣기 / 셔플듣기**를 요청한다. 공식 버튼을 찾지 못하면 공식 창에서 직접 재생해야 한다. 목록 탐색 탭과 재생 탭은 분리되어 있어 검색 중 음악을 유지하는 구조다.
5. 재생/일시정지/이전/다음/셔플/반복은 전용 YouTube Music 플레이어의 UI에서 지원되는 상태에만 요청한다. 재생 상태는 실제 HTML 미디어 및 Media Session 정보를 바탕으로 표시한다. 광고/로그인/이용권/지역 제한은 우회하지 않는다. 클릭 성공은 재생 성공이 아니다.
6. 음악 연동 199를 선택하거나 자동 EQ 체크박스를 켜면 재생 요청 후 음악 자동 쇼를 선택한다. 무음이면 소등된다. CCTV 및 기존 DMX 효과는 유지한다.

로그인 프로필 `.ytmusic-chrome-profile/`은 Git 제외. 이전 멜론/Edge 프로필은 사용하지 않으며 삭제하지 않는다. Chrome에서는 최초 Google 로그인이 다시 필요하다. 음원 다운로드, 비공개 API, 광고 제거, DRM 우회는 사용하지 않는다. 서버가 종료되면 전용 브라우저도 종료될 수 있다. PC 출력 볼륨은 기본 출력 장치 전체 볼륨이며 WASAPI 분석은 다른 앱 소리도 포함한다. YouTube Music Premium 등 필요한 이용 조건을 확인한다. 실제 Windows 및 사이트 UI 호환성은 현장 테스트 필요. AI 박자 추적은 이번 변경에 포함되지 않는다.

## 네트워크 및 안전

기본 로컬 브라우저 전용. 다른 내부 PC에서 보려면 `host`를 현장 PC의 LAN IP 또는 `0.0.0.0`으로 바꾸고 24자 이상의 무작위 `access_token`을 설정, 방화벽에서 해당 사설망만 허용. 브라우저의 접근 토큰 버튼으로 입력. HTTP이므로 신뢰할 수 있는 격리된 내부망 전용; 인터넷 노출 금지. LAN 상에서는 토큰과 영상이 암호화되지 않는다. 웹에 표시되는 LED는 실제 UDP 송신 프레임이며 기기 수신 확인은 아님. IP 192.168.1.100, UDP 6454, Universe 0. 주소는 우측부터 [89,129,9,169,49,149,29,69,109,189], 아래에서 위로 +4.

## 확인

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_monitor.py
```

실기기 검증: 일반 쇼 → 전체 소등 → YouTube Music 재생 → EQ 101 → 무음 소등 → CCTV URL → 음악 제어. Windows 미디어 API 및 실제 카메라/DMX는 현장 테스트 필요.

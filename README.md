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

## 음악

### 모니터링 화면에서 멜론 제어

1. Microsoft Edge 설치, `python -m pip install -r requirements.txt` 후 서버 시작.
2. **멜론 로그인 / 창 열기**로 공식 로그인 및 이용권 확인 (최초 또는 세션 만료 시 직접 수행). 전용 Edge 창은 닫지 않고 최소화할 수 있다.
3. 모니터링의 TOP100/HOT100/일간/주간/최신 음악 선택 시 실제 공개 곡 목록을 조회한다. 목록 새로고침, 곡명·가수 검색, 개별 ▶ 재생, 전체듣기/셔플듣기를 요청할 수 있다. 조회는 현재 페이지에 보이는 최대 100곡이며 최신 음악/검색은 첫 페이지 기준이다. 목록이 변경되면 다시 조회해야 한다. 내 플레이리스트는 공식 창 마이뮤직에서 직접 선택한다.
4. 자동 클릭은 재생 성공을 보장하지 않는다. 현재 재생곡/재생 상태/이전·다음/반복/셔플은 Windows Media Session에서 실제 제공하는 정보 및 기능에 따른다. 멜론 로그인·이용권·페이지 변경·미디어 세션 미지원 시 공식 창을 직접 조작해야 할 수 있다.
5. 음악 연동 199 또는 자동 쇼 체크박스를 사용하면 재생 요청 후 음악 LED 모드를 선택한다. 체크는 기본 해제 상태이며 재생 요청의 성공 확인과 별개다. 무음 시 소등. 일반 모드 및 CCTV는 기존 유지.

로그인 프로필 `.melon-profile/`은 Git 제외되며 보호가 필요하다. 비밀번호를 모니터링이 직접 수집하지 않는다. 공식 웹페이지의 보이는 버튼만 클릭하고 외부 스트리밍 API, 로그인 우회, 음원 다운로드는 사용하지 않는다. 사이트 DOM 변경 또는 미지원 페이지에서 곡 목록/재생 요청이 실패할 수 있다. 앨범 이미지는 멜론 CDN에서 불러온다. 서버 종료 시 전용 브라우저도 종료될 수 있다. 장시간 운영 중에는 서버를 계속 실행한다.

PC 출력 볼륨은 기본 출력 장치 전체 볼륨이고 WASAPI는 혼합 오디오를 분석한다. 보호 오디오는 제한될 수 있다. 조명 설정 저장/적용과 차트 선택은 브라우저 로컬 저장소를 사용한다. 기본적으로 Windows 현재 미디어 세션을 제어하므로 다른 음악 앱을 종료하거나 `media_app_filter`로 앱 ID를 제한한다. 실제 Windows, 멜론 로그인/곡 재생/미디어 제어, 각 차트 DOM 호환성은 현장 확인 필요.

## 네트워크 및 안전

기본 로컬 브라우저 전용. 다른 내부 PC에서 보려면 `host`를 현장 PC의 LAN IP 또는 `0.0.0.0`으로 바꾸고 24자 이상의 무작위 `access_token`을 설정, 방화벽에서 해당 사설망만 허용. 브라우저의 접근 토큰 버튼으로 입력. HTTP이므로 신뢰할 수 있는 격리된 내부망 전용; 인터넷 노출 금지. LAN 상에서는 토큰과 영상이 암호화되지 않는다. 웹에 표시되는 LED는 실제 UDP 송신 프레임이며 기기 수신 확인은 아님. IP 192.168.1.100, UDP 6454, Universe 0. 주소는 우측부터 [89,129,9,169,49,149,29,69,109,189], 아래에서 위로 +4.

## 확인

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_monitor.py
```

실기기 검증: 일반 쇼 → 전체 소등 → 멜론 음악 재생 → EQ 101 → 무음 소등 → CCTV URL → 음악 제어. Windows 미디어 API 및 실제 카메라/DMX는 현장 테스트 필요.

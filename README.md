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

### 멜론 차트 연동

`python -m pip install -r requirements.txt` 실행 후 Microsoft Edge가 설치된 Windows PC에서 서버를 시작한다. 음악 플레이어의 TOP100/HOT100/일간/주간/최신 음악/내 플레이리스트를 선택하고 **차트 열기 / 로그인**을 누르면 현장 PC에 전용 Edge 창이 열린다. 최초 로그인 및 스트리밍 이용권 확인은 사용자가 멜론 화면에서 직접 수행한다. 로그인 세션은 Git 제외된 `.melon-profile/`에 보관되며 보호가 필요하다. **전체듣기 / 셔플듣기**는 공식 페이지의 보이는 버튼을 클릭하는 방식이다. 페이지에 버튼이 없거나 사이트가 변경되면 직접 멜론 창에서 재생해야 한다. 내 플레이리스트는 멜론 홈의 마이뮤직에서 직접 선택한다. 자동 클릭 성공은 재생 성공을 보장하지 않는다. 실제 음원 재생은 플레이어와 이용권에 의존한다. 재생 확인 후 음악 연동 199를 선택하면 기존 FFT 쇼가 자동 순환하며 무음 시 소등된다. 전체 반복과 셔플 명령은 Windows 미디어 세션이 지원할 때만 활성화된다. 서버 종료 시 전용 Edge 창도 종료될 수 있으므로 장시간 운영은 서버와 브라우저를 계속 실행한다. 외부 재생 API나 로그인 우회는 사용하지 않는다. 조명 설정 저장/적용은 브라우저 로컬 저장소에 보관하며 서버 재시작 시 자동 점등하지 않는다.


멜론 PC 플레이어를 먼저 실행하고 정상 재생. Windows 미디어 세션을 제공하는 플레이어에 한해 재생/일시정지/이전/다음 및 곡 정보가 동작한다. 기본은 Windows의 현재 미디어 세션이며 `media_app_filter`로 앱 ID의 일부를 지정하여 제어 대상을 제한 가능. 미지원 멜론 버전의 곡 검색/선택이나 로그인 자동화는 구현하지 않았다. 볼륨은 PC 기본 출력 장치의 전체 볼륨. WASAPI 루프백으로 기본 출력의 **혼합 오디오**를 분석하므로 다른 앱 소리도 포함되며 보호 오디오는 제한될 수 있다. 음악을 녹음/저장하지 않는다. 음악 모드 101~106, 199는 10밴드 FFT를 사용하며 무음/오디오 데이터 만료 시 소등. 일반 모드 1~13과 99는 V10 원본 유지(7번은 자동 쇼 제외).

## 네트워크 및 안전

기본 로컬 브라우저 전용. 다른 내부 PC에서 보려면 `host`를 현장 PC의 LAN IP 또는 `0.0.0.0`으로 바꾸고 24자 이상의 무작위 `access_token`을 설정, 방화벽에서 해당 사설망만 허용. 브라우저의 접근 토큰 버튼으로 입력. HTTP이므로 신뢰할 수 있는 격리된 내부망 전용; 인터넷 노출 금지. LAN 상에서는 토큰과 영상이 암호화되지 않는다. 웹에 표시되는 LED는 실제 UDP 송신 프레임이며 기기 수신 확인은 아님. IP 192.168.1.100, UDP 6454, Universe 0. 주소는 우측부터 [89,129,9,169,49,149,29,69,109,189], 아래에서 위로 +4.

## 확인

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_monitor.py
```

실기기 검증: 일반 쇼 → 전체 소등 → 멜론 음악 재생 → EQ 101 → 무음 소등 → CCTV URL → 음악 제어. Windows 미디어 API 및 실제 카메라/DMX는 현장 테스트 필요.

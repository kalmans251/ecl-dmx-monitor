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

## CCTV

IP `192.168.1.60`만 확인되어 있으므로 RTSP 경로/계정은 확정되지 않았다. VLC에서 실제 RTSP URL을 먼저 확인한 뒤 `config.json`의 `camera_url`에 입력한다. 예: `rtsp://USER:PASSWORD@192.168.1.60:554/실제경로` (예시일 뿐, 제조사 경로 확인 필요). URL의 특수 문자는 percent encoding. 설정 파일은 Git에 올리지 않는다. OpenCV/FFmpeg가 RTSP를 받아 JPEG로 변환하고 브라우저가 최신 영상만 읽는다. 약 8~10 FPS, 최대 가로 1280px; 지연은 카메라와 PC에 따라 다름. 영상 녹화하지 않음. 카메라 IP와 같은 네트워크에서 접속 가능해야 함.

## 음악

멜론 PC 플레이어를 먼저 실행하고 정상 재생. Windows 미디어 세션을 제공하는 플레이어에 한해 재생/일시정지/이전/다음 및 곡 정보가 동작한다. 기본은 Windows의 현재 미디어 세션이며 `media_app_filter`로 앱 ID의 일부를 지정하여 제어 대상을 제한 가능. 미지원 멜론 버전의 곡 검색/선택이나 로그인 자동화는 구현하지 않았다. 볼륨은 PC 기본 출력 장치의 전체 볼륨. WASAPI 루프백으로 기본 출력의 **혼합 오디오**를 분석하므로 다른 앱 소리도 포함되며 보호 오디오는 제한될 수 있다. 음악을 녹음/저장하지 않는다. 음악 모드 101~106, 199는 10밴드 FFT를 사용하며 무음/오디오 데이터 만료 시 소등. 일반 모드 1~13과 99는 V10 원본 유지(7번은 자동 쇼 제외).

## 네트워크 및 안전

기본 로컬 브라우저 전용. 다른 내부 PC에서 보려면 `host`를 현장 PC의 LAN IP 또는 `0.0.0.0`으로 바꾸고 24자 이상의 무작위 `access_token`을 설정, 방화벽에서 해당 사설망만 허용. 브라우저의 접근 토큰 버튼으로 입력. HTTP이므로 신뢰할 수 있는 격리된 내부망 전용; 인터넷 노출 금지. LAN 상에서는 토큰과 영상이 암호화되지 않는다. 웹에 표시되는 LED는 실제 UDP 송신 프레임이며 기기 수신 확인은 아님. IP 192.168.1.100, UDP 6454, Universe 0. 주소는 우측부터 [89,129,9,169,49,149,29,69,109,189], 아래에서 위로 +4.

## 확인

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_monitor.py
```

실기기 검증: 일반 쇼 → 전체 소등 → 멜론 음악 재생 → EQ 101 → 무음 소등 → CCTV URL → 음악 제어. Windows 미디어 API 및 실제 카메라/DMX는 현장 테스트 필요.

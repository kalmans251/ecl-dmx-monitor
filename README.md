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

## 음악 (멜론 Windows PC 플레이어 · Python UI Automation)

GSMTC가 현장 PC에서 시간 초과되고 기존 PowerShell UIA 진단이 JSON을 반환하지 않아 기본 경로를 Python pywinauto UI Automation으로 변경했다. PowerShell 실행 정책을 변경하지 않는다. 멜론을 로그인하고 TOP100을 재생한 상태에서 실행한다.

```powershell
python -m pip install -r requirements.txt
python -u melon_desktop.py
python server.py
```

진단은 유일한 표시된 Melon Player.exe 창과 접근성 버튼 이름/ID/Invoke 지원을 조회한다. 멜론 창 하위의 Melon Player.exe 프로세스 소속 버튼만 사용한다. 유일한 활성 버튼에만 Invoke를 실행한다. 실제 재생은 현장 검증 필요. 재생 상태는 단독 재생/일시정지 버튼으로 추정하며 자동 운용은 아직 비활성이다. 셔플/반복/탐색은 아직 지원하지 않는다. UIA 조회/명령은 별도 프로세스에서 10초 제한, 오류 시 창 제목만 표시한다. 현장 v6 결과에서 오른쪽에 셔플 / 이전곡 / 일시정지 / 다음곡 / 반복 사용 안함, 변경 / 볼륨의 6개 버튼이 확인되었다. v7은 전체 버튼을 검색하고 이 순서와 같은 줄, 유사한 크기/간격을 만족하는 유일한 그룹만 선택한다. 고정 좌표 클릭, WM_APPCOMMAND는 사용하지 않는다. 셔플/반복은 1회 전환 버튼이며 상태를 읽을 수 없는 경우 미확인으로 표시한다. 재생/일시정지 상태는 버튼 이름에서 추정한다. 시험은 python melon_desktop.py --test-action pause 및 play를 각각 명시적으로 실행하거나 모니터링에서 조작한다. 서버는 15초 UIA 제한을 적용한다. 실제 음악 재생과 중지는 현장 검증 필요. 멜론 창을 화면에 복원하고 로그인/재생 상태에서 `python melon_transport_scan.py`를 실행하면 하단 버튼 및 음악 관련 접근성 요소만 읽어 출력한다(25초 제한). 실제 위치는 진단용이며 마우스 좌표 클릭에 사용하지 않는다. v5 진단은 Button뿐 아니라 전체 접근성 트리 및 빈 트리의 RawView를 조회한다. 정확한 이름을 가진 활성 Button/Custom의 Invoke만 허용한다. 별도 수동 시험으로 모든 다른 미디어 앱을 닫은 후 `python melon_command_test.py pause --confirm`, `python melon_command_test.py play --confirm`을 각각 한 번 실행할 수 있다. Windows WM_APPCOMMAND를 멜론 창에 전달하지만 처리되지 않은 메시지가 셸로 전달될 수 있다. 실제 멜론 재생 상태를 직접 확인한다. 시험 명령은 서버에서 사용하지 않으며 자동 재시도/자동 운용을 활성화하지 않는다. 기존 PowerShell 오류 확인은 `python melon_desktop.py --legacy-check`로 stderr까지 출력한다. 상업용 재생 및 분석 권한은 별도 확인한다.

### v8 빠른 멜론 제어

서버 실행 동안 Python UIA 작업 프로세스를 유지하며 이전에 확인한 6개 버튼의 접근성 객체를 재사용한다. 매번 2,000개 이상의 요소를 다시 검색하지 않는다. 재생/정지 버튼이 바뀌면 이전 버튼의 부모 영역부터 다시 탐색하고 필요할 때만 전체 검색한다. 창/프로세스/버튼 상태를 다시 검사하고 오류 시 재탐색한다. Invoke 결과가 불확실할 때 명령을 자동 재실행하지 않는다. 상태 조회는 약 0.5초 간격(조회 소요시간 별도), 명령 직후에는 즉시 조회를 깨운다. 명령 대기 중 신규 상태 조회를 피한다. 실제 명령 및 조회 소요 시간을 모니터링에 표시한다. 초기 탐색과 멜론 자체 버퍼링은 별도이며 실제 Windows 환경에서의 지연 개선량은 측정이 필요하다.

### 통합 대시보드 및 멜론 재생목록

가사 없이 다크 그레이/그린 대시보드로 구성한다. 실제 CCTV 1대, DMX 50 RGBW, 기존 FFT/AI 및 설정을 유지한다. 재생목록은 확인된 UIA 컨테이너 list-tab-content-song에서 읽으며 12초 간격(조회 시간 별도)으로 별도 프로세스에서 갱신한다. 목록은 표시 전용이며 임의의 곡 선택은 아직 지원하지 않는다. 가수명을 분리할 근거가 없는 경우 원본 레이블 및 미확인 표시를 사용한다. 멜론 창이 전면에 있고 작은 앨범 이미지 요소가 안전하게 확인될 때만 로컬 썸네일을 읽고 동일 레이블로 재사용한다. 이미지가 없으면 음표 아이콘을 사용한다. 전체 화면 저장, 외부 전송, 음원 추출은 하지 않는다. 재생 시간은 확인된 값이 있을 때만 표시하며 아직 UIA 시간값/탐색을 지원하지 않는다. 기존 재생 제어 캐시 경로는 유지한다. 실제 Windows 목록 구조와 앨범 이미지 캡처는 현장 확인 필요. `python melon_queue.py`로 읽기 전용 목록 진단 가능.

## AI 박자 추적 (선택 설치)

Beat This! Live (CPJKU, ISMIR 2026) 공식 학습 체크포인트를 사용하는 실시간 rolling-window 신경망 연동이다. 소스: https://github.com/CPJKU/beat_this_live (MIT). 기존 FFT는 그대로 동작하고, AI가 설치되지 않아도 일반 서버를 실행할 수 있다.

Windows 64-bit Python 3.11/3.12 권장. CPU 설치:

```powershell
python -m pip install -r requirements-ai.txt --extra-index-url https://download.pytorch.org/whl/cpu
New-Item -ItemType Directory -Force models
```


공식 학습 가중치 다운로드: https://cloud.cp.jku.at/index.php/s/xe57reQoRJzrw9N
공식 폴더에서 **beat_this_live.ckpt** (Large/Zero가 아닌 기본 Live)를 받아 프로젝트의 models/beat_this_live.ckpt로 저장한다. 모델은 Git에 올리지 않는다. 신뢰된 공식 파일만 사용한다. Linux PosixPath 메타데이터는 읽기 전용 PurePosixPath로 제한 허용한다. weights_only=True는 유지한다. 다른 타입에서 거부되면 안전 검사를 해제하지 않고 호환성을 확인한다.

실제 모델 초기화 및 추론 확인:

```powershell
python beat_ai.py
python server.py
```


음악을 재생하고 AI 박자 탭에서 201~208 또는 299 선택. 299는 검출된 마디 8개마다 효과 전환, 첫 downbeat 전에는 32개 검출 박자를 기준으로 한다. BPM은 최근 실제 검출 간격의 중앙값 추정치이고 마디/박자 번호는 모델 downbeat 이벤트에서 계산한다(4/4 고정 가정 없음). 205는 박자 기반 펄스이지 드럼 분리가 아니다. 207은 기존 FFT와 결합한다. 무음/오디오 만료/모델 오류/지연 시 AI 모드는 완전 소등한다. 재생 자동 쇼 체크박스로 199 또는 299 선택 가능.

기본 CPU 2스레드, 3초 이하 rolling window, 50Hz 모델 프레임, 오디오 수집 1024샘플(FFT는 4096샘플 모아서 분석). 실제 추론 속도는 PC에 따라 달라진다. 상태 slow는 추론 시간이 길어 오래된 박자를 버린 경우이다. 지연 수치는 캡처 종료시각 기준의 소프트웨어 추정값이며 스피커/DMX 실제 종단 지연 측정은 아니다. CUDA 장치와 호환 PyTorch 설치가 확인된 경우 config.json에서 beat_ai_device를 cuda로 변경 가능. 비활성화는 beat_ai_enabled=false. AI 모델은 아직 현장 PC에서 검증되지 않았고, 드럼 stem 분리 및 킥/스네어/하이햇 분류는 구현하지 않았다.


### AI 점등 지연 보정

기본적으로 AI가 확인한 최근 3~4개 박자 간격이 안정되면 한 박자 앞을 예상한다. 실제 모델 결과가 들어오면 다시 보정하며, 같은 박자가 맞으면 펄스를 다시 시작하지 않는다. 무음/오디오 만료/추론 오류일 때 예측도 정지하고, 확인된 박자 없이 계속 재생하는 메트로놈은 사용하지 않는다. 예측은 실제 AI 검출/마디 판정과 구분하며 BPM이나 마디 수를 예측으로 증가시키지 않는다.

모니터링 AI 패널에서 **다음 박자 예측**을 켜고 **AI 점등 타이밍**을 조절한다. 수동 기본 +40 ms, 범위 -100~+150 ms. 자동 보정은 아래 절차 참조. 양수는 예측된 박자보다 먼저 DMX를 전송하며 음원 출력 지연 및 장치 응답 보정용이다. 불안정한 박자/첫 박자는 검출 후 점등하므로 이 값이 적용되지 않는다. 예측 중에도 DMX는 기존 30 FPS이고 속도 슬라이더는 음악의 BPM을 바꾸지 않는다. 조명 설정 저장 버튼으로 브라우저에 저장할 수 있으며 서버 시작 기본값은 로컬 config.json의 beat_ai_predict 및 beat_ai_lead_ms로 변경한다. 모델 자체의 물리 지연과 실제 장치 동기화는 현장 측정이 필요하다.

### 자동 동기화 및 신규 조명

자동 타이밍 보정은 기본 ON. AI 확정 박자 간격으로 다음 박자 시점을 예약하고, 실제 검출이 도착할 때 위상 오차의 65%를 반영하여 다음 예약을 갱신한다. 안정된 간격이 없으면 검출 후 점등한다. 예약된 펄스의 시간을 고정하여 보정값 변경으로 이미 발생한 펄스를 되풀이하지 않는다. 자동 선행값은 실제 DMX 프레임 간격의 절반 + PortAudio 보고 입력 지연(최대 40ms) + 설정 가능한 장치 지연 추정치(기본 20ms)를 사용한다. 실제 스피커/LED 물리 지연을 측정하는 기능은 아니며, 모니터링에서 자동 보정을 끄면 기존 수동 -100~+150ms 조절을 사용할 수 있다. `beat_ai_auto_sync` 및 `beat_ai_device_delay_ms`로 시작 설정 변경 가능. 모니터링에서 적용 보정값 및 예측 위상 오차 확인 가능.

- 107 가로 EQ: 하단부터 저음→고음의 5개 대역(기존 10밴드 2개씩 묶음), 각 행이 물리 좌측에서 우측으로 0~10개 점등. 무음 시 소등.
- 208 AI 밝기 펄스: 모든 50개 LED의 백색 W 채널만 동일하게 켜졌다 감쇠하며 박자 사이 완전히 소등. RGB 값은 항상 0. 기존 밝기 제한을 적용한다.
- 199와 299 자동 쇼 끝에 각각 107과 208을 추가한다. 기존 개별 효과 번호와 일반 조명은 변경하지 않는다.

### FFT 스펙트럼 + AI 밝기 하이브리드

- 209: 101번 세로 10밴드 FFT의 모양/색상을 유지하며 AI 박자로 전체 밝기만 제어.
- 210: 107번 좌→우 가로 5밴드 FFT의 모양/색상을 유지하며 AI 박자로 전체 밝기만 제어.
- 기본 밝기 엔벨로프 30%, 검출/예측 박자에 100%, 이후 220ms에 걸쳐 30%로 감쇠. 기존 밝기 슬라이더는 최대 출력 제한(예: 50% 설정 시 15~50%). 색상과 점등 길이는 FFT에서만 결정한다.
- AI 미설치/오류/미확정 박자에는 30% 밝기의 FFT만 표시하며 가짜 박자를 만들지 않는다. 기존 AI 단독 모드의 소등 정책은 그대로 유지한다. FFT 무음/입력 만료 시 두 신규 모드도 완전 소등. 299 자동 쇼에 209, 210을 추가했다.
- 기존 207은 박자 사이 완전히 꺼지는 펄스형 하이브리드이고, 209/210은 박자 사이에도 스펙트럼을 유지한다.

## 네트워크 및 안전

기본 로컬 브라우저 전용. 다른 내부 PC에서 보려면 `host`를 현장 PC의 LAN IP 또는 `0.0.0.0`으로 바꾸고 24자 이상의 무작위 `access_token`을 설정, 방화벽에서 해당 사설망만 허용. 브라우저의 접근 토큰 버튼으로 입력. HTTP이므로 신뢰할 수 있는 격리된 내부망 전용; 인터넷 노출 금지. LAN 상에서는 토큰과 영상이 암호화되지 않는다. 웹에 표시되는 LED는 실제 UDP 송신 프레임이며 기기 수신 확인은 아님. IP 192.168.1.100, UDP 6454, Universe 0. 주소는 우측부터 [89,129,9,169,49,149,29,69,109,189], 아래에서 위로 +4.

## 확인

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_monitor.py
```

실기기 검증: 일반 쇼 → 전체 소등 → YouTube Music 재생 → EQ 101 → 무음 소등 → CCTV URL → 음악 제어. Windows 미디어 API 및 실제 카메라/DMX는 현장 테스트 필요.


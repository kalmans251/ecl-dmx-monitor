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

## 독립 음악 재생 및 자동 운전

음악 검색/선택/재생은 멜론 등 외부 PC 플레이어에서 직접 수행한다. 서버는 더 이상 멜론 UI Automation, GSMTC, 재생목록, 앨범 이미지 또는 미디어 명령 API를 실행하지 않는다. 기존 진단 파일은 이력용으로 남아 있지만 실행 경로에서 제외했다. Windows 기본 오디오 출력의 FFT/Beat This! 분석은 유지된다. 음악 재생 라이선스는 별도로 확인한다.

새 다크 그레이/그린 2×2 웹 대시보드에는 CCTV, DMX LED, AI/FFT, AUTO OPERATION이 있다. 실제 CCTV 1대, 50 RGBW 픽셀, 200 채널, 설정된 유니버스 값을 사용한다. DMX 상태는 UDP 송신 상태이며 수신 장치 응답 확인이 아니다.

자동 운전은 기본 OFF, 수동 활성 상태, 조명 모드는 기존과 동일하게 0(소등)으로 시작한다. 먼저 원하는 LED 모드와 밝기를 선택한다. 수동 슬립은 선택한 LED 모드를 기억한 채 0 프레임 송신 및 Windows 기본 출력 음소거를 적용하며, 수동 활성으로 복귀하면 기존 모드/음량 설정을 유지한다. 자동 운전을 켜면 기본 2초 연속 사람 감지 후 활성, 60초 연속 미감지 후 슬립이다. 설정 변경은 실행 중 메모리에 적용한다. 자동 모드에서 영상 또는 감지 결과가 끊기면 전환 타이머를 초기화하고 이전 운전 상태를 유지한다. 슬립 중에도 카메라, 사람 감지, FFT/AI 분석은 실행된다(출력 음소거 시 오디오 신호가 없을 수 있음). PC 절전이나 플레이어 재생 중지는 실행하지 않는다. 수동 활성/슬립 버튼은 자동 모드를 끈다. 기존 사용자가 이미 음소거한 출력은 강제로 해제하지 않으며 프로그램이 적용한 음소거만 정상 종료/활성 전환 시 복원한다. 강제 종료/전원 차단 시 복원 보장 없음.

사람 감지는 기존 OpenCV의 기본 HOG 사람 검출기를 별도 스레드에서 저해상도 영상으로 약 0.8초 간격 실행한다. 추가 모델 다운로드가 필요 없으나 야간, 부분 가림, 작은 인물 등에서는 오검출/미검출 가능성이 크다. 실제 설치 장소에서 검증하기 전에는 자동 운전을 상시 사용하지 않는다. 기능은 조명/음악 편의 제어용이며 안전/보안 기능이 아니다. 자동 운전 상태 및 실제 Windows 음소거/DMX 출력은 현장 시험 필요. `--simulate`는 DMX만 차단하므로 수동/자동 슬립에서 PC 음소거는 실제로 적용될 수 있다.

## 난간 실시간 LED / FFT 128 대역

DMX 미리보기는 실제 Art-Net 송신 프레임을 읽어 물리 배열 기준 좌측 10번~우측 1번, 각 5개(RGBW)로 표시한다. 화면상 주소 순서는 기존 LINE_ADDR 그대로이며 위에서 아래로 높은 주소에서 낮은 주소로 배치한다. 색은 RGBW 수치를 RGB로 합산한 화면 근사이며 실제 광학 색/광량과 물리적인 난간 형상은 현장에 따라 다를 수 있다. 기존 150ms 상태 폴링 대신 인증된 /api/live NDJSON 스트림으로 30Hz 목표 프레임을 전달하고, 브라우저는 최신 프레임만 렌더한다. 수신 FPS는 브라우저 관측값이며 실제 난간의 물리 점등 지연은 계측하지 않는다. 전체 상태는 500ms 간격, CCTV는 기존 주기를 유지한다.

WASAPI FFT는 4096 샘플 Hann 창, 1024 샘플 hop(75% 중첩)으로 업데이트하고 같은 FFT에서 기존 LED용 10대역과 화면용 128개 비어 있지 않은 준로그 주파수 대역을 별도로 계산한다. 20 Hz~20 kHz 또는 Nyquist 이하, 48kHz 기준 FFT bin 11.72Hz, hop 21.33ms. 128개 화면 대역은 학습 모델 입력이 아니며 10대역 조명 패턴과 기존 RGBW 채널 매핑은 유지한다. Beat This! Live의 LogMelSpect 입력, 체크포인트, 박자 추론 로직은 변경하지 않는다.

## AI 박자 추적## AI 박자 추적 (선택 설치)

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


## CCTV 사람 검출 (Person Detection)

기존 카메라 RTSP/주소/비밀번호 및 자동 운전 설정을 유지한다. 기본 auto는 공식 YOLOX-s ONNX 파일이 설치되어 있으면 OpenCV DNN CPU로 COCO person만 검출하며, 모델이 없으면 기존 HOG/SVM으로 동작한다. 얼굴 인식이나 신원 식별, 추적 ID, 영상 저장/외부 전송은 하지 않는다. 검출 박스 ON은 정확히 검출에 사용된 영상 프레임을 보여주므로 일반 CCTV보다 표시 FPS가 낮을 수 있다. OFF는 원래 실시간 영상으로 돌아가며 인원 감지는 계속된다. 카메라/검출 오류 시 인원수는 미확인이고 자동운전은 기존 상태를 유지한다.

```powershell
python person_detection.py --download
python server.py
````

공식 모델: https://huggingface.co/opencv/opencv_zoo/tree/main/models/object_detection_yolox (Apache-2.0). 다운로드는 SHA256 확인 후 models/에 저장한다. 기존 OpenCV/NumPy 사용, 추가 라이브러리 불필요. config.json의 person_detector는 auto/hog/yolox, person_confidence는 0.2~0.9 (기본 0.45, YOLO만). 모델 오류는 감지 오류로 표시하고 0명으로 처리하지 않는다. GPU 없이 CPU에서 실행하며 성능은 PC와 장면에 따라 달라진다. 야간/원거리/가림 현장 시험 후 자동 운전 ON 권장. 기본 OFF 유지. 207번 등 조명/FFT/AI 음악 코드는 변경하지 않는다.

### Windows ONNX 로딩 문제
한글 폴더명을 포함한 Windows 경로에서도 읽을 수 있도록 Python으로 체크섬 검증된 모델 바이트를 읽어 OpenCV에 메모리로 전달한다. OpenCV 초기화가 실패하면 설치된 ONNX Runtime CPU를 시도한다. auto에서는 YOLOX 초기화/첫 추론 실패 시 HOG로 대체하며 웹과 콘솔에 경고를 표시한다. 명시적 yolox 설정은 오류 상태를 유지한다. `python person_detection.py --check`는 모델 체크섬, 실제 blank-frame 추론, 백엔드를 콘솔에 표시한다. OpenCV 로딩 오류가 계속되면 `python -m pip install onnxruntime` 후 동일 진단을 실행한다. 기존 모델 파일을 다시 받을 필요는 없다(체크섬 불일치 시에만 재다운로드). 

### 슬립 오디오 페이드
기본 3초 페이드 아웃 후 Windows 출력 0% 및 음소거, LED 소등 옵션 ON이면 그 시점에 소등한다. 활성 복귀 시 음소거를 해제하고 이전 볼륨까지 3초 페이드 인한다. 원래 음소거였던 장치를 임의로 해제하지 않는다. 페이드 도중 반대로 전환되면 현재 볼륨에서 부드럽게 반전한다. 페이드 시간 1~10초는 웹에서 변경한다. 슬립 중 볼륨 변경은 금지하며 정상 종료 시 이전 볼륨을 복원한다. 멜론 재생 자체는 제어하지 않으므로 스트리밍은 계속된다. Windows 기본 스피커를 변경할 때는 서버를 재시작한다. 실제 Windows 음량과 장치 동작은 현장 확인 필요.

### GPU 사람 검출 및 슬립 재생 제어
Windows Python에서 `python -m pip uninstall -y onnxruntime onnxruntime-gpu onnxruntime-directml` 후 `python -m pip install onnxruntime-directml pywinauto`를 실행한다. DirectML은 DirectX 12 GPU를 사용하며 일부 연산은 CPU에 배치될 수 있다. `python person_detection.py --check --device gpu`로 GPU provider 초기화 및 실제 추론 확인. NVIDIA CUDA 환경을 별도로 갖춘 경우 onnxruntime-gpu도 지원한다(동일 환경에 ORT 변형을 혼합 설치하지 않는다). 기본 auto는 DML/CUDA 우선, CPU 대체 시 명시 표시. person_device:gpu는 GPU 실패를 오류로 처리한다. person_gpu_index:0, person_gpu_fps:20, camera_capture_fps:20. 인원수는 최신 프레임의 NMS 이후 사람 객체 수이며 누적 방문자 수가 아니다. 입력/추론/브라우저 FPS는 별개이다.
슬립 오디오 페이드 ON이면 0% 도달 후 Melon의 고유 재생 버튼을 UI Automation으로 1회 호출하고 버튼 상태 변화를 확인한다. 이전에 이 프로그램이 일시정지한 동일 창/곡만 기상 시 재개한다. 명령 중에도 카메라/DMX는 독립 실행한다. 20초 제한, 실패 표시, 자동 재시도/전역 미디어 키 없음. 재개 완료 또는 오류 후 페이드 인. 멜론 창을 표시/복원 상태로 유지한다. 기존 UIA 접근성 문제로 실제 제어가 실패할 수 있다. sleep_pause_melon:false로 기존 페이드 전용 복귀. 실제 Windows/GPU/멜론 테스트 필요.

### 멜론 제어 응답 및 방문 누적
재생 버튼 전용 단일 UIA 자식 프로세스를 유지한다. 자동 운전에서 1회 사전 탐색 후 캐시를 재사용하고, 실패 시 20초 간격으로 준비를 재시도한다. 실제 명령은 슬립/기상 때만 실행하며 15초 제한, 타임아웃 시 자식 종료 및 명령 자동 재실행 없음. 캐시 상태와 소요 시간을 표시한다. 기본 기상 지연 0.3초(기존 config의 설정값은 유지). 페이드 시간과 일시정지 후 동일 곡/창 재개 조건 유지. 현재 인원은 프레임 검출 수, 누적은 박스 위치 추적을 통해 신규 트랙이 두 번 관측되면 1명 추가한다. 최대 2초 미검출 유예. 서버 재실행 시 누적 초기화. 얼굴/신원 식별 및 장기 재식별은 하지 않으므로 재입장, 가림, 교차 이동 시 중복/누락 가능. 자동 운전 판단은 누적이 아닌 현재 인원만 사용한다.

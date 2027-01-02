# Changelog

## Unreleased
- **현장 승인 게이트** — 스코프 밖 대상(진단폰·네트워크·호스트)을 만나도
  `engagement.toml` 손편집 없이 그 자리에서 "승인 대상에 추가? 예/아니오". 예 →
  scope 추가 + toml 저장 + 감사 로그 + 원래 작업 계속. 연결·스캔된 모든 대상 공통.
- **자기 업데이트**(도구·대시보드·TUI·CLI) — 리빌드/리플래시 없이 최신 코드로 갱신.
  `flipflop update check|apply`, 데스크탑 대시보드 "업데이트 확인/적용", Device "업데이트"
  타일. git로 브랜치를 받아 임포트 검증 후 `/opt/flipflop/flipflop` 원자적 교체,
  배포 커밋 기록. 매일 확인하는 `flipflop-update.timer`(AUTO=1이면 자동 설치).
  설정 `/etc/flipflop/update.conf`, 비공개 저장소는 `/etc/flipflop/token`.
- **Serial/UART 콘솔**(도구) — 임베디드 타깃의 디버그 UART·RS232 콘솔. 포트 감지,
  보드레이트 자동탐지, 부트로그 캡처, 명령 전송(승인 대상·감사). stdlib termios,
  핸드헬드·웹·TUI 공통. USB-TTL(3.3V) / USB-RS232(±12V) 어댑터. `docs/serial.md`.
- **K-line 진단**(Serial 10400) — 자동차 ECU(KWP2000/ISO 9141-2). 5-baud 슬로우 init /
  패스트 init, ECU 식별·DTC 읽기(읽기 전용, 감사). 비표준 10400 baud는 termios2로,
  단선 에코 처리. L9637D 트랜시버 필요.
- **K-line 자동 연결 + DTC 클리어** — 연결 시 init·주소·프로토콜 자동탐지(패스트→슬로우
  주소 스윕, 키바이트로 ISO9141/KWP 판별), clearDiagnosticInformation(0x14)로 고장코드
  삭제(확인 단계·감사 kline_clear).

## v1.0.0

첫 정식 마일스톤. Flipper Zero·One에서 영감을 받아 직접 만든 휴대용 모의해킹
OS로, 하나의 256×144·6키 UI가 라즈베리 파이(핸드헬드)·PC(리눅스 데스크탑)·
안드로이드(브라우저)에서 동작합니다.

> 승인된 대상 전용. `engagement.toml`에 대상·기간·범위를 적고, 모든 행위는
> `audit.jsonl`에 해시 체인으로 기록됩니다. 수신·읽기·분석은 자유, 송신·복제·
> 크랙은 승인 범위 + 감사 전제. DoS·재밍·롤링코드 재전송·차량 이모빌라이저
> 복제는 설계상 거부합니다.

### 기능 (6 카테고리)
- **WiFi** — 정찰(망 스캔)·AP 스캔·주변 점검(가짜 AP)·크랙(PMKID, 클라이언트
  리스)·WPS(Pixie-Dust)
- **NFC** — 읽기·복제, HF 13.56MHz(PN532) + LF 125kHz 범용 자동감지
- **무선** — 플리퍼 캡처 분석·Sub-GHz 수신(315/433/868)·BLE 스캔·IR 수신·재전송
- **진단폰** — 안드로이드 루팅(Magisk)·iOS 탈옥(palera1n 등)
- **도구** — 셸·CAN/OBD(차량 진단)·BadUSB(HID)·승인 범위
- **결과** — 발견 사항·보고서(Markdown)

### 플랫폼
- **라즈베리 파이 / 비-파이 보드** — HDMI/SPI 전체화면 핸드헬드 (`flipflop fb`)
- **PC** — 리눅스 XFCE 데스크탑 + 콘솔 3종: 웹 대시보드(`flipflop dash`),
  터미널 TUI(`flipflop tui`), 가상 기기 창(`flipflop gui`, F11 키오스크)
- **안드로이드** — Termux + 브라우저 UI, 루팅 불필요(proot)

### 하드웨어
- 단계형(Tier 0~4): 베이스(Orange Pi Zero 2W) → NFC → WiFi → 무선 → 차량/기타.
  소프트웨어는 미리 탑재, 하드웨어는 꽂으면 활성.
- 3D 프린트 케이스(파라메트릭 OpenSCAD, 반투명 스모크, 투명 PETG 권장),
  내부 ~162×72×28mm.

### 안전 모델
- 승인 범위(`engagement.toml`) 기반 — 대상·기간·네트워크/호스트 검사
- 해시 체인 감사 로그(`audit.jsonl`) — 모든 행위 기록, 변조 검증
- 수신/읽기=자유, 공격류=범위 검사 + 감사. 파괴·절도·무단 조작류 거부.

### 문서
- `README.md`, `docs/orange-pi-zero-2w.md`(조립 설계도), `docs/can-obd.md`,
  `docs/subghz.md`, `docs/badusb.md`, `hardware/case/`

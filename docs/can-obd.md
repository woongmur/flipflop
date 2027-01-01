# CAN / OBD 모듈 (자동차 — 승인 프로젝트 전용)

아우토반(자동차 보안) 프로젝트가 들어올 때만 쓰는 **선택 모듈**입니다. 기본 핸드헬드엔
필요 없고, 하드웨어(CAN 인터페이스)를 꽂았을 때만 `도구 → CAN/OBD`에 동작합니다.

> ⚠️ **승인·정지 차량·벤치 전용.** 버스 플러딩/퍼징 금지, 롤링코드 재전송 금지,
> 이모빌라이저 복제 금지(절도영역). 수신(스니핑·OBD조회)은 읽기라 안전, **전송은
> 승인 대상에만** — FLIPFLOP이 audit 로그(`can_sniff`/`can_obd`/`can_send`)에 남깁니다.

## 1. 하드웨어 (택1) — 프로젝트 들어올 때만
| 방식 | 내용 | 대략가 | 비고 |
|---|---|---|---|
| **USB-CAN (slcan/CANable)** ⭐ | USB 꽂기만, SPI 충돌 없음 | ₩15,000~25,000 | 초보 권장 |
| **MCP2515 + TJA1050 (SPI)** | 싸지만 오버레이 설정 | ₩3,000~5,000 | CC1101과 SPI 공유 주의 |
| **OBD-II 케이블/젠더** | 차량 16핀 ↔ CAN-H(6)/CAN-L(14) | ₩5,000 | USB-CAN이 OBD잭이면 불필요 |

## 2. 인터페이스 올리기 (`can0`)
```sh
# USB-CAN (slcan) — 예: /dev/ttyACM0, 500kbit/s(s6)
sudo slcand -o -c -s6 /dev/ttyACM0 can0 && sudo ip link set can0 up

# MCP2515(SPI) — device-tree 오버레이로 can0가 생긴 뒤:
sudo ip link set can0 type can bitrate 500000 && sudo ip link set can0 up

# 확인
ip -details link show can0        # state UP 인지
```
흔한 비트레이트: 승용차 **500k**, 일부 트럭/구형 **250k**. 트래픽이 안 보이면 바꿔보세요.

## 3. FLIPFLOP에서 쓰기
`도구 → CAN/OBD` (can0 감지되면 자동 표시):
- **버스 스니핑** — 5초 수신 → 활동 중인 **arbitration ID 목록**(빈도순). 읽기, 안전한 정찰.
- **OBD 기본값** — 표준 OBD-II 조회: **속도·RPM·냉각수·스로틀**(시동 ON + OBD 지원 시).
- **프레임 전송** — `ID#DATA`(hex, 예 `7DF#0201050000000000`). **승인 대상에만**, 1프레임씩.

## 4. 동작 원리
- 커널 **SocketCAN 원시 소켓**을 파이썬 `socket`(stdlib)으로 직접 — python-can 설치 불필요.
- OBD-II: `7DF`로 mode-01 PID 질의 → `7E8~7EF` 응답 파싱(단일 프레임 PID).
- 코드: [`flipflop/can.py`](../flipflop/can.py) · UI: `device.py` `_can*`.

## 5. 안 하는 것 (설계상 거부)
- 버스 DoS/플러딩/무작위 퍼징 (움직이는 차 위험 + 불법)
- 키포브 롤링코드 재전송/RollJam, 스마트키 릴레이
- 이모빌라이저(Hitag2/Megamos) 복제 — 차량 절도 영역

# FLIPFLOP 부품 라인업 (BOM)

**무땜(no-solder) 원칙** — 모든 모듈은 USB로 꽂거나 핀헤더에 듀폰 점퍼로 연결.
사용자가 납땜인두를 잡을 일 없음. 고장 시 해당 모듈만 탈착 교체.

**구조** — 작은 본체(내장) + 상황별 외부 USB 모듈. 전부 한 케이스에 넣지 않음.
자세한 연결 구조는 [connect-map](img/connect-map.png) 참고.

예산 기준 **₩100,000** (1차). 가격은 국내/직구 대략치 — 주문 전 재고·가격 확인.
알리 검색 링크는 여러 판매자가 물려 있어 품절/단종에 강함(최저가·평점순 정렬).

---

## 🟢 내장 (케이스 안 · 항상)
작고 납작한 모듈. GPIO 헤더에 듀폰으로 고정해 상시 수납.

| ✔ | 부품 | 연결 | 링크 | ~가격 |
|---|---|---|---|---:|
| ☐ | Orange Pi Zero 2W 1GB | 본체 | [알리](https://www.aliexpress.com/w/wholesale-orange-pi-zero-2w.html) | 20,000 |
| ☐ | microSD 32GB | 슬롯 | 쿠팡/편의 | 7,000 |
| ☐ | 2.4" SPI TFT (ILI9341) | SPI · 듀폰 | [알리](https://www.aliexpress.com/w/wholesale-2.4-inch-ILI9341-SPI.html) | 8,000 |
| ☐ | 6키 I2C 키패드 (TCA8418) | I2C · 듀폰 | [알리](https://www.aliexpress.com/w/wholesale-TCA8418-keypad.html) | 5,000 |
| ☐ | 18650 + UPS HAT | 핀헤더 | [알리](https://www.aliexpress.com/w/wholesale-UPS-HAT-18650.html) | 12,000 |
| ☐ | 듀폰 점퍼 + 핀헤더 키트 | — | [알리](https://www.aliexpress.com/w/wholesale-dupont-jumper-kit.html) | 3,000 |
| ☐ | PN532 (NFC HF) | **I2C** · 듀폰 | [디바이스마트](https://www.devicemart.co.kr/goods/view?no=1383103) · [쿠팡](https://www.coupang.com/vp/products/1152978246) | 6,000 |
| ☐ | RDM6300 (NFC LF 125kHz) | **UART** · 듀폰 | [알리](https://www.aliexpress.com/w/wholesale-RDM6300.html) | 3,000 |
| ☐ | IR 송수신 (NC-IRSTM) | **GPIO** · 듀폰 | [디바이스마트](https://www.devicemart.co.kr/goods/view?no=1321033) | 3,000 |

> NFC HF(I2C)·LF(UART)·IR(GPIO)는 서로 다른 버스라 동시 내장 공존 OK.

## 🟠 외장 (케이스 밖 USB · 필요할 때만)
부피·안테나 큼. 케이스 USB-A에 작업 시 핫플러그(한 번에 하나, 또는 소형 허브).

| ✔ | 부품 | 연결 | 링크 | ~가격 |
|---|---|---|---|---:|
| ☐ | AR9271 USB WiFi (모니터·인젝션) | USB-A | [알리](https://www.aliexpress.com/w/wholesale-AR9271.html) | 15,000 |
| ☐ | USB-TTL (CP2102) — Serial | USB-A | [디바이스마트](https://www.devicemart.co.kr/goods/view?no=1324910) | 2,640 |
| ☐ | RTL-SDR (Sub-GHz 수신) | USB-A | [알리](https://www.aliexpress.com/w/wholesale-RTL2832U-R820T2.html) | 20,000 |
| ☐ | USB-CAN slcan (차량 CAN) | USB-A + OBD | [디바이스마트](https://www.devicemart.co.kr/goods/view?no=15883918) | 30,800 |
| ☐ | KKL 409.1 OBD 케이블 (K-line) ⭐ | USB-A → OBD | [알리](https://www.aliexpress.com/w/wholesale-KKL-409.1-OBD-USB.html) | 8,000 |

> ⭐ KKL 409.1 = USB↔K-line 변환 + OBD 플러그 일체형. L9637D 트랜시버 따로 불필요.
> 리눅스에서 `/dev/ttyUSB`로 잡혀 `kline.py`가 그대로 사용.

## 🔌 케이스 노출 포트
| 포트 | 용도 |
|---|---|
| USB-C | 전원 + BadUSB(OTG/HID) |
| USB-A | 외장 모듈 (필요 시 소형 허브) |
| microSD | OS |
| (옵션) 내장 허브 | USB 여러 개 동시 |

---

## 예산 요약
| 구성 | 포함 | 합계 |
|---|---|---:|
| **코어** | 본체·화면·키패드·전원·배선 | ≈ 55,000 |
| **1차 애드온** | WiFi · Serial · NFC(HF/LF) · IR | ≈ 30,000 |
| **= ₩10만 1차** | 펜테스트 핵심 (BLE·WiFi스캔은 온보드 0원) | **≈ 85,000** ✅ |
| **2차 확장** | SDR · CAN · K-line (프로젝트 들어올 때) | +50,000~ |

## 메모
- **BLE·기본 WiFi 스캔**은 Orange Pi Zero 2W **온보드 WiFi/BT**로 처리(추가비 0).
- **모니터 모드·인젝션**(크랙/WPS)만 외장 AR9271 필요.
- **BadUSB**는 USB-C OTG(게이트 모드)로 별도 부품 0 — 보드가 OTG 지원 시.
- 입력부(6키)가 무땜의 유일한 변수 — I2C 키패드가 가장 깔끔. 케이스 확정 시 같이 결정.

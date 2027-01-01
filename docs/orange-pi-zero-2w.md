# Orange Pi Zero 2W 로 FLIPFLOP 핸드헬드 만들기

라즈베리파이 품절/웃돈 때문에 **Orange Pi Zero 2W**(Allwinner H618, WiFi5/BT5)로 만드는
핸드헬드 가이드입니다. 예산 ~6만원, NFC 포함.

> **중요:** FLIPFLOP의 미리 구운 `pi` 이미지는 라즈베리파이 전용(부트펌웨어/커널이 다름)이라
> Orange Pi 엔 **그대로 못 씁니다**. 대신 **Orange Pi 공식 리눅스(우분투/데비안)를 깔고 그 위에
> FLIPFLOP 앱을 올리는** 방식입니다 — 이 저장소의 `os/install.sh` 가 그 과정을 자동으로 해줍니다.
> WiFi 능동 공격(인젝션/모니터모드)은 이 칩에서 제한적입니다. "주변 점검" 같은 패시브 스캔은 됩니다.

---

## 1. 부품

| 부품 | 선택 | 대략가 | 링크(알리 검색 — 상시 재고) |
|---|---|---|---|
| **Orange Pi Zero 2W** | 1GB면 충분(2GB 여유) | ₩22,000~30,000 | <https://www.aliexpress.com/w/wholesale-orange-pi-zero-2w.html> |
| **PN532 NFC 모듈** | 13.56MHz(HF) · I2C/SPI/USB 버전 | ₩6,000~10,000 | <https://www.aliexpress.com/w/wholesale-pn532-nfc-module.html> |
| 125kHz 모듈 *(선택)* | 구형 LF 카드(EM4100/HID)까지 범용으로 | ₩3,000~5,000 | RDM6300 읽기: <https://www.aliexpress.com/w/wholesale-rdm6300-125khz.html> |
| **화면 (택1)** | ⒜ 작은 **HDMI** LCD(쉬움) / ⒝ **SPI** TFT(쌈, 설정 어려움) | ₩10,000~22,000 | HDMI: <https://www.aliexpress.com/w/wholesale-mini-hdmi-lcd-display.html> · SPI: <https://www.aliexpress.com/w/wholesale-ili9341-spi-lcd.html> |
| **택타일 버튼 6개** | 12mm 푸시버튼 | ₩2,000~4,000 | <https://www.aliexpress.com/w/wholesale-12mm-tactile-push-button.html> |
| **점퍼선(암-암)** | 듀퐁 | ₩2,000 | <https://www.aliexpress.com/w/wholesale-dupont-jumper-wire.html> |
| **microSD 32GB** | A1 급 | ₩6,000 | (편의점/쿠팡도 가능) |
| 전원 | 갖고 있는 **USB 보조배터리**(5V) | 0원 | — |

- **국내 빠른배송**이 필요하면 같은 품목을 **디바이스마트 / 엘레파츠 / 메카솔루션**에서
  "Orange Pi Zero 2W", "PN532", "ILI9341" 로 검색하세요(보통 알리보다 조금 비쌈).
- Orange Pi Zero 2W 는 mini-HDMI 출력이라 **mini-HDMI→HDMI 케이블/젠더**가 필요할 수 있어요
  (HDMI 화면을 쓸 경우). 핀헤더 미납땜 버전이면 **핀헤더 납땜**이 필요합니다.
- **NFC 범용**: PN532(13.56MHz)만으로 현대 출입카드 대부분 커버. 구형 125kHz 카드까지
  하려면 RDM6300을 USB-UART로 꽂으세요 — FLIPFLOP이 자동으로 둘 다 씁니다. 포트를 잘못
  잡으면 `FLIPFLOP_LF_DEV=/dev/ttyUSB0` 로 지정. (125kHz 복제는 T5577 라이터가 따로 필요)

---

## 2. OS 굽기

1. Orange Pi 공식 다운로드에서 **Zero 2W 용 Ubuntu 또는 Debian(서버/CLI면 충분)** 이미지를 받으세요.
   - 공식: <http://www.orangepi.org/> (Zero 2W → Download) · 또는 Armbian <https://www.armbian.com/orange-pi-zero-2w/>
2. **balenaEtcher** 로 microSD 에 굽습니다. (또는 리눅스에서 `xz -dc 이미지.img.xz | sudo dd of=/dev/sdX bs=4M status=progress`)
3. SD 를 보드에 꽂고 부팅 → 최초 로그인(보통 `root` / `orangepi`, 또는 이미지 안내대로).

## 3. 네트워크 + FLIPFLOP 설치

```sh
# 보드에서 (SSH 또는 직접 콘솔):
sudo nmtui                 # WiFi 연결 (또는 유선)
sudo apt update && sudo apt install -y git

git clone https://github.com/woongmur/flipflop
cd flipflop

# 핸드헬드로 설치 + GPIO 버튼까지:
sudo os/install.sh --buttons
```

`install.sh` 가 하는 일: python 확인 → 앱을 `/opt/flipflop` 에 복사 → `flip` 유저/권한/서비스 생성 →
tty1 에 FLIPFLOP 화면(`flipflop-console`), tty2 에 셸(`flipflop-shell`) 자동실행 →
버튼 데몬(`flipflop-buttons`)과 uinput 준비 → 첫 인터넷 연결 시 도구(nmap 등) 자동 설치.

> 잠금/sudo 비밀번호를 쓰려면 앞에 `FLIPFLOP_PASSWORD='10자이상' ` 를 붙여 실행하세요.

## 4. 버튼 배선 + 매핑

버튼은 **한쪽 다리 → GPIO 핀**, **다른 쪽 다리 → GND**. 풀업 입력으로 잡아서 누르면 LOW(눌림) 입니다.
외부 저항 불필요. 6개(상·하·좌·우·OK·뒤로)를 아무 GPIO 6개에 연결하세요.

연결 후, **각 핀의 칩/오프셋**을 확인합니다(보드 핀 번호가 아니라 커널 라인 오프셋):

```sh
gpioinfo            # 전체 라인 목록 (핀 이름 ↔ "line NNN" 오프셋)
gpiofind PC9        # 특정 핀 이름의 칩/오프셋 바로 찾기 (핀 이름은 Orange Pi 핀아웃 참고)
```

그 값을 `/etc/flipflop/buttons.conf` 에 적습니다 (형식: `<이름> <칩> <오프셋>`):

```
up    gpiochip1 226
down  gpiochip1 227
left  gpiochip1 228
right gpiochip1 229
ok    gpiochip1 230
back  gpiochip1 231
# menu  gpiochip1 232   # (선택) tty2 셸로 전환
```

```sh
sudo systemctl restart flipflop-buttons
sudo systemctl status  flipflop-buttons     # 잘 뜨는지 확인
```

키 매핑: `up/down/left/right`=방향키, `ok`=Enter, `back`=ESC. (FLIPFLOP 은 방향키·Enter·ESC 로 조작)
길게 누르면 자동 반복(스크롤)됩니다.

## 5. 화면

- **HDMI 화면**: 꽂으면 보통 `/dev/fb0` 로 바로 잡혀서 끝. (해상도가 아주 크면 글자가 작을 수 있어요)
- **SPI TFT**: 더 싸지만 **보드별 device-tree 오버레이**로 `fbtft` 를 올려 `/dev/fb1`(또는 fb0)로
  잡아줘야 합니다. Armbian 은 `armbian-config` → System → Overlays 에서 SPI/디스플레이 오버레이를
  켜거나, `/boot/armbianEnv.txt` 의 `overlays=` 에 추가합니다. 드라이버가 올라와 `/dev/fbN` 이
  생기면, `flipflop-console.service` 의 `flipflop ... fb` 를 그 프레임버퍼로 가리키게 하면 됩니다.
  (SPI 는 보드/패널 조합마다 달라 시행착오가 있습니다 — 처음엔 HDMI 권장)

화면이 안 뜰 때: `ls /dev/fb*` 로 프레임버퍼가 있는지, `sudo systemctl status flipflop-console` 로
로그를 확인하세요. "화면이 256x144보다 작습니다" 가 뜨면 해상도가 너무 작은 것입니다.

## 6. 확인

```sh
sudo reboot
```

재부팅하면 tty1 에 FLIPFLOP 홈(그리드)이 뜨고, 버튼으로 이동/선택이 됩니다.
**셸** 에서 `nmap --version`, `ls -al` 로 도구/줄바꿈 동작을 확인하세요.
셸↔화면 전환은 `menu` 버튼(또는 USB 키보드 `q`/`F2`), 복귀는 셸에서 `exit`.

---

## 7. 전체 조립 설계도 (모듈 연결)

**핵심 원칙**: USB 포트가 적은 Zero 2W에서 충돌을 피하려고 — NFC는 I2C,
Sub-GHz는 SPI, WiFi 어댑터만 USB로 — 나눠 꽂습니다. (플리퍼/LILYGO T-Embed도
CC1101=SPI, PN532=I2C/SPI 로 같은 구조입니다.)

### 블록 다이어그램
```
                    ┌─────────────────────────────┐
   USB-C 전원 ──────┤ 5V PWR    Orange Pi Zero 2W  │
   (보조배터리 2A+)  │           (Allwinner H618)    │
                    │  USB-C(OTG)      26핀 헤더     │
                    └──────┬──────────────┬─────────┘
                           │       ┌──────┼──────┬────────┬────────┐
          WiFi 모니터 ◄─USB┘    GPIO×6   I2C    SPI     GPIO×2   HDMI
          어댑터(OTG 젠더)       6 버튼  PN532  CC1101  IR RX/TX  화면
                               (→GND)  (NFC)  (Sub-G) (리모콘) (mini-HDMI)
```

### 모듈별 연결표
| 모듈 | 인터페이스 | 선 연결 |
|---|---|---|
| **6 버튼** | GPIO | 버튼마다 한 다리→GPIO 6개, 다른 다리→GND (§4) |
| **PN532 (NFC)** | **I2C** | VCC→3V3 · GND→GND · SDA→I2C-SDA · SCL→I2C-SCL (모듈 딥스위치를 I2C로) |
| **CC1101 (Sub-GHz)** | **SPI** | VCC→3V3 · GND→GND · SCK→SPI-CLK · MOSI→MOSI · MISO→MISO · CSN→CE0 · GDO0→GPIO |
| **IR 수신** | GPIO | VCC→3V3 · GND→GND · OUT→GPIO |
| **IR 송신(LED)** | GPIO | GPIO→트랜지스터→IR LED→GND (LED 직접구동 X, 전류 큼) |
| **WiFi 모니터 어댑터** | USB | USB-C OTG 젠더/허브 → 데이터용 USB-C |
| **화면** | HDMI | mini-HDMI (SPI 충돌 피하려 HDMI 권장) |
| **전원** | USB-C | 전원용 USB-C ← 보조배터리(2A 이상) |

정확한 핀 위치는 **Orange Pi Zero 2W 공식 핀아웃** + `gpioinfo` 로 확인(보드 핀번호 ≠ 커널 오프셋).

### 설계 노트 (충돌 피하기)
- **SPI는 CC1101 전용 추천** — SPI TFT 화면을 쓰면 CC1101과 SPI 버스를 나눠 써야 해
  (CS만 분리) 복잡합니다. **화면을 HDMI로** 빼면 SPI를 CC1101이 독점 → 간단·안정.
- **NFC는 I2C로** — PN532를 USB 대신 I2C로 붙이면 하나뿐인 USB를 WiFi 어댑터에 양보.
  설치 후 `/etc/nfc/libnfc.conf` 에 `device.connstring = pn532_i2c:/dev/i2c-X` 한 줄 추가
  (X는 `ls /dev/i2c-*`). `i2cdetect -y X` 로 `0x24` 가 잡히면 OK.
- **전원** — WiFi 모니터 어댑터가 순간 전류를 크게 먹습니다. **2A+ 보조배터리** + 짧고 굵은 USB-C.
- **USB 허브** — PN532까지 USB로 쓰려면 **USB-C OTG 허브(USB-A 2~3구)** 로 PN532+WiFi 동시.
  I2C로 빼면 허브 없이도 됩니다.

### 조립 순서 (한 단계씩 검증)
1. 보드만 부팅 → SSH/콘솔 확인
2. `sudo os/install.sh --buttons` → 화면+버튼 (§3~5)
3. PN532(I2C) → `i2cdetect` · NFC 읽기/복제 확인  ← **여기까지 단계 0+1**
4. WiFi 어댑터(USB) → `iw dev` · 모니터 모드 확인  (WiFi 크랙 단계)
5. CC1101(SPI) → 수신 테스트  (Sub-GHz 단계)
6. IR → 수신/송신  (선택)

한 번에 다 붙이지 말고 **위 순서로 하나씩** 꽂고 확인하면 문제 잡기 쉽습니다.
대부분 USB·I2C·SPI 꽂기라 **납땜은 버튼/IR 정도**만 필요합니다.

---

## 문제 해결

| 증상 | 확인 |
|---|---|
| 화면이 안 뜸 | `ls /dev/fb*` 있는지 · `systemctl status flipflop-console` |
| 버튼 무반응 | `systemctl status flipflop-buttons` · `buttons.conf` 칩/오프셋 · `gpioinfo` 로 오프셋 재확인 |
| `python3-libgpiod/evdev 필요` | `sudo apt install python3-libgpiod python3-evdev` 후 `systemctl restart flipflop-buttons` |
| 버튼 방향이 뒤바뀜 | `buttons.conf` 에서 이름↔오프셋 순서를 배선에 맞게 교정 |
| uinput 없음 | `sudo modprobe uinput` · `/etc/modules-load.d/flipflop-uinput.conf` 확인 |
| 도구 설치 안 됨 | 인터넷 연결 후 `sudo /usr/lib/flipflop/install-tools` |

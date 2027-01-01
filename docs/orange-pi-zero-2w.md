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
| **PN532 NFC 모듈** | I2C/SPI 버전 | ₩6,000~10,000 | <https://www.aliexpress.com/w/wholesale-pn532-nfc-module.html> |
| **화면 (택1)** | ⒜ 작은 **HDMI** LCD(쉬움) / ⒝ **SPI** TFT(쌈, 설정 어려움) | ₩10,000~22,000 | HDMI: <https://www.aliexpress.com/w/wholesale-mini-hdmi-lcd-display.html> · SPI: <https://www.aliexpress.com/w/wholesale-ili9341-spi-lcd.html> |
| **택타일 버튼 6개** | 12mm 푸시버튼 | ₩2,000~4,000 | <https://www.aliexpress.com/w/wholesale-12mm-tactile-push-button.html> |
| **점퍼선(암-암)** | 듀퐁 | ₩2,000 | <https://www.aliexpress.com/w/wholesale-dupont-jumper-wire.html> |
| **microSD 32GB** | A1 급 | ₩6,000 | (편의점/쿠팡도 가능) |
| 전원 | 갖고 있는 **USB 보조배터리**(5V) | 0원 | — |

- **국내 빠른배송**이 필요하면 같은 품목을 **디바이스마트 / 엘레파츠 / 메카솔루션**에서
  "Orange Pi Zero 2W", "PN532", "ILI9341" 로 검색하세요(보통 알리보다 조금 비쌈).
- Orange Pi Zero 2W 는 mini-HDMI 출력이라 **mini-HDMI→HDMI 케이블/젠더**가 필요할 수 있어요
  (HDMI 화면을 쓸 경우). 핀헤더 미납땜 버전이면 **핀헤더 납땜**이 필요합니다.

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

## 문제 해결

| 증상 | 확인 |
|---|---|
| 화면이 안 뜸 | `ls /dev/fb*` 있는지 · `systemctl status flipflop-console` |
| 버튼 무반응 | `systemctl status flipflop-buttons` · `buttons.conf` 칩/오프셋 · `gpioinfo` 로 오프셋 재확인 |
| `python3-libgpiod/evdev 필요` | `sudo apt install python3-libgpiod python3-evdev` 후 `systemctl restart flipflop-buttons` |
| 버튼 방향이 뒤바뀜 | `buttons.conf` 에서 이름↔오프셋 순서를 배선에 맞게 교정 |
| uinput 없음 | `sudo modprobe uinput` · `/etc/modules-load.d/flipflop-uinput.conf` 확인 |
| 도구 설치 안 됨 | 인터넷 연결 후 `sudo /usr/lib/flipflop/install-tools` |

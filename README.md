# FLIPFLOP

Flipper Zero·One에서 영감을 받아 **직접 만든** 휴대용 모의해킹 OS. 하나의 256×144 화면·6키 UI가
라즈베리 파이(핸드헬드), PC(가상 기기 창/키오스크), 안드로이드(브라우저)에서 **똑같이** 동작합니다.
이름처럼, 0과 1 두 상태를 기억하는 회로.

> ⚠️ **승인된 대상 전용.** `engagement.toml`에 대상·기간·범위를 적고, 모든 행위는 `audit.jsonl`에
> 해시 체인으로 기록됩니다. **수신·읽기·분석은 자유, 송신·복제·크랙은 승인 범위 + 감사 전제.**
> DoS·재밍·롤링코드 재전송·차량 이모빌라이저 복제는 설계상 거부합니다. Flipper Devices와 무관하며
> 코드·아이콘은 새로 제작했습니다.

## 기능 한눈에

홈 → **메뉴**는 2열 6카테고리입니다:

| 카테고리 | 기능 | 꽂으면 켜지는 하드웨어 |
|---|---|---|
| **WiFi** | 정찰(망 스캔) · AP 스캔 · 주변 점검(가짜 AP) · 크랙(PMKID) · WPS(Pixie-Dust) | 모니터 가능 USB 어댑터 |
| **NFC** | 읽기 · 복제 — HF 13.56MHz(PN532) + LF 125kHz **범용 자동감지** | PN532(I2C) · RDM6300(LF) |
| **무선** | 플리퍼 캡처 분석 · Sub-GHz 수신(315/433/868) · BLE 스캔 · IR 수신·재전송 | RTL-SDR · BLE · IR 모듈 |
| **진단폰** | 안드로이드 루팅(Magisk) · iOS 탈옥(palera1n 등) | USB |
| **도구** | 셸 · CAN/OBD(차량 진단) · Serial(UART/RS232·K-line 진단) · BadUSB(HID) · 승인 범위 | USB-CAN · USB-시리얼 · USB OTG |
| **결과** | 발견 사항 · 보고서(Markdown) | — |

수신·읽기는 하드웨어만 있으면 바로, 공격류(크랙·복제·송신·BadUSB)는 **범위 검사 + audit**를 거칩니다.
자세한 가이드는 `docs/`:
- [orange-pi-zero-2w.md](docs/orange-pi-zero-2w.md) — 보드·부품·**조립 설계도**
- [hardware/bom.md](hardware/bom.md) — **부품 라인업·구매 링크·연결 방식**([연결 구조도](docs/img/connect-map.png))
- [can-obd.md](docs/can-obd.md) · [subghz.md](docs/subghz.md) · [badusb.md](docs/badusb.md) · [serial.md](docs/serial.md)
- [update.md](docs/update.md) — **자기 업데이트**(리빌드 없이 최신 코드로 갱신)
- [hardware/case/](hardware/case/) — 3D 프린트 케이스(반투명 스모크, **투명 PETG 권장**)

## 플랫폼

| | 라즈베리 파이 · 비-파이 보드 | PC | 안드로이드 |
|---|---|---|---|
| 모습 | HDMI/SPI 전체화면 핸드헬드 | **오퍼레이터 콘솔**(웹 대시보드·CLI) 또는 가상 기기 창 | 휴대폰 브라우저 |
| 실행 | `flipflop fb` | `flipflop dash` · `flipflop tui` · `flipflop gui [--fullscreen]` | `flipflop web` |
| 루팅 | — | — | 불필요(proot), 루팅 시 더 강력 |

## 오퍼레이터 콘솔 (PC — 웹 + CLI)

PC는 256×144를 뻥튀기하지 않고, 큰 화면을 제대로 쓰는 **두 가지 콘솔**을 제공합니다
(둘 다 같은 `console.py` 백엔드 — 라이브 스코프·하드웨어·audit·발견 사항 공유):

- **`flipflop dash`** — 다크 네온 **웹 대시보드**(좌 6카테고리 · 중앙 액션 · 우 라이브 audit/하드웨어).
  리콘(스캔·읽기)은 바로 실행, 공격류는 기기 화면 전용. 브라우저 풀스크린(키오스크)로 띄우면 C2 콘솔 느낌.
  폰(안드로이드)도 같은 페이지를 그대로 씁니다. 루프백+토큰 전용.
- **`flipflop tui`** — stdlib ANSI **터미널 콘솔**. 배너 + 스코프/하드웨어 헤더 + 명령
  (`wifi scan`·`ble scan`·`subghz scan`·`nfc read`·`scope`·`audit`·`findings`). SSH·시리얼에서도 무설치.
- **`flipflop gui`** — 케이스·화면·6키를 그린 **가상 핸드헬드** 창(F11 키오스크). 실기기 미리보기·시연용.

## 하드웨어 단계 (Tier)

프로젝트가 들어올 때만 모듈을 삽니다. **소프트웨어는 미리 다 들어가 있어 꽂으면 바로 켜집니다.**

| 단계 | 추가 부품 | 대략가 | 열리는 기능 |
|---|---|---|---|
| **0 · 베이스** | Orange Pi Zero 2W + SD + 전원/배터리 + (SPI LCD·버튼 또는 HDMI) | ~₩60,000 | UI·셸·정찰·보고서, 플리퍼 캡처 분석 |
| **1 · NFC** | PN532(HF) + RDM6300(LF, 선택) | ~₩15,000 | NFC/RFID 읽기·복제(범용) |
| **2 · WiFi** | 모니터 가능 USB 어댑터 | ~₩20,000 | WiFi 스캔·PMKID 크랙·WPS |
| **3 · 무선** | RTL-SDR(수신) · BLE · IR 모듈 | ~₩30,000 | Sub-GHz 수신·BLE·IR |
| **4 · 차량/기타** | USB-CAN · USB OTG(BadUSB) | ~₩20,000 | CAN/OBD 진단 · BadUSB |

케이스는 `hardware/case/`의 파라메트릭 3D 모델(내부 ~162×72×28mm).

## 바로 실행 (Python 3.11+ 무의존 · 3.9/3.10은 `tomli`)

```sh
python3 -m flipflop -e engagements/demo init
cp samples/* engagements/demo/captures/
python3 -m flipflop -e engagements/demo gui    # PC 가상 기기 (또는 web · fb)
python3 -m pytest                              # 테스트
```

`engagement.toml`에 승인 문서·기간·대역·제외 대상을 적으면 범위 검사가 켜지고(비우면 자유 모드),
모든 접속·명령은 `audit.jsonl`에 해시 체인으로 남습니다. 모듈은 접속 직전에 실제 IP를 검사합니다 —
**단, nmap 등 외부 툴·셸 명령은 이 검사를 거치지 않으니** 범위를 직접 지켜야 합니다(실행 기록은 남습니다).

## OS 이미지

Ubuntu 24.04 이상에서 빌드합니다. 바탕도 Ubuntu 24.04입니다.

```sh
sudo apt-get install -y mmdebstrap ubuntu-keyring mtools dosfstools fdisk grub-efi-amd64-bin python3-pip qemu-user-static
sudo os/build.sh pc           # out/flipflop-pc-amd64.img
sudo os/build.sh pi           # out/flipflop-pi-arm64.img
sudo os/build.sh mobile       # out/flipflop-mobile-arm64.tar.xz
sudo os/build.sh pc --bundle  # 툴을 모두 넣은 이미지 (폐쇄망용, pi도 가능)
sudo os/build.sh pc --lab     # 일부러 취약하게 만든 실습 대상
```

툴은 **첫 부팅 때 자동으로 내려받습니다**. 유선은 바로 시작하고, Wi-Fi는 `q` → `sudo nmtui`로 연결하면 이어집니다.
진행 상황은 홈 화면 오른쪽 위에 나오며, 끊겨도 받은 묶음은 건너뛰고 다시 시작합니다. 디스크는 16GB 이상을 권장합니다.
고객사에 가기 전에 한 번 부팅해 설치를 끝내 두세요. 자세한 기록은 `journalctl -u flipflop-tools`에 있습니다.

`pc`와 `pi`는 빌드할 때 언락/sudo 비밀번호를 묻습니다. 비우면 두 기능이 모두 잠깁니다.
빌드가 끝나면 그 기기의 설치 명령을 바로 출력합니다. 기기별 설치는 다음과 같습니다.

**PC (USB 부팅)** — `lsblk`로 USB 장치 이름을 확인하고(틀리면 그 디스크가 지워집니다):
```sh
sudo dd if=out/flipflop-pc-amd64.img of=/dev/sdX bs=4M status=progress conv=fsync
```
그 USB로 PC를 **UEFI**로 부팅합니다. 서명되지 않은 GRUB이라 펌웨어에서 **Secure Boot를 끄세요**.

**라즈베리 파이 (SD 카드)** — 같은 `dd`로 microSD에 쓰거나, Raspberry Pi Imager에서 `Use custom`으로 이 `.img`를 고릅니다. SD를 파이(3·4·5·Zero 2 W)에 넣고 켜면 됩니다.

**모바일 (안드로이드)** — 루팅이 필요 없습니다. 아래 *안드로이드* 항목을 보세요.

PC·파이는 첫 부팅에 루트 파티션이 디스크 전체로 **자동 확장**되고, 유선 인터넷이면 툴을 바로 내려받습니다. **대상 디스크의 내용은 모두 지워집니다.**

| | 라즈베리 파이 | PC | 모바일 |
|---|---|---|---|
| 대상 | 64비트 파이 (3, 4, 5, Zero 2 W) | UEFI PC, Secure Boot 끔 | 안드로이드 + Termux, 루팅 불필요 |
| 화면 | HDMI/DSI 전체 화면 (핸드헬드) | 데스크탑(XFCE) + **가상 기기 창**(F11 키오스크) | 휴대폰 브라우저 |
| 툴 묶음 (`os/tools/`) | base, packet, radio, hardware, gpio | base, packet, radio, radio-pc, hardware, heavy | base |
| 제외한 이유 | 크래킹·리버싱은 성능과 발열 때문에 제외 | | 안드로이드가 raw 소켓, 모니터 모드, USB 직접 접근을 막음 |

**PC**는 칼리처럼 데스크탑(XFCE)으로 부팅해 메뉴·터미널·파일 매니저를 그대로 쓰는 **리눅스 데스크탑**입니다. 부팅 시 대시보드 서버가 백그라운드로 자동 실행되고, 앱 메뉴의 **FLIPFLOP Dashboard**(브라우저 대시보드) · **Console**(터미널 TUI) · **Device**(가상 기기 창, F11 키오스크) 중 골라 씁니다. 파이는 화면 전체가 핸드헬드 LCD입니다.

조작(핸드헬드·창): 방향키, Enter(OK), Backspace(뒤로). 파이에서는 `q`로 셸(tty2)에 가고 `exit`로 돌아옵니다.
ICMP, `nmap`, `tcpdump` 등은 필요한 권한(`CAP_NET_RAW`)만 받아 sudo 없이 동작합니다.
파이의 커널은 고정되어 있으므로 업데이트하려면 이미지를 다시 빌드하세요.

### 다른 보드 (라즈베리 파이 외)

프리빌드 이미지는 라즈베리 파이 전용입니다. Radxa Zero 3W·Orange Pi Zero 2W처럼 싸고 재고 많은 비(非)-파이 보드, **통짜 리눅스 핸드헬드**(R36S 계열 RK3326 등 ArkOS/AmberELEC 기기), 또는 Raspberry Pi OS가 이미 깔린 파이에서는 **그 보드의 리눅스(Armbian·ArkOS 등)를 먼저 설치**한 뒤 FLIPFLOP만 올립니다. 커널·부트로더·파티션은 건드리지 않습니다. ArkOS는 파이썬 3.9라 `install.sh`가 `tomli`를 함께 깔아 줍니다.

```sh
sudo os/install.sh                 # 핸드헬드: tty1 전체 화면 (기본)
sudo os/install.sh --mode desktop  # 데스크탑에 창으로 (XFCE 등 이미 있을 때)
sudo os/install.sh --mode web      # 콘솔 안 가져감, flipflop web 만
```

HDMI/KMS로 `/dev/fb0`를 제공하는 보드면 핸드헬드 화면이 바로 뜹니다. 소형 **SPI 패널**과 물리 **버튼**은 보드마다 다른 device-tree 오버레이가 필요해 보드가 정해진 뒤 따로 설정합니다.

안드로이드에서는 Termux에 두 파일을 옮긴 뒤 실행합니다.

```sh
bash termux.sh flipflop-mobile-arm64.tar.xz   # 설치 후 실행
bash termux.sh shell                          # 툴 셸
```

기본은 **proot(루트 불필요)**라 안드로이드가 raw 소켓·모니터 모드를 막습니다. **루팅폰**이면 `--root`를 붙여 **진짜 chroot**로 돌리면 더 빠르고, raw 소켓(`nmap -sS`, `tcpdump`)과 OTG Wi-Fi 어댑터로 모니터 모드·인젝션까지 열립니다.

```sh
bash termux.sh --root          # chroot로 실행 (루팅폰)
bash termux.sh --root shell    # chroot 셸
bash termux.sh --root stop     # chroot bind 마운트 해제
```

## Flipper Zero 연결

USB로 꽂고 메뉴의 **플리퍼에서 가져오기** 또는 `flipflop pull`을 실행하면 SD 카드의 캡처를 `captures/`로 복사합니다.
플리퍼 쪽 파일은 바꾸지 않습니다. PC 이미지에는 공식 앱 빌드 도구 `ufbt`도 들어 있습니다.

## 진단폰 만들기

회사 소유 폰만 사용하세요. `engagement.toml`의 `devices`에 시리얼(UDID)을 등록합니다.

폰을 USB로 꽂고 메뉴의 **진단폰**을 열면, 자동화 가능한 기기는 연출 화면이 뜹니다.
가운데에 도구 이름과 비밀번호 칸, 그리고 **Root!**(안드로이드)·**JailBreak!**(iOS) 버튼이 있습니다.
비밀번호를 넣고 버튼을 누르면 — 안드로이드는 민트색이 왼쪽부터 차오르고, iOS는 붉은 금이 퍼지다 유리가 깨지며 — 실제 도구가 돌아갑니다. iOS(palera1n)는 셸로 전환해 도구를 띄우므로 거기서 rootful을 고르고 DFU에 진입하면 됩니다.

셸에서 직접 하려면:

```sh
flipflop phone list
flipflop phone prep <시리얼>       # 다음 단계를 안내하고 실행. 단계마다 다시 실행
flipflop phone restore <시리얼>    # 안드로이드: 순정 부트 이미지로 복원
```

| 기기 | 처리 |
|---|---|
| 안드로이드 (fastboot 지원) | 언락, Magisk 설치. 언락하면 **데이터가 모두 지워짐** |
| 삼성 | 안내만 (Odin 필요, Knox 영구 변경) |
| iOS A7~A11 (checkm8) | palera1n(rootful 가능)·checkra1n으로 실행. Windows는 winra1n |
| iOS 구버전 (11~14) | unc0ver·Taurine·Odyssey·Chimera 등 사이드로드 안내 |
| iOS 15+ A12 이상 | Dopamine 등 사이드로드(rootless) 안내 |
| 그 외 | 공개된 방법이 없으면 없다고 표시 |

checkm8(A7~A11)은 하드웨어 익스플로잇이라 iOS 버전과 무관하게 가장 안정적이고 **rootful**(전체 `/` 접근)이 됩니다.
A12 이상 최신 iOS는 **rootless**(`/var/jb` 한정)만 가능합니다. 각 도구의 공식 지원 목록에서 정확한 기기·빌드를 확인하세요.

도구는 공식 배포처에서 직접 받아 둡니다: [Magisk](https://github.com/topjohnwu/Magisk/releases) APK는 `phones/Magisk.apk`,
같은 빌드의 순정 이미지는 `phones/<시리얼>/boot.img` 또는 `init_boot.img`,
[palera1n](https://github.com/palera1n/palera1n/releases)은 `/usr/local/bin/palera1n`.

언락과 palera1n은 지정한 비밀번호와 시리얼 입력이 모두 있어야 진행됩니다. 일반 PC에서는 `sudo flipflop passwd`로 설정합니다.
이 비밀번호는 FLIPFLOP을 통한 오남용을 막습니다. `fastboot`을 직접 쓰는 사람까지 막지는 못합니다.

## 실습 대상 (`--lab`)

시작점은 8080 포트의 웹 서비스와 로컬 셸, 목표는 플래그 두 개입니다. 정답은 `out/flipflop-lab-<기기>-flags.txt`에 저장됩니다.
격리된 네트워크에서만 켜고, 실제 고객 자료를 넣지 마세요.

## 모듈 추가

`flipflop/modules/`에 파일 하나를 추가하면 메뉴에 나타납니다. 네트워크는 반드시 `ctx.connect` 또는 `ctx.ping`을 쓰세요.

```python
from ..core import Finding, Module

def run(ctx, target):
    with ctx.connect(target.host, target.port or 22) as sock:
        yield Finding("info", "SSH 배너", sock.recv(100).decode("ascii", "replace"))

MODULE = Module("ssh", "one", "SSH Banner", "SSH 버전 확인", run)
```

색은 `flipflop/theme.py`, 화면은 `flipflop/pages.py`에 있습니다.
글꼴은 [Galmuri](https://github.com/quiple/galmuri)(SIL OFL 1.1)를 변환한 것입니다.

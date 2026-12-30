# FLIPFLOP

Flipper Zero와 One에서 영감을 받은 휴대용 모의해킹 OS입니다. 라즈베리 파이, PC, 안드로이드에서 같은 화면으로 동작합니다.
플립플롭이 0 또는 1을 기억하는 회로이듯, 홈 화면은 두 상태를 오갑니다.

- **0 / ZERO**: 무선 리모컨, NFC·RFID 카드, iButton, 적외선, BadUSB 스크립트를 파일로 분석
- **1 / ONE**: Ping(대역 스캔), 포트, 웹 헤더, TLS 점검

Flipper Devices와 관련이 없으며, 코드와 아이콘은 새로 만들었습니다.

## 바로 실행 (Python 3.11+, 추가 패키지 없음)

```sh
python3 -m flipflop -e engagements/demo init
cp samples/* engagements/demo/captures/
python3 -m flipflop -e engagements/demo        # 출력된 주소를 브라우저로 열기
python3 -m unittest                            # 테스트
```

`engagement.toml`에 승인 문서 번호, 기간, 대역, 제외 대상을 적어야 ONE 모듈이 동작합니다.
FLIPFLOP 모듈은 접속 직전에 실제 IP를 검사하고, 모든 접속을 `audit.jsonl`에 해시 체인으로 남깁니다.
**nmap 같은 외부 툴은 이 검사를 거치지 않으므로** 범위를 직접 지켜야 합니다.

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
이미지는 USB나 SD 카드에 씁니다. **대상 디스크의 내용이 모두 지워집니다.**

```sh
lsblk                                                             # 장치 이름 확인
sudo dd if=out/flipflop-pc-amd64.img of=/dev/sdX bs=4M status=progress conv=fsync
```

| | 라즈베리 파이 | PC | 모바일 |
|---|---|---|---|
| 대상 | 64비트 파이 (3, 4, 5, Zero 2 W) | UEFI PC, Secure Boot 끔 | 안드로이드 + Termux, 루팅 불필요 |
| 화면 | HDMI/DSI 전체 화면 | 전체 화면 | 휴대폰 브라우저 |
| 툴 묶음 (`os/tools/`) | base, packet, radio, hardware, gpio | base, packet, radio, radio-pc, hardware, heavy | base |
| 제외한 이유 | 크래킹·리버싱은 성능과 발열 때문에 제외 | | 안드로이드가 raw 소켓, 모니터 모드, USB 직접 접근을 막음 |

조작: 방향키, Enter(OK), Backspace(뒤로). `q`를 누르면 셸(tty2)로 가고 `exit`로 돌아옵니다.
ICMP, `nmap`, `tcpdump` 등은 필요한 권한(`CAP_NET_RAW`)만 받아 sudo 없이 동작합니다.
파이의 커널은 고정되어 있으므로 업데이트하려면 이미지를 다시 빌드하세요.

안드로이드에서는 Termux에 두 파일을 옮긴 뒤 실행합니다.

```sh
bash termux.sh flipflop-mobile-arm64.tar.xz   # 설치 후 실행
bash termux.sh shell                          # 툴 셸
```

## Flipper Zero 연결

USB로 꽂고 메뉴의 **플리퍼에서 가져오기** 또는 `flipflop pull`을 실행하면 SD 카드의 캡처를 `captures/`로 복사합니다.
플리퍼 쪽 파일은 바꾸지 않습니다. PC 이미지에는 공식 앱 빌드 도구 `ufbt`도 들어 있습니다.

## 진단폰 만들기

회사 소유 폰만 사용하세요. `engagement.toml`의 `devices`에 시리얼(UDID)을 등록한 뒤 셸에서 실행합니다.

```sh
flipflop phone list
flipflop phone prep <시리얼>       # 다음 단계를 안내하고 실행. 단계마다 다시 실행
flipflop phone restore <시리얼>    # 안드로이드: 순정 부트 이미지로 복원
```

| 기기 | 처리 |
|---|---|
| 안드로이드 (fastboot 지원) | 언락, Magisk 설치. 언락하면 **데이터가 모두 지워짐** |
| 삼성 | 안내만 (Odin 필요, Knox 영구 변경) |
| iOS 15+ A8~A11 | palera1n 실행 |
| iOS 15~17.3.1 A12~A16, A12/A13은 18.7.1과 26.0.1까지 | Dopamine 3 안내 |
| 그 외 | 공개된 방법이 없으면 없다고 표시 |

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

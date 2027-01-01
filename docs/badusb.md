# BadUSB / HID 모듈 (USB 키보드 페이로드)

물리 접근 엔게이지먼트용. 대상 PC에 꽂으면 FLIPFLOP이 **USB 키보드**로 인식돼
페이로드(DuckyScript 스타일)를 타이핑합니다. `도구 → BadUSB`.

> ⚠️ **승인된 대상만.** 실행은 모두 audit(`badusb_run`)에 기록. 기본 제공
> 페이로드는 무해한 데모 하나뿐 — 엔게이지먼트용 페이로드는 **engagement
> 폴더**(captures)에 두고, 저장소엔 커밋하지 마세요.

## 1. 하드웨어 / 준비
- **라즈베리 파이(USB OTG 지원)** 필요. Pi의 USB-C/마이크로USB를 대상 PC에 연결.
- PC·맥 빌드는 해당 없음(일반 USB 포트는 가젯이 안 됨).

## 2. USB HID 가젯 설정 (`/dev/hidg0`)
커널 USB 가젯(configfs)으로 키보드 HID를 올립니다. `os/` 설치 스크립트에
헬퍼를 넣을 수 있고, 수동으로는:
```sh
sudo modprobe libcomposite
cd /sys/kernel/config/usb_gadget/
sudo mkdir -p flipflop && cd flipflop
echo 0x1d6b | sudo tee idVendor; echo 0x0104 | sudo tee idProduct
sudo mkdir -p functions/hid.usb0
echo 1 | sudo tee functions/hid.usb0/protocol          # keyboard
echo 1 | sudo tee functions/hid.usb0/subclass
echo 8 | sudo tee functions/hid.usb0/report_length
# (표준 키보드 report descriptor를 report_desc에 기록 — 설치 스크립트 참고)
sudo mkdir -p configs/c.1 && sudo ln -s functions/hid.usb0 configs/c.1/
ls /sys/class/udc | sudo tee UDC                        # 가젯 활성화
```
완료되면 `/dev/hidg0`이 생기고 BadUSB 메뉴가 활성화됩니다.

## 3. 페이로드 문법 (DuckyScript 서브셋)
| 명령 | 뜻 |
|---|---|
| `REM ...` / `#` | 주석 |
| `STRING 텍스트` | 그대로 타이핑 |
| `ENTER` `TAB` `ESC` `UP/DOWN/...` `F1~F12` | 특수키 |
| `GUI r` `CTRL ALT DELETE` `CTRL c` | 조합키(수식어 + 키) |
| `DELAY 500` | 500ms 대기 |

예:
```
DELAY 800
STRING FLIPFLOP BadUSB OK
ENTER
```

## 4. 동작 원리
- [`flipflop/badusb.py`](../flipflop/badusb.py): 페이로드를 8바이트 HID 리포트로
  컴파일(`compile_payload`) 후 `/dev/hidg0`에 기록. US 레이아웃.
- 키맵은 순수 함수라 장치 없이도 테스트됨.

## 5. 안 하는 것
- 파괴적 기본 페이로드 미탑재(데모만). 실제 페이로드는 엔게이지먼트 폴더에.
- 미승인 기기 조작 금지 — 승인 범위·audit 전제.

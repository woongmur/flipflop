# FLIPFLOP 핸드헬드 케이스

민트 가로형(M5shark/T-Embed 계열) 2피스 케이스. 파라메트릭 OpenSCAD 소스라
실제 부품을 실측해 변수만 바꾸면 딱 맞게 재생성됩니다.

![조립](../../docs/img/case-assembly.png)

## 구성
- **뚜껑(top)**: 화면창(베젤 리세스) + `FLIPFLOP` 각인 + 6버튼 D-pad 홀 + 코너 나사구멍
- **본체(bottom)**: 보드 스탠드오프 + 18650 배터리 베이 + 코너 나사보스 + 측면 I/O 슬롯
- 조립: **M2.5 셀프탭 나사 4개** (코너)

버튼 배치: `LEFT · OK(중앙) · RIGHT` 가로 + `UP/DOWN` 십자 + `BACK`(우상단).

## ⚠️ 치수 확정 필요 (TBD)
실물 도착 후 `flipflop-case.scad` 상단 변수를 실측값으로 바꾸세요:
기본 내부 치수는 **여유 있게** 잡혀 있습니다(대략 내부 162 × 72 × 28mm,
외형 ~167 × 77 × 31mm — 손에 쥐는 소형 콘솔급). 부품 실측 후 아래 변수만 조정:

| 변수 | 의미 | 기본값 |
|---|---|---|
| `board_w`,`board_l` | Orange Pi Zero 2W 보드 | 30 × 65 |
| `screen_w`,`screen_h` | 화면 **유리 활성영역**(창) (3.5") | 73 × 49 |
| `screen_mod_w`,`screen_mod_h` | 화면 **모듈(PCB) 외곽** — 내부 공간 산정 | 86 × 56 |
| `btn_d` | 택타일 버튼 캡 지름 | 12 |
| `depth` | 본체 내부 깊이(보드+화면+18650) | 28 |

## 렌더 / STL 재생성
```sh
# 미리보기 PNG
openscad -o preview.png -D 'part="assembly"' --viewall --autocenter flipflop-case.scad
# 출력용 STL
openscad -o stl/flipflop-case-top.stl    -D 'part="top"'    flipflop-case.scad
openscad -o stl/flipflop-case-bottom.stl -D 'part="bottom"' flipflop-case.scad
```
`part` = `assembly` | `exploded` | `top` | `bottom`

## 3D 프린트 설정 (권장)
- **재질**: PLA(쉬움) 또는 PETG(튼튼·내열). FDM 충분.
- **레이어**: 0.2mm · **인필**: 20% · **벽**: 3라인
- **서포트**: 거의 불필요. 뚜껑은 **화면면을 바닥으로**(글자·창이 위로 뜨게), 본체는 **열린 쪽을 위로** 놓고 출력.
- 예상 출력비(대행): FDM **₩10,000~25,000** 수준.

## 출력 주문
STL만 있으면 됩니다:
- 국내: 오프린트미 / 3D몬스터 / 크리에이터블 등에 `stl/*.stl` 업로드
- 해외: JLCPCB / PCBWay 3D 프린팅
- 프린터 보유 시: PLA로 바로

## 조립
1. 본체 스탠드오프에 Orange Pi Zero 2W 고정
2. 배터리 베이에 18650 홀더 접착(쓸 경우)
3. 화면을 뚜껑 창에 끼우고(베젤 리세스에 안착), 버튼 캡 6개 삽입
4. 뚜껑을 덮고 코너 M2.5 나사 4개로 체결

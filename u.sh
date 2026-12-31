#!/usr/bin/env bash
# FLIPFLOP 원터치 업데이트 (루팅폰 --root). 긴 주소를 손으로 칠 필요 없게,
# 짧은 한 줄로 이걸 받아 실행하면 아래 과정을 전부 자동으로 한다.
set -e
# 브랜치 기반: 재빌드할 때마다 이 한 줄만 다시 실행하면 최신을 받는다.
RAW="https://raw.githubusercontent.com/woongmur/flipflop/claude/hopeful-newton-i0zc7n"
cd "$HOME"

echo "[1/3] 새 termux.sh 받는 중…"
curl -fL -o termux.sh "$RAW/os/termux.sh"

echo "[2/3] 새 이미지 받는 중 (약 143MB, GitHub 100MB 한도 때문에 조각으로 받아 합침)…"
rm -f flipflop-mobile-arm64.tar.xz flipflop-mobile-arm64.tar.xz.part.*
for p in 00 01; do
    echo "  - 조각 $p"
    curl -fL -o "flipflop-mobile-arm64.tar.xz.part.$p" "$RAW/dist/flipflop-mobile-arm64.tar.xz.part.$p"
done
cat flipflop-mobile-arm64.tar.xz.part.* > flipflop-mobile-arm64.tar.xz
rm -f flipflop-mobile-arm64.tar.xz.part.*

echo "[3/3] 재설치 — su(루트) 권한을 허용해 주세요…"
bash termux.sh --root stop 2>/dev/null || true
bash termux.sh --root reinstall flipflop-mobile-arm64.tar.xz

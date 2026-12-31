#!/usr/bin/env bash
# FLIPFLOP 원터치 업데이트 (루팅폰 --root). 긴 주소를 손으로 칠 필요 없게,
# 짧은 한 줄로 이걸 받아 실행하면 아래 과정을 전부 자동으로 한다.
set -e
SHA=9c0af2d6e612d749ae55be88c3c101e205ed32aa
RAW="https://raw.githubusercontent.com/woongmur/flipflop/$SHA"
cd "$HOME"

echo "[1/3] 새 termux.sh 받는 중…"
curl -fL -o termux.sh "$RAW/os/termux.sh"

echo "[2/3] 새 이미지 받는 중 (약 37MB)…"
curl -fL -o flipflop-mobile-arm64.tar.xz "$RAW/dist/flipflop-mobile-arm64.tar.xz"

echo "[3/3] 재설치 — su(루트) 권한을 허용해 주세요…"
bash termux.sh --root stop 2>/dev/null || true
bash termux.sh --root reinstall flipflop-mobile-arm64.tar.xz

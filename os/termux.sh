#!/usr/bin/env bash
# Run FLIPFLOP on an Android phone inside Termux (no root needed):
#   bash termux.sh flipflop-mobile-arm64.tar.xz   first time: install
#   bash termux.sh                                start the screen
#   bash termux.sh shell                          open a shell with the tools
set -euo pipefail

base=$HOME/flipflop-os
data=$HOME/flipflop-data
command -v proot >/dev/null || pkg install -y proot tar xz-utils

if [ $# -gt 0 ] && [ "$1" != shell ]; then
    [ ! -e "$base" ] || { echo "이미 설치됨: 다시 설치하려면 $base 를 지우세요" >&2; exit 1; }
    mkdir -p "$base.part"
    # Android forbids hard links, so proot turns them into symlinks.
    proot --link2symlink -0 tar -C "$base.part" -xJf "$1"
    mv "$base.part" "$base"
fi
[ -d "$base" ] || { echo "먼저 이미지 파일을 인자로 주세요" >&2; exit 1; }
mkdir -p "$data"

inside() {
    env -u LD_PRELOAD proot --link2symlink --kill-on-exit -0 -r "$base" \
        -b /dev -b /proc -b /sys -b "$data:/data" -w /data \
        /usr/bin/env -i HOME=/data TERM="${TERM:-xterm}" LANG=C.UTF-8 NMAP_UNPRIVILEGED=1 PATH=/usr/bin:/usr/sbin "$@"
}
[ -e "$data/engagement.toml" ] || inside flipflop -e /data init
if [ ! -e "$base/var/lib/flipflop/tools/done" ]; then
    echo "툴을 내려받습니다. 한 번만 하며, 실패하면 다음 실행 때 이어서 합니다."
    inside /usr/lib/flipflop/install-tools || echo "툴 설치를 끝내지 못했습니다. 기본 화면은 쓸 수 있습니다."
fi
[ "${1:-}" != shell ] || { inside /bin/bash -l; exit; }
echo "범위 설정 파일: $data/engagement.toml"
echo "브라우저에서 주소를 열고, 메뉴의 '홈 화면에 추가'를 누르면 앱 아이콘으로 실행됩니다."
inside flipflop -e /data web --app

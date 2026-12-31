#!/usr/bin/env bash
# Run FLIPFLOP on an Android phone inside Termux (no root needed):
#   bash termux.sh flipflop-mobile-arm64.tar.xz   first time: install
#   bash termux.sh                                start the screen
#   bash termux.sh shell                          open a shell with the tools
#
# On a ROOTED phone add --root to run in a real chroot instead of proot. It is
# faster and, unlike proot, gives real privileges: raw sockets (nmap -sS,
# tcpdump) and — with an OTG Wi-Fi adapter — monitor mode / injection, which
# Android's sandbox otherwise blocks.
#   bash termux.sh --root                         run in chroot
#   bash termux.sh --root shell
#   bash termux.sh --root stop                    unmount the chroot binds
# Install (extract) is the same either way; --root only changes how it runs.
#
# To update to a new image, NEVER `rm -rf flipflop-os` by hand: in --root mode
# /dev, /proc, /sys and your data are bind-mounted inside it, and a manual rm as
# root can follow those into the phone's real /dev. Use the safe swap instead:
#   bash termux.sh [--root] reinstall <new .tar.xz>   unmounts first, then swaps
set -euo pipefail

base=$HOME/flipflop-os
data=$HOME/flipflop-data

q() { printf '%q' "$1"; }   # safely quote a value for a `su -c` string

# --root may appear anywhere; strip it from the positional arguments.
use_root=
args=()
for a in "$@"; do
    if [ "$a" = --root ]; then use_root=1; else args+=("$a"); fi
done
set -- ${args[@]+"${args[@]}"}

if [ -n "$use_root" ]; then
    command -v su >/dev/null || { echo "루트(su)가 없습니다. --root 는 루팅폰에서만 됩니다." >&2; exit 1; }
fi

# stop: tear down the chroot bind mounts (root only), then quit.
if [ "${1:-}" = stop ]; then
    [ -n "$use_root" ] || { echo "stop 은 --root 와 함께 쓰세요(proot는 자동 정리됩니다)." >&2; exit 0; }
    su -c "
b=$(q "$base")
for t in data dev/pts dev proc sys; do
    grep -q \" \$b/\$t \" /proc/self/mounts 2>/dev/null && { umount \"\$b/\$t\" 2>/dev/null || umount -l \"\$b/\$t\" 2>/dev/null; }
done
" && echo "chroot 마운트 해제 완료."
    exit 0
fi

# reinstall: safely replace an existing install. Tear down the chroot binds
# FIRST, then refuse unless nothing under $base is still mounted — so the delete
# can never follow a bind mount into the phone's real /dev, /proc or /sys.
if [ "${1:-}" = reinstall ]; then
    [ -n "${2:-}" ] || { echo "사용법: bash termux.sh ${use_root:+--root }reinstall <새 .tar.xz>" >&2; exit 2; }
    [ -f "$2" ] || { echo "이미지 파일을 찾을 수 없습니다: $2" >&2; exit 1; }
    if [ -n "$use_root" ]; then
        su -c "
b=$(q "$base")
for t in data dev/pts dev proc sys; do
    grep -q \" \$b/\$t \" /proc/self/mounts 2>/dev/null && { umount \"\$b/\$t\" 2>/dev/null || umount -l \"\$b/\$t\" 2>/dev/null; }
done
" || true
    fi
    if grep -F " $base/" /proc/self/mounts >/dev/null 2>&1; then
        echo "중단: $base 아래에 아직 마운트가 남아 있습니다." >&2
        echo "먼저 'bash termux.sh --root stop' 을 실행한 뒤 다시 시도하세요(폰 /dev 보호)." >&2
        exit 1
    fi
    # --root로 설치하면 chroot 안에서 root가 만든 파일(0700 samba/private 등)이 남아,
    # 일반 사용자의 rm은 Permission denied가 난다. 마운트가 없음을 확인했으니 root로 지운다.
    if [ -n "$use_root" ]; then
        su -c "rm -rf $(q "$base")" || { echo "옛 설치 삭제 실패(권한). 'su' 가 되는지 확인하세요." >&2; exit 1; }
    else
        rm -rf "$base"
    fi
    echo "옛 설치를 안전하게 제거했습니다(데이터 $data 는 유지). 새 이미지를 설치합니다…"
    set -- "$2"
fi

command -v proot >/dev/null || pkg install -y proot tar xz-utils

# --- install: extract the rootfs (always via proot; works without root) ---
if [ $# -gt 0 ] && [ "$1" != shell ]; then
    [ ! -e "$base" ] || { echo "이미 설치됨. 새 버전으로 바꾸려면: bash termux.sh ${use_root:+--root }reinstall $1" >&2; exit 1; }
    rm -rf "$base.part" 2>/dev/null   # clean any leftover from an interrupted extract (proot-owned)
    mkdir -p "$base.part"
    # Android forbids hard links, so proot turns them into symlinks.
    proot --link2symlink -0 tar -C "$base.part" -xJf "$1"
    mv "$base.part" "$base"
fi
[ -d "$base" ] || { echo "먼저 이미지 파일을 인자로 주세요" >&2; exit 1; }
mkdir -p "$data"

if [ -n "$use_root" ]; then
    echo "루트(chroot) 모드: raw 소켓·모니터 모드 사용 가능." >&2
    # Run inside a real chroot as root. The bind mounts are idempotent (guarded
    # by /proc/self/mounts) so repeated runs do not stack; `--root stop` clears
    # them. busybox is a fallback for ROMs whose toybox mount lacks bind.
    inside() {
        local argv; printf -v argv ' %q' "$@"
        su -c "
set -e
b=$(q "$base"); d=$(q "$data")
mkdir -p \"\$b/dev/pts\" \"\$b/data\"
for src_dst in /dev:dev /proc:proc /sys:sys; do
    s=\${src_dst%%:*}; t=\${src_dst##*:}
    grep -q \" \$b/\$t \" /proc/self/mounts 2>/dev/null || \
        mount -o bind \"\$s\" \"\$b/\$t\" 2>/dev/null || \
        busybox mount -o bind \"\$s\" \"\$b/\$t\" 2>/dev/null || true
done
grep -q \" \$b/dev/pts \" /proc/self/mounts 2>/dev/null || mount -t devpts devpts \"\$b/dev/pts\" 2>/dev/null || true
grep -q \" \$b/data \" /proc/self/mounts 2>/dev/null || \
    mount -o bind \"\$d\" \"\$b/data\" 2>/dev/null || \
    busybox mount -o bind \"\$d\" \"\$b/data\" 2>/dev/null || true
exec chroot \"\$b\" /usr/bin/env -i HOME=/data TERM=$(q "${TERM:-xterm}") LANG=C.UTF-8 NMAP_PRIVILEGED=1 PATH=/usr/bin:/usr/sbin$argv
"
    }
else
    inside() {
        env -u LD_PRELOAD proot --link2symlink --kill-on-exit -0 -r "$base" \
            -b /dev -b /proc -b /sys -b "$data:/data" -w /data \
            /usr/bin/env -i HOME=/data TERM="${TERM:-xterm}" LANG=C.UTF-8 NMAP_UNPRIVILEGED=1 PATH=/usr/bin:/usr/sbin "$@"
    }
fi

[ -e "$data/engagement.toml" ] || inside flipflop -e /data init
if [ ! -e "$base/var/lib/flipflop/tools/done" ]; then
    echo "툴을 내려받습니다. 한 번만 하며, 실패하면 다음 실행 때 이어서 합니다."
    inside /usr/lib/flipflop/install-tools || echo "툴 설치를 끝내지 못했습니다. 기본 화면은 쓸 수 있습니다."
fi
[ "${1:-}" != shell ] || { inside /bin/bash -l; exit; }
echo "범위 설정 파일: $data/engagement.toml"
inside flipflop -e /data web

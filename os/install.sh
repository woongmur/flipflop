#!/bin/bash
# Install FLIPFLOP onto an already-running Linux system (Debian/Ubuntu/Armbian,
# arm64 or amd64). Use this for boards the prebuilt image does not cover
# (Radxa Zero 3W, Orange Pi Zero 2W, a Raspberry Pi on Raspberry Pi OS, ...):
# flash that board's own Linux, boot it, then run this once as root.
#
#   sudo os/install.sh                 # handheld: FLIPFLOP full-screen on tty1 (default)
#   sudo os/install.sh --mode desktop  # FLIPFLOP in a window (needs a desktop already)
#   sudo os/install.sh --mode web      # no console takeover; you run `flipflop web`
#   sudo os/install.sh --buttons       # also wire GPIO buttons to the six keys (handheld)
#   sudo os/install.sh --tools "base packet radio hardware"   # which tool lists to fetch
#
# FLIPFLOP_PASSWORD (optional) sets the unlock/sudo password; 10+ chars, else both stay
# locked. The screen runs as the unprivileged `flip` user, created here if missing.
#
# It does NOT touch the kernel, bootloader or partitions: the board's own Linux owns
# those. Small SPI panels and physical buttons are board-specific (device-tree
# overlays) and are configured separately once the hardware is known.
set -euo pipefail

mode=handheld
tools="base packet radio hardware"
buttons=''
while [ $# -gt 0 ]; do
    case $1 in
        --mode)    mode=${2:-};  shift 2 ;;
        --tools)   tools=${2:-}; shift 2 ;;
        --buttons) buttons=1;    shift ;;    # wire GPIO buttons to the six keys
        *) echo "모르는 옵션: $1" >&2; exit 2 ;;
    esac
done
case $mode in handheld|desktop|web) ;; *) echo "모드는 handheld|desktop|web" >&2; exit 2 ;; esac
[ "$(id -u)" = 0 ] || { echo "root로 실행하세요 (sudo os/install.sh ...)" >&2; exit 1; }

here=$(cd "$(dirname "$0")" && pwd)
repo=$(dirname "$here")

# FLIPFLOP wants 3.11+ (stdlib TOML). On 3.9/3.10 — e.g. ArkOS/AmberELEC on
# RK3326 handhelds — it still runs once the `tomli` backport is present, which
# we install below. Reject only older than 3.9.
pyver=$(python3 - <<'PY' 2>/dev/null
import sys
print("%d.%d" % sys.version_info[:2]) if sys.version_info[:2] >= (3, 9) else sys.exit(1)
PY
) || { echo "python3 (3.9 이상)이 필요합니다. 먼저 설치하세요." >&2; exit 1; }
need_tomli=$(python3 - <<'PY'
import sys
print("1" if sys.version_info[:2] < (3, 11) else "")
PY
)

# --- packages -------------------------------------------------------------
# The distro already carries kernel/init/bootloader, so we add only FLIPFLOP's
# own needs. Core first (fail hard); the rest best-effort (names vary by distro).
export DEBIAN_FRONTEND=noninteractive
if command -v apt-get >/dev/null; then
    apt-get update || echo "apt update 실패 — 설치된 패키지로 계속합니다" >&2
    core=(sudo kbd fonts-nanum-coding iputils-ping libcap2-bin ca-certificates)
    apt-get install -y --no-install-recommends "${core[@]}" \
        || echo "일부 핵심 패키지 설치 실패 — 계속합니다(기능이 일부 제한될 수 있음)" >&2
    extra=(network-manager wpasupplicant adb fastboot libimobiledevice-utils usbmuxd)
    [ "$mode" = handheld ] && extra+=(kmscon libgl1-mesa-dri)
    [ "$mode" = desktop ]  && extra+=(python3-tk)
    [ -n "$need_tomli" ]   && extra+=(python3-tomli)   # TOML reader on py3.9/3.10
    [ -n "$buttons" ]      && extra+=(python3-libgpiod python3-evdev gpiod)  # GPIO buttons
    for p in "${extra[@]}"; do
        apt-get install -y --no-install-recommends "$p" \
            || echo "선택 패키지 없음/실패(건너뜀): $p" >&2
    done
else
    echo "apt-get이 없는 배포판입니다. python3·sudo·libcap2-bin·kmscon을 직접 설치했는지 확인하세요." >&2
fi

# On 3.9/3.10, scope parsing needs tomli. Make sure it is importable; if the
# distro package was missing, fall back to pip so install does not half-finish.
if [ -n "$need_tomli" ] && ! python3 -c 'import tomli' 2>/dev/null \
                        && ! python3 -c 'import tomllib' 2>/dev/null; then
    python3 -m pip install --break-system-packages tomli 2>/dev/null \
        || python3 -m pip install tomli 2>/dev/null \
        || echo "tomli 설치 실패 — 'pip install tomli'를 수동으로 하세요(파이썬 ${pyver})." >&2
fi

# --- application + support files -----------------------------------------
install -d /opt/flipflop
rm -rf /opt/flipflop/flipflop
cp -r --no-preserve=ownership "$repo/flipflop" /opt/flipflop/
find /opt/flipflop -name __pycache__ -prune -exec rm -rf {} +
cp -r --no-preserve=ownership "$here/files/common/." /
cp -r --no-preserve=ownership "$here/files/device/." /
# GPIO buttons: the daemon, its config template and service (config is board-specific).
[ -z "$buttons" ] || cp -r --no-preserve=ownership "$here/files/orangepi/." /

install -d /usr/share/flipflop/tools
for list in $tools; do
    if [ -e "$here/tools/$list.txt" ]; then
        cp "$here/tools/$list.txt" /usr/share/flipflop/tools/
    else
        echo "툴 목록 없음(건너뜀): $list" >&2
    fi
done
printf 'pyflipper==0.22\n' > /usr/share/flipflop/tools/pip

# --- the unprivileged screen user ----------------------------------------
if ! id flip >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash flip   # no password: console only
fi
usermod -aG plugdev,dialout,systemd-journal flip 2>/dev/null || true

# --- sudo + unprivileged ICMP --------------------------------------------
chmod 440 /etc/sudoers.d/flip
visudo -cq
[ ! -d /etc/sysctl.d ] || sysctl --system >/dev/null 2>&1 || true

# --- optional unlock/sudo password ---------------------------------------
pw=${FLIPFLOP_PASSWORD:-}; unset FLIPFLOP_PASSWORD
if [ -n "$pw" ]; then
    [ ${#pw} -ge 10 ] || { echo "비밀번호는 10자 이상이어야 합니다" >&2; exit 1; }
    printf 'root:%s\n' "$pw" | chpasswd
    printf '%s\n' "$pw" | /usr/bin/flipflop passwd
fi

# --- services -------------------------------------------------------------
# No flipflop-grow: the board's distro already owns its root filesystem.
systemctl daemon-reload
systemctl enable flipflop-tools >/dev/null      # first-boot tool download
case $mode in
    handheld)
        systemctl enable flipflop-console flipflop-shell >/dev/null
        for u in getty@tty1.service autovt@tty2.service kmsconvt@tty1.service; do
            systemctl mask "$u" >/dev/null 2>&1 || true
        done
        btn=""
        if [ -n "$buttons" ]; then
            echo uinput > /etc/modules-load.d/flipflop-uinput.conf   # virtual keyboard
            modprobe uinput 2>/dev/null || true
            systemctl enable flipflop-buttons >/dev/null 2>&1 || true
            btn=" 버튼을 쓰려면 /etc/flipflop/buttons.conf 의 칩/오프셋을 네 배선에 맞게 고치고(gpioinfo 로 확인) 'sudo systemctl restart flipflop-buttons'."
        fi
        msg="부팅/재시작하면 tty1에 FLIPFLOP 화면이 뜹니다(셸은 tty2). 화면이 안 뜨면 이 보드가 /dev/fb0 를 제공하는지(HDMI/KMS) 확인하세요. 소형 SPI 패널이면 보드별 오버레이 설정이 더 필요합니다.$btn"
        ;;
    desktop)
        cp -r --no-preserve=ownership "$here/files/desktop/." / 2>/dev/null || true
        msg="데스크탑 로그인 후 FLIPFLOP이 창으로 자동 실행됩니다. 바로 열려면: flipflop -e engagement gui"
        ;;
    web)
        msg="콘솔을 가져가지 않았습니다. 실행:  flipflop web   (브라우저로 표시되는 주소 접속)"
        ;;
esac

echo
echo "설치 완료 (mode=$mode)."
echo "$msg"
echo "툴은 첫 유선 인터넷 연결 시 자동으로 내려받습니다(수동: sudo /usr/lib/flipflop/install-tools)."

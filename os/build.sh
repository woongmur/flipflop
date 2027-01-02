#!/bin/bash
# Build a FLIPFLOP OS image. Run as root on Ubuntu 24.04+:
#   os/build.sh pc|pi|mobile          work image; downloads its tools on first boot
#   os/build.sh pc|pi --bundle        the same with every tool inside, for offline sites
#   os/build.sh pc|pi --lab           deliberately vulnerable training target
# FLIPFLOP_PASSWORD sets the unlock/sudo password; without it you are asked.
set -euo pipefail

# An interrupted build leaves the host's /dev, /proc and /sys mounted inside the
# work folder. Detach them first, and never delete through a mount.
clean_up() {
    local dir=$1 mounts
    mounts=$(awk -v d="$dir/" 'index($5, d) == 1 {print $5}' /proc/self/mountinfo | sort -r)
    while read -r mount; do
        [ -n "$mount" ] || continue
        mount --make-private "$mount" 2>/dev/null || true
        umount -l "$mount" 2>/dev/null || true
    done <<< "$mounts"
    if grep -qF " $dir/" /proc/self/mountinfo; then
        echo "마운트가 남아 있어 지우지 않았습니다: $dir" >&2
    else
        rm -rf --one-file-system "$dir"
    fi
}

# Fail fast if a host build tool is missing, instead of dying mid-build after a
# long download. Maps each command to the Debian/Ubuntu/Kali package that ships it.
require_host_tools() {
    local miss=() pkgs_missing=() entry cmd pkg
    local need=(mmdebstrap:mmdebstrap mkfs.vfat:dosfstools mcopy:mtools
                mkfs.ext4:e2fsprogs sfdisk:util-linux)
    [ "$target" = pc ] && need+=(grub-mkstandalone:grub-common)
    for entry in "${need[@]}"; do
        cmd=${entry%%:*}; pkg=${entry#*:}
        command -v "$cmd" >/dev/null 2>&1 ||
            { miss+=("$cmd  →  $pkg"); pkgs_missing+=("$pkg"); }
    done
    # grub-mkstandalone also needs the x86_64-efi module set for a PC EFI image.
    if [ "$target" = pc ] && [ ! -d /usr/lib/grub/x86_64-efi ]; then
        miss+=("grub x86_64-efi 모듈  →  grub-efi-amd64-bin")
        pkgs_missing+=(grub-efi-amd64-bin)
    fi
    if [ ${#miss[@]} -gt 0 ]; then
        echo "빌드에 필요한 호스트 도구가 없습니다:" >&2
        printf '  %s\n' "${miss[@]}" >&2
        echo "설치(데비안/우분투/Kali): sudo apt install -y ${pkgs_missing[*]}" >&2
        exit 1
    fi
}

main() {  # parsed whole before it runs, so editing this file mid-build is safe

target=${1:-} lab='' bundle=''
case ${2:-} in
    '') ;;
    --lab) lab=-lab ;;
    --bundle) bundle=-bundle ;;
    *) echo "모르는 옵션: $2" >&2; exit 2 ;;
esac
case $target in
    pc)     arch=amd64 kernel=linux-image-generic tools="base packet radio radio-pc hardware heavy" pip="pyflipper==0.22 ufbt==0.2.6" ;;
    pi)     arch=arm64 kernel=linux-image-raspi,linux-firmware-raspi,linux-firmware tools="base packet radio hardware gpio" pip="pyflipper==0.22" ;;
    mobile) arch=arm64 kernel= tools=base pip= ;;
    *)      echo "usage: $0 pc|pi [--bundle|--lab] | mobile" >&2; exit 2 ;;
esac
[ $target != mobile ] || [ -z "$lab$bundle" ] || { echo "mobile에는 추가 옵션이 없습니다" >&2; exit 2; }
# The PC image boots a desktop (like Kali) with FLIPFLOP in a window; the
# handheld targets (pi, mobile) and the vulnerable lab box stay full-screen.
desktop=''; [ $target = pc ] && [ -z "$lab" ] && desktop=1
[ "$(id -u)" = 0 ] || { echo "root로 실행하세요" >&2; exit 1; }
require_host_tools   # fail now, not 13 minutes in

password=
if [ $target != mobile ] && [ -z "$lab" ]; then
    password=${FLIPFLOP_PASSWORD:-}
    if [ -z "$password" ] && [ -t 0 ]; then
        read -rsp "언락/sudo 비밀번호 (10자 이상, 비우면 둘 다 잠김): " password; echo
        read -rsp "한 번 더: " again; echo
        [ "$password" = "$again" ] || { echo "두 비밀번호가 다릅니다" >&2; exit 1; }
    fi
    [ -z "$password" ] || [ ${#password} -ge 10 ] || { echo "10자 이상이어야 합니다" >&2; exit 1; }
    [ -n "$password" ] || echo "비밀번호 없음: 폰 언락과 sudo가 잠긴 이미지를 만듭니다" >&2
fi
unset FLIPFLOP_PASSWORD

here=$(cd "$(dirname "$0")" && pwd)
repo=$(dirname "$here")
out=${OUT:-$repo/out}
suite=noble
if [ $arch = amd64 ]; then mirror=http://archive.ubuntu.com/ubuntu; else mirror=http://ports.ubuntu.com/ubuntu-ports; fi
mirror=${MIRROR:-$mirror}
mkdir -p "$out"
work=$(mktemp -d "$out/.build-$target.XXXXXX")
trap "clean_up '$work'" EXIT
root=$work/root

[ -z "$bundle" ] || python3 -m pip --version >/dev/null || { echo "호스트에 python3-pip이 필요합니다" >&2; exit 1; }
pkgs=apt,ubuntu-keyring,python3,adduser,ca-certificates,tzdata,nano,less,iproute2,openssh-client,git
if [ $target != mobile ]; then
    pkgs+=,$kernel,initramfs-tools,zstd,systemd-sysv,dbus,libpam-systemd,systemd-timesyncd,udev,kmod
    pkgs+=,sudo,network-manager,wpasupplicant,kbd,kmscon,libgl1-mesa-dri,fonts-nanum-coding,cloud-guest-utils,fdisk
    pkgs+=,adb,fastboot,android-sdk-platform-tools-common,libimobiledevice-utils
    pkgs+=,iputils-ping,libcap2-bin
fi
# Desktop environment for the PC image: a windowed Kali-style session.
[ -z "$desktop" ] || pkgs+=,xserver-xorg,xinit,xfce4,xfce4-terminal,xfce4-goodies,lightdm,lightdm-gtk-greeter,dbus-x11,python3-tk,network-manager-gnome,policykit-1,epiphany-browser,xdg-utils
[ -z "$lab" ] || tools= pip=      # a target does not need an attacker's tools
# Bake the tool lists into the image at build time for --bundle and for mobile.
# mmdebstrap installs and configures them under qemu with a proper dpkg
# environment, so the phone never runs the fragile first-boot apt install inside
# proot/chroot (where ucf/libibverbs1 maintainer scripts fail).
bake=''; { [ -n "$bundle" ] || [ "$target" = mobile ]; } && bake=1
for list in ${bake:+$tools}; do
    pkgs+=,$(grep -v '^#' "$here/tools/$list.txt" | xargs | tr ' ' ,)
done

hooks=()
# usbmuxd's preinst needs adduser but does not declare it, so install it afterwards.
[ $target = mobile ] || hooks+=(--customize-hook='APT_CONFIG=$MMDEBSTRAP_APT_CONFIG apt-get install --yes usbmuxd')
sources=()
for pocket in $suite $suite-updates $suite-security; do
    sources+=("deb $mirror $pocket main restricted universe multiverse")
done
mmdebstrap --mode=root --architectures=$arch --variant=minbase --include="$pkgs" \
    --aptopt='APT::Install-Recommends "false"' "${hooks[@]}" $suite "$root" "${sources[@]}"

# The build machine's proxy settings and identity must not ship.
rm -f "$root/etc/apt/apt.conf.d/99mmdebstrap"
[ ! -e "$root/etc/machine-id" ] || : > "$root/etc/machine-id"
echo flipflop > "$root/etc/hostname"
printf '127.0.0.1 localhost flipflop\n::1 localhost\n' > "$root/etc/hosts"
chroot "$root" useradd --create-home --shell /bin/bash flip   # no password: console only

install -d "$root/opt/flipflop"
cp -r --no-preserve=ownership "$repo/flipflop" "$root/opt/flipflop/"
[ ! -d "$repo/samples" ] || cp -r --no-preserve=ownership "$repo/samples" "$root/opt/flipflop/"
find "$root/opt/flipflop" -name __pycache__ -prune -exec rm -rf {} +
cp -r --no-preserve=ownership "$here/files/common/." "$root/"
install -d "$root/usr/share/flipflop/tools"
for list in $tools; do cp "$here/tools/$list.txt" "$root/usr/share/flipflop/tools/"; done
[ -z "$pip" ] || printf '%s\n' $pip > "$root/usr/share/flipflop/tools/pip"

if [ $target = mobile ]; then
    # Android apps cannot change user, which apt's download sandbox needs.
    echo 'APT::Sandbox::User "root";' > "$root/etc/apt/apt.conf.d/91flipflop-android"
    # Android has no resolv.conf to share. Edit this for internal DNS.
    rm -f "$root/etc/resolv.conf"
    echo 'nameserver 1.1.1.1' > "$root/etc/resolv.conf"
    # The tools above are already installed and configured by mmdebstrap. Mark the
    # first-boot installer's state so it does not reinstall them in proot/chroot on
    # the phone (which is where the maintainer scripts were failing).
    install -d "$root/var/lib/flipflop/tools"
    for list in $tools; do touch "$root/var/lib/flipflop/tools/$list"; done
    touch "$root/var/lib/flipflop/tools/done"
    XZ_OPT=-T0 tar -C "$root" --numeric-owner --exclude='./dev/*' -cJf "$work/rootfs.tar.xz" .
    mv "$work/rootfs.tar.xz" "$out/flipflop-mobile-arm64.tar.xz"
    ls -lh "$out/flipflop-mobile-arm64.tar.xz"
    cat <<'HINT'

설치(안드로이드, 루팅 불필요):
  1) 폰에 Termux를 설치하세요(F-Droid 권장).
  2) os/termux.sh 와 이 .tar.xz 를 폰으로 옮기세요.
  3) Termux에서:  bash termux.sh flipflop-mobile-arm64.tar.xz   # 최초 1회 설치
                  bash termux.sh                                # 실행
HINT
    exit
fi

cp -r --no-preserve=ownership "$here/files/device/." "$root/"
chroot "$root" usermod -aG plugdev,dialout,systemd-journal flip
if [ -n "$desktop" ]; then
    cp -r --no-preserve=ownership "$here/files/desktop/." "$root/"
    chroot "$root" groupadd -f autologin
    chroot "$root" groupadd -f nopasswdlogin
    chroot "$root" usermod -aG autologin,nopasswdlogin flip
    # Put the three FLIPFLOP launchers on flip's desktop, owned and executable.
    install -d -m 755 "$root/home/flip/Desktop"
    for a in flipflop-dashboard flipflop-console flipflop; do
        cp "$root/usr/share/applications/$a.desktop" "$root/home/flip/Desktop/"
    done
    chmod +x "$root/home/flip/Desktop/"*.desktop
    chroot "$root" chown -R flip:flip /home/flip/Desktop
fi
if [ -n "$bundle" ]; then
    python3 -m pip download -q --only-binary :all: --python-version 3.12 -d "$root/tmp/wheels" $pip
    chroot "$root" /usr/lib/flipflop/install-tools --setup
    rm -rf "$root/tmp/wheels"
fi
if [ -n "$password" ]; then
    printf 'root:%s\n' "$password" | chroot "$root" chpasswd
    printf '%s\n' "$password" | chroot "$root" /usr/bin/flipflop passwd
fi
if [ -n "$lab" ]; then
    cp -r --no-preserve=ownership "$here/files/lab/." "$root/"
    chroot "$root" useradd --create-home --shell /usr/sbin/nologin labweb
    flags=$out/flipflop-lab-$target-flags.txt
    : > "$flags"
    for path in home/labweb/flag.txt root/flag.txt; do
        flag="FLIP{$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')}"
        echo "$flag" > "$root/$path"
        echo "/$path $flag" >> "$flags"
    done
    chmod 600 "$root/root/flag.txt" "$flags"
    systemctl --root="$root" enable flipflop-lab-web
fi
chmod 440 "$root"/etc/sudoers.d/*
chroot "$root" visudo -cq
systemctl --root="$root" enable flipflop-grow flipflop-tools flipflop-update.timer NetworkManager systemd-timesyncd
if [ -n "$desktop" ]; then
    systemctl --root="$root" enable lightdm
    systemctl --root="$root" set-default graphical.target
else
    systemctl --root="$root" enable flipflop-console flipflop-shell
    systemctl --root="$root" mask getty@tty1.service kmsconvt@tty1.service autovt@tty2.service
fi

uuid=$(cat /proc/sys/kernel/random/uuid)
echo "UUID=$uuid / ext4 defaults,noatime 0 1" > "$root/etc/fstab"
args="root=UUID=$uuid rootwait rw quiet"
boot=$work/boot
mkdir "$boot"

if [ $target = pc ]; then
    cat > "$work/grub.cfg" <<CFG
insmod part_gpt
insmod ext2
search --no-floppy --fs-uuid --set=root $uuid
linux /boot/vmlinuz $args
initrd /boot/initrd.img
boot
CFG
    mkdir -p "$boot/EFI/BOOT"
    grub-mkstandalone -O x86_64-efi -o "$boot/EFI/BOOT/BOOTX64.EFI" "boot/grub/grub.cfg=$work/grub.cfg"
    label=gpt type=U
else
    version=$(basename "$(readlink -f "$root/boot/vmlinuz")" | sed 's/^vmlinuz-//')
    dtb=$root/usr/lib/firmware/$version/device-tree
    cp -r "$root"/usr/lib/linux-firmware-raspi/* "$dtb/overlays" "$boot/"
    cp "$dtb"/broadcom/*.dtb "$boot/"
    cp -L "$root/boot/vmlinuz" "$root/boot/initrd.img" "$boot/"
    echo "console=tty1 $args" > "$boot/cmdline.txt"
    cat > "$boot/config.txt" <<'CFG'
arm_64bit=1
kernel=vmlinuz
initramfs initrd.img followkernel
dtoverlay=vc4-kms-v3d
disable_overscan=1
CFG
    # The boot partition holds copies, so take kernel updates by rebuilding.
    chroot "$root" apt-mark hold linux-image-raspi linux-firmware-raspi
    label=dos type=c
fi

# Assemble the disk from files, so no loop device is needed.
boot_mb=512
root_mb=$(( $(du -sm "$root" | cut -f1) * 5 / 4 + 512 ))
truncate -s ${boot_mb}M "$work/boot.img"
mkfs.vfat -F 32 -n FLIPBOOT "$work/boot.img" >/dev/null
mcopy -s -i "$work/boot.img" "$boot"/* ::/
truncate -s ${root_mb}M "$work/root.img"
# GRUB 2.12 cannot read these two newer ext4 features.
mkfs.ext4 -q -U "$uuid" -L FLIPFLOP -O '^metadata_csum_seed,^orphan_file' -d "$root" "$work/root.img"

img=$work/disk.img
truncate -s $((boot_mb + root_mb + 2))M "$img"
sfdisk -q "$img" <<PART
label: $label
start=1MiB, size=${boot_mb}MiB, type=$type
start=$((boot_mb + 1))MiB, size=${root_mb}MiB, type=L
PART
dd if="$work/boot.img" of="$img" bs=1M seek=1 conv=notrunc,sparse status=none
dd if="$work/root.img" of="$img" bs=1M seek=$((boot_mb + 1)) conv=notrunc,sparse status=none
mv "$img" "$out/flipflop$lab$bundle-$target-$arch.img"
out_img="$out/flipflop$lab$bundle-$target-$arch.img"
ls -lsh "$out_img"
echo
echo "설치(아래 /dev/sdX 는 반드시 lsblk 로 대상 장치를 확인하고 바꾸세요. 틀리면 디스크가 지워집니다):"
echo "  sudo dd if=$out_img of=/dev/sdX bs=4M status=progress conv=fsync"
if [ $target = pc ]; then
    echo "그 USB로 PC를 UEFI 부팅하세요. 서명되지 않은 GRUB이라 '보안 부팅(Secure Boot)'은 꺼야 합니다."
    [ -z "$desktop" ] || echo "부팅하면 데스크탑(XFCE)으로 들어갑니다. 앱 메뉴의 FLIPFLOP Dashboard(웹)·Console(TUI)·Device(창) 중 골라 쓰고, 툴은 메뉴·터미널에서 씁니다. 대시보드 서버는 자동 실행됩니다."
else
    echo "또는 Raspberry Pi Imager에서 'Use custom'으로 이 .img 를 고르세요. SD를 Pi에 넣고 부팅하면 됩니다."
fi
echo "첫 부팅에 루트 파티션이 디스크 전체로 자동 확장되고, 유선 인터넷이면 툴을 바로 내려받습니다."
}

main "$@"; exit

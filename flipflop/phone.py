"""Turn a company-owned phone into a test device (Magisk / palera1n).

Nothing here bypasses a phone's own protection: USB debugging, "Trust this
computer" and the bootloader's unlock prompt are all accepted on the phone.
Every step that changes a phone needs its serial listed in engagement.toml.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import secret
from .core import Engagement, clean
from .scope import ScopeError

MAGISK = "com.topjohnwu.magisk"
SERIAL = re.compile(r"[A-Za-z0-9._:-]{4,64}")
# HardwarePlatform -> Apple chip generation (X/Z variants share a number)
CHIPS = {"s5l8960x": 7, "t7000": 8, "t7001": 8, "s8000": 9, "s8001": 9, "s8003": 9, "t8010": 10,
         "t8011": 10, "t8015": 11, "t8020": 12, "t8027": 12, "t8030": 13, "t8101": 14, "t8103": 14,
         "t8110": 15, "t8112": 15, "t8120": 16}

# Public iOS jailbreaks we route to, by chip (A-number) and iOS version.
# checkm8 tools use the A7-A11 bootrom exploit, so they do not care about the
# iOS version for patching and are the most reliable; palera1n is the only one
# FLIPFLOP runs itself. The rest install as a sideloaded app on the phone, which
# USB cannot drive, so we give guidance. The `access` column is what matters for
# testing: "rootful" writes to the real / (fullest access, best for a lab),
# "rootless" confines changes to /var/jb (all modern non-checkm8 iOS allows),
# "both" lets palera1n pick. Prefer rootful where the hardware still allows it.
# Ranges route to the right tool; always verify the exact device and build on
# the tool's own support list.
#          name         chip      iOS version         family     access     step
IOS_TOOLS = (
    ("palera1n",   8, 11, (15, 0, 0), (18, 9, 9), "checkm8",  "both",     "palera1n"),
    ("checkra1n",  7, 11, (12, 0, 0), (14, 8, 1), "checkm8",  "rootful",  ""),
    ("unc0ver",    7, 13, (11, 0, 0), (14, 8, 1), "sideload", "rootful",  ""),
    ("Taurine",    9, 14, (14, 0, 0), (14, 8, 1), "sideload", "rootful",  ""),
    ("Odyssey",    7, 13, (13, 0, 0), (13, 7, 0), "sideload", "rootful",  ""),
    ("Chimera",    7, 12, (12, 0, 0), (12, 5, 7), "sideload", "rootful",  ""),
    ("Electra",    7, 11, (11, 0, 0), (11, 4, 1), "sideload", "rootful",  ""),
    ("Dopamine",  12, 16, (15, 0, 0), (17, 3, 1), "sideload", "rootless", ""),   # A12-A16
    ("Dopamine",  12, 13, (15, 0, 0), (18, 7, 1), "sideload", "rootless", ""),   # A12/A13 further
    ("Dopamine",  12, 13, (26, 0, 0), (26, 0, 1), "sideload", "rootless", ""),   # and iOS 26.0-26.0.1
)


class PhoneError(Exception):
    """A step cannot continue; the message says what to do."""


@dataclass
class Phone:
    serial: str
    os: str                  # "android" or "ios"
    state: str               # "ready", "untrusted" or "fastboot"
    model: str = ""
    version: str = ""
    facts: dict[str, str] = field(default_factory=dict)


@dataclass
class Plan:
    tool: str
    summary: str
    notes: list[str]
    step: str = ""           # what `prep` would do next; empty when nothing is automated


def sh(*args: str, timeout: float = 30) -> str:
    """Run a tool and return its output. fastboot reports on stderr."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    except FileNotFoundError:
        raise PhoneError(f"{args[0]} 명령이 설치되어 있지 않습니다") from None
    except subprocess.TimeoutExpired:
        raise PhoneError(f"{args[0]} 응답이 없습니다. 케이블과 폰 화면을 확인하세요") from None
    out = (done.stdout + done.stderr).strip()
    if done.returncode:
        raise PhoneError(f"{args[0]} 실패: {clean(out)[-200:]}")
    return out


# --- detection -------------------------------------------------------------

def scan() -> list[Phone]:
    found = []
    if shutil.which("adb"):
        for line in sh("adb", "devices").splitlines():
            serial, _, state = line.partition("\t")
            if state == "device":
                found.append(_android(serial))
            elif state:
                found.append(Phone(serial, "android", "untrusted"))
    if shutil.which("fastboot"):
        found += [Phone(line.split()[0], "android", "fastboot")
                  for line in sh("fastboot", "devices").splitlines() if line.strip().endswith("fastboot")]
    if shutil.which("idevice_id"):
        try:
            udids = sh("idevice_id", "-l").split()
        except PhoneError:       # exits non-zero when usbmuxd is idle
            udids = []
        found += [_ios(u) for u in udids]
    return found


def _android(serial: str) -> Phone:
    props = dict(re.findall(r"^\[(.+?)\]: \[(.*)\]\r?$", sh("adb", "-s", serial, "shell", "getprop"), re.M))
    rooted = "yes" if "/su" in sh("adb", "-s", serial, "shell", "command -v su || true") else "no"
    get = props.get
    return Phone(serial, "android", "ready", clean(f"{get('ro.product.manufacturer', '')} {get('ro.product.model', '')}"),
                 clean(get("ro.build.version.release", "")), {
        "maker": get("ro.product.manufacturer", "").lower(), "build": get("ro.build.fingerprint", ""),
        "unlocked": "yes" if get("ro.boot.flash.locked") == "0" or get("ro.boot.verifiedbootstate") == "orange" else "no",
        "oem": get("sys.oem_unlock_allowed", ""), "rooted": rooted,
        # Devices that launched with Android 13 or later keep the ramdisk in init_boot.
        "partition": "init_boot" if int(get("ro.product.first_api_level") or 0) >= 33 else "boot"})


def _ios(udid: str) -> Phone:
    try:
        info = dict(line.split(": ", 1) for line in sh("ideviceinfo", "-u", udid).splitlines() if ": " in line)
    except PhoneError:
        return Phone(udid, "ios", "untrusted")
    return Phone(udid, "ios", "ready", clean(info.get("ProductType", "")), clean(info.get("ProductVersion", "")),
                 {"chip": info.get("HardwarePlatform", ""), "passcode": info.get("PasswordProtected", "")})


# --- planning --------------------------------------------------------------

def plan(phone: Phone) -> Plan:
    if phone.state == "untrusted":
        ask = "USB 디버깅을 허용하세요." if phone.os == "android" else "'이 컴퓨터 신뢰'를 누르세요."
        return Plan("-", "폰에서 연결을 허용해야 합니다", [f"폰 잠금을 풀고 {ask}"])
    return _plan_ios(phone) if phone.os == "ios" else _plan_android(phone)


def _plan_android(p: Phone) -> Plan:
    if p.state == "fastboot":
        return Plan("Magisk", "부트로더 모드입니다", ["안드로이드로 재부팅한 뒤 다시 확인하세요: fastboot reboot"])
    if p.facts["rooted"] == "yes":
        return Plan("Magisk", "이미 루팅된 진단폰입니다", ["진단이 끝나면 phone restore로 순정 이미지를 되돌리세요."])
    if p.facts["maker"] == "samsung":
        return Plan("Magisk", "삼성 기기는 수동 작업이 필요합니다", [
            "fastboot이 없어 Odin(다운로드 모드)으로 설치해야 합니다.",
            "Knox 보증 비트가 영구히 바뀌고 데이터가 모두 지워집니다."])
    if p.facts["unlocked"] == "no":
        if p.facts["oem"] != "1":
            return Plan("Magisk", "OEM 잠금 해제가 꺼져 있습니다", [
                "개발자 옵션에서 'OEM 잠금 해제'를 켜세요.", "메뉴가 없거나 회색이면 통신사/제조사가 막은 기기입니다."])
        return Plan("Magisk", "부트로더 언락이 필요합니다", [
            "폰의 모든 데이터가 지워집니다.", "언락 비밀번호가 필요합니다.",
            "샤오미 등 일부 제조사는 자체 언락 절차를 써야 합니다."], "unlock")
    return Plan("Magisk", "Magisk를 설치할 수 있습니다", [
        f"현재 빌드와 같은 순정 {p.facts['partition']}.img가 필요합니다."], "magisk")


ACCESS = {"rootful": "rootful(전체 / 접근)", "rootless": "rootless(/var/jb 한정)",
          "both": "rootful·rootless 선택"}


def _ios_notes(kind: str, access: str, chip: int, step: str) -> list[str]:
    notes = [f"접근 수준: {ACCESS[access]}."]
    if access == "both":
        notes.append("모의해킹용으로는 rootful을 권장합니다. palera1n 메뉴에서 rootful을 고르세요.")
    elif access == "rootless":
        notes.append("rootless라 / 를 직접 바꾸지는 못합니다. rootful이 필요하면 checkm8 기기를 쓰세요.")
    if kind == "checkm8":
        notes += ["USB-A 케이블을 권장합니다. DFU 진입은 화면 안내를 따르세요.",
                  "재부팅하면 풀리므로 다시 실행해야 합니다.",
                  "Windows에서는 winra1n(checkra1n·palera1n을 묶은 GUI)을 쓰세요."]
        if step:                     # palera1n: FLIPFLOP이 직접 실행
            notes.append("언락 비밀번호가 필요합니다.")
            if chip == 11:
                notes.insert(1, "A11은 암호를 꺼야 합니다. iOS 16 이상은 먼저 초기화하세요.")
        else:                        # checkra1n: 공식 도구 직접 실행
            notes.insert(1, "공식 checkra1n을 직접 실행하세요. 자동화하지 않습니다.")
    else:
        notes += ["앱을 사이드로드(AltStore·Sideloadly)해 폰에서 실행하는 방식입니다.",
                  "USB로 자동화할 수 없고, 재부팅하면 앱을 다시 실행해야 합니다."]
    return notes


def _plan_ios(p: Phone) -> Plan:
    match = re.match(r"\d+(\.\d+)*", p.version)
    chip = CHIPS.get(p.facts["chip"].lower())
    if not match or chip is None:
        return Plan("-", "지원 여부를 알 수 없습니다", [f"칩 {p.facts['chip'] or '불명'}: 도구의 공식 지원 목록을 확인하세요."])
    version = tuple(map(int, (match[0] + ".0.0").split(".")[:3]))
    hits = [t for t in IOS_TOOLS if t[1] <= chip <= t[2] and t[3] <= version <= t[4]]
    if not hits:
        return Plan("-", "알려진 공개 탈옥이 없습니다", [f"A{chip}, iOS {p.version}. 업데이트를 막고 다른 테스트 기기를 쓰세요."])
    # Prefer the checkm8 hardware tools, then rootful over rootless, then automatable.
    hits.sort(key=lambda t: (t[5] != "checkm8", t[6] == "rootless", not t[7]))
    name, _cl, _ch, _vl, _vh, kind, access, step = hits[0]
    notes = _ios_notes(kind, access, chip, step)
    others = [n for n in dict.fromkeys(t[0] for t in hits) if n != name]
    if others:
        notes.append("다른 도구도 가능: " + ", ".join(others) + ".")
    notes.append("공식 지원 목록에서 정확한 기기와 빌드를 확인하세요.")
    tag = "checkm8 하드웨어 익스플로잇" if kind == "checkm8" else "사이드로드"
    return Plan(name, f"{name} 대상입니다 ({tag})", notes, step)


# --- changes ---------------------------------------------------------------

class Workshop:
    """Runs the next step for one phone. `ask` shows a prompt and returns input."""

    def __init__(self, eng: Engagement, serial: str, ask: Callable[[str], str],
                 ask_secret: Callable[[str], str], say: Callable[[str], None],
                 report: Callable[[float], None] = lambda _p: None,
                 run: Callable[[list[str]], int] = lambda cmd: subprocess.run(cmd).returncode):
        if not SERIAL.fullmatch(serial):
            raise PhoneError("시리얼 형식이 올바르지 않습니다")
        self.eng, self.serial, self.ask, self.ask_secret, self.say = eng, serial, ask, ask_secret, say
        self.report = report     # 0..100, for a progress screen; ignored on the CLI
        # Runs an interactive tool (palera1n). The CLI runs it here; the device UI
        # hands it to the console so its TUI, rootful choice and DFU prompts show.
        self.run = run
        self.files = eng.root / "phones"
        self.dir = self.files / serial.replace(":", "_")

    def prep(self) -> None:
        phone = self._phone()
        todo = plan(phone)
        self.report(10)
        self.say(f"{phone.model} / {phone.version} / {todo.tool}: {todo.summary}")
        for note in todo.notes:
            self.say(f"  - {note}")
        if todo.step:
            self.report(20)
            {"unlock": self._unlock, "magisk": self._magisk, "palera1n": self._palera1n}[todo.step](phone)
            self.report(95)

    def restore(self) -> None:
        """Put the stock ramdisk image back. The bootloader stays unlocked."""
        phone = self._phone()
        if phone.os != "android" or phone.state != "ready":
            raise PhoneError("부팅된 안드로이드만 복원할 수 있습니다. iOS는 재부팅하면 탈옥이 풀립니다.")
        self._flash(phone, self._stock(phone), "순정 이미지 복원")

    def _phone(self) -> Phone:
        self.eng.scope.require_active()
        self.eng.scope.check_device(self.serial)
        for phone in scan():
            if phone.serial == self.serial:
                return phone
        raise PhoneError("연결된 폰 중에 이 시리얼이 없습니다")

    def _confirm(self, what: str, password: bool = False) -> None:
        if password:
            if not secret.is_set():
                raise PhoneError("언락 비밀번호가 설정되지 않아 잠겨 있습니다: sudo flipflop passwd")
            for _ in range(3):
                if secret.verify(self.ask_secret("언락 비밀번호: ")):
                    break
                self.eng.audit.write("phone-denied", serial=self.serial, action=what)
                time.sleep(1)
            else:
                raise PhoneError("비밀번호가 틀렸습니다. 기록에 남겼습니다.")
        if self.ask(f"{what}: 계속하려면 시리얼 {self.serial} 을(를) 입력하세요: ").strip() != self.serial:
            raise PhoneError("취소했습니다. 바뀐 것은 없습니다.")
        self.eng.audit.write("phone", serial=self.serial, action=what)

    def _unlock(self, phone: Phone) -> None:
        self._confirm("부트로더 언락(폰 데이터 전체 삭제)", password=True)
        self._bootloader()
        self.say("폰 화면에서 볼륨 키로 언락을 선택하고 전원 키로 승인하세요.")
        sh("fastboot", "-s", self.serial, "flashing", "unlock", timeout=300)
        self.say("초기 설정과 USB 디버깅 허용을 마친 뒤 같은 명령을 다시 실행하세요.")

    def _stock(self, phone: Phone) -> Path:
        path = self.dir / f"{phone.facts['partition']}.img"
        if not path.exists():
            raise PhoneError(f"{phone.facts['build']} 빌드의 순정 이미지를 {path} 에 넣으세요")
        return self._boot_image(path)

    @staticmethod
    def _boot_image(path: Path) -> Path:
        with path.open("rb") as fh:
            if fh.read(8) != b"ANDROID!":
                raise PhoneError(f"{path.name}: 안드로이드 부트 이미지가 아닙니다")
        return path

    def _magisk(self, phone: Phone) -> None:
        adb = ("adb", "-s", self.serial)
        stock, build = self._stock(phone), self.dir / "build.txt"
        remote = sh(*adb, "shell", "ls -t /sdcard/Download/magisk_patched-*.img 2>/dev/null || true").split()
        if not (remote and build.exists()):
            apk = self.files / "Magisk.apk"
            if not apk.exists():
                raise PhoneError(f"공식 Magisk APK를 {apk} 에 넣으세요")
            self._confirm("Magisk 앱 설치와 순정 이미지 복사")
            self._record(apk, stock)
            sh(*adb, "install", "-r", str(apk), timeout=180)
            sh(*adb, "push", str(stock), f"/sdcard/Download/{stock.name}", timeout=180)
            build.write_text(phone.facts["build"])
            self.say(f"폰의 Magisk 앱에서 설치 > 이미지 패치 > Download/{stock.name} 을 고르세요.")
            self.say("끝나면 같은 명령을 다시 실행하세요.")
            return
        if build.read_text() != phone.facts["build"]:
            build.unlink()
            raise PhoneError("패치 후 폰이 업데이트됐습니다. 폰의 magisk_patched 파일을 지우고 새 순정 이미지로 다시 하세요.")
        patched = self.dir / "patched.img"
        sh(*adb, "pull", remote[0], str(patched), timeout=180)
        self._flash(phone, self._boot_image(patched), "Magisk 이미지 설치")
        self.say("부팅 후 Magisk 앱을 열어 추가 설정을 마치세요.")

    def _flash(self, phone: Phone, image: Path, what: str) -> None:
        if phone.facts["unlocked"] != "yes":
            raise PhoneError("부트로더가 잠겨 있어 설치할 수 없습니다")
        self._confirm(what)
        self._record(image)
        self._bootloader()
        fastboot, part = ("fastboot", "-s", self.serial), phone.facts["partition"]
        try:
            if "unlocked: yes" not in sh(*fastboot, "getvar", "unlocked"):
                raise PhoneError("부트로더가 언락 상태라고 보고하지 않습니다")
            if f"has-slot:{part}: " not in sh(*fastboot, "getvar", f"has-slot:{part}"):
                raise PhoneError(f"이 폰에 {part} 파티션이 없습니다")
            sh(*fastboot, "flash", part, str(image), timeout=180)
        finally:
            sh(*fastboot, "reboot")
        self.say("설치했습니다. 폰이 재부팅됩니다.")

    def _bootloader(self) -> None:
        sh("adb", "-s", self.serial, "reboot", "bootloader")
        for _ in range(30):
            if any(line.split()[:1] == [self.serial] for line in sh("fastboot", "devices").splitlines()):
                return
            time.sleep(2)
        raise PhoneError("폰이 부트로더 모드로 나타나지 않습니다")

    def _palera1n(self, phone: Phone) -> None:
        if sum(p.os == "ios" for p in scan()) != 1:
            raise PhoneError("palera1n은 폰을 고를 수 없습니다. 이 iOS 기기 하나만 연결하세요.")
        tool = shutil.which("palera1n")
        if not tool:
            raise PhoneError("공식 palera1n을 설치하세요: sudo install palera1n /usr/local/bin/")
        self._confirm("palera1n 실행", password=True)
        self.report(45)
        self._record(Path(tool))
        self.say("palera1n 실행 중. 메뉴에서 rootful을 고르고 DFU 안내를 따르세요.")
        code = self.run([tool] if os.geteuid() == 0 else ["sudo", tool])
        self.eng.audit.write("phone", serial=self.serial, action="palera1n 종료", code=code)
        if code:
            raise PhoneError(f"palera1n이 코드 {code}로 끝났습니다")

    def _record(self, *files: Path) -> None:
        for path in files:
            with path.open("rb") as fh:
                digest = hashlib.file_digest(fh, "sha256").hexdigest()
            self.eng.audit.write("file", serial=self.serial, name=path.name, sha256=digest)


def check(eng: Engagement, phone: Phone) -> str:
    """Why this phone may not be changed, or an empty string."""
    try:
        eng.scope.require_active()
        eng.scope.check_device(phone.serial)
    except ScopeError as exc:
        return str(exc)
    return ""

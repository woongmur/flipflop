"""The handheld: a stack of pages, six keys in, one canvas out.

Front ends only send keys to `press` and show `frame()`, so an SPI LCD with
GPIO buttons can be added without touching any screen.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import flipperlink, phone
from .canvas import Canvas
from .core import Engagement, Finding, Module, Target, load_modules
from .pages import Entry, Glitch, Grid, Home, List, Notice, Page, Running, Text
from .prep import Prep
from .report import LABEL, save
from .shell import Shell, run_command
from .scope import ScopeError

LAB = Path("/etc/flipflop/lab")  # present on deliberately vulnerable images
TOOLS = Path("/run/flipflop-tools")  # progress of the first-boot download
KEYS = ("up", "down", "left", "right", "ok", "back")


def _local_ipv4() -> str | None:
    """This device's own IPv4 on the network it would use by default, or None.
    The UDP 'connect' only selects a route; no packet is sent."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))        # TEST-NET-1: never actually routed
            ip = s.getsockname()[0]
        return ip if ip and not ip.startswith("127.") else None
    except OSError:
        return None


class Device:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.modules = load_modules()
        self.eng: Engagement | None = None
        self._stamp = None
        self._lock = threading.RLock()
        self._home = Home(self._mode, self._menu, lambda: self._stack.append(Glitch()))
        self._stack: list[Page] = [self._home]
        self._console_on = False       # a front end owns a terminal it can lend
        self._console_req: dict | None = None
        self.soft_keyboard = False     # a front end (web, desktop) offers a real keyboard
        self._reload()

    # --- lending the console to an interactive tool (palera1n) ----------------

    def enable_console(self) -> None:
        """A front end with a real terminal (the framebuffer) calls this so that
        interactive tools run on it instead of a dead background subprocess."""
        self._console_on = True

    def console_pending(self) -> dict | None:
        """The front end polls this; it gets a request at most once."""
        with self._lock:
            req, self._console_req = self._console_req, None
        return req

    def _console_run(self, cmd: list[str]) -> int:
        """Called from a worker thread; blocks until the console has run `cmd`."""
        if not self._console_on:
            return subprocess.run(cmd).returncode
        req = {"cmd": list(cmd), "event": threading.Event(), "code": 255}
        with self._lock:
            self._console_req = req
        req["event"].wait()
        return req["code"]

    def press(self, key: str) -> None:
        with self._lock:
            page = self._stack[-1]
            if page is self._home:
                self._reload()
            if getattr(page, "mode", None) in ("done", "error") and len(self._stack) > 1:
                self._stack.pop()           # a finished prep screen: any key closes it
            elif getattr(page, "capture_keys", False):
                page.key(key)               # e.g. the on-screen keyboard owns left/back
            elif key == "back" or (key == "left" and page is not self._home):
                if len(self._stack) > 1 and not page.busy:
                    self._stack.pop()
            else:
                page.key(key)

    def frame(self) -> Canvas:
        with self._lock:
            if self._stack[-1] is self._home:
                self._reload()
            canvas = Canvas()
            self._stack[-1].draw(canvas)
            return canvas

    def describe(self) -> str:
        with self._lock:
            return self._stack[-1].describe()

    @property
    def busy(self) -> bool:
        return self._stack[-1].busy

    def type_text(self, s: str) -> None:
        """Real typed characters from a front end with a keyboard (web, desktop).
        Control keys arrive as "\\n" (enter), "\\t" (tab) and "\\b" (backspace).
        Ignored unless the current page accepts typing."""
        with self._lock:
            handler = getattr(self._stack[-1], "typed", None)
            if callable(handler):
                handler(s)

    def edit_text(self) -> str:
        """The current editable buffer of the top page (for a native input to mirror)."""
        with self._lock:
            top = self._stack[-1]
            if not callable(getattr(top, "typed", None)):
                return ""
            if hasattr(top, "text"):          # Entry
                return top.text
            return getattr(top, "line", "")   # Shell

    def accepts_text(self) -> bool:
        """Whether the current page takes typed text, so a front end can route a
        physical keyboard to it instead of only the six keys."""
        with self._lock:
            return callable(getattr(self._stack[-1], "typed", None))

    def _reload(self) -> None:
        """Pick up edits to engagement.toml whenever the home screen is used."""
        path = self.root / "engagement.toml"
        stamp = path.stat().st_mtime_ns if path.exists() else 0
        if stamp != self._stamp:
            self._stamp, self._error = stamp, ""
            try:
                self.eng = Engagement(self.root)
            except (ScopeError, ValueError, OSError) as exc:
                self.eng, self._error = None, str(exc)
        if self.eng is None:
            self._home.project, self._home.status = "설정 오류", "메뉴에서 확인"
            return
        self._home.project = self.eng.scope.name
        if self.eng.scope.free:
            self._home.status = "자유 모드"
        else:
            try:
                self.eng.scope.require_active()
                self._home.status = f"승인 D-{(self.eng.scope.end - dt.date.today()).days}"
            except ScopeError:
                self._home.status = "승인 필요"
        if TOOLS.exists():
            self._home.status = TOOLS.read_text(encoding="utf-8").strip()
        if LAB.exists():
            self._home.status = "LAB 실습 대상"

    def _broken(self) -> bool:
        if self.eng is None:
            self._stack.append(Text("설정 오류", [("head", "프로젝트를 열 수 없습니다"), ("body", self._error)]))
        return self.eng is None

    def _mode(self, state: int) -> None:
        if self._broken():
            return
        side = ("zero", "one")[state]
        items = [(m.icon, m.name, m.help, lambda m=m: self._targets(m))
                 for m in self.modules.values() if m.side == side]
        self._stack.append(List(side.upper(), items))

    def _menu(self) -> None:
        if not self._broken():
            self._stack.append(Grid("메뉴", [
                ("radio", "WiFi", "정찰·스캔·주변 점검", self._cat_wifi),
                ("card", "NFC", "태그 읽기·복제 (PC·파이)", self._nfc),
                ("usb", "무선", "플리퍼 캡처 · Sub-GHz", self._cat_radio),
                ("phone", "진단폰", "루팅·탈옥 워크숍", self._phones),
                ("ports", "도구", "셸·승인 범위", self._cat_tools),
                ("file", "결과", "발견 사항·보고서", self._cat_report)],
                self._stack.pop))

    def _cat_wifi(self) -> None:
        self._stack.append(Grid("WiFi", [
            ("target", "정찰", "연결된 망을 훑어 호스트 찾기", self._recon),
            ("radio", "스캔", "둘레 AP 실시간 스캔 (PC·파이)", self._wifi),
            ("eye", "주변 점검", "가짜 AP·위협 징후 (PC·파이)", self._guard),
            ("lock", "크랙(PMKID)", "WPA2 PMKID 캡처·크랙 (승인 대상)", self._wifi_crack),
            ("lock", "WPS", "Pixie-Dust PIN 공격 (승인 대상)", self._wifi_wps)],
            self._stack.pop))

    def _wifi_wps(self) -> None:
        from . import wifi
        eng, running = self.eng, Running("WPS 스캔", "WPS AP 탐색 (~15초)")

        def work() -> Page:
            try:
                aps = wifi.wps_scan(seconds=15)
            except wifi.WifiError as exc:
                return Notice("WPS", "lock", "스캔 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("wps_scan", count=str(len(aps)))
                except OSError:
                    pass
            if not aps:
                return Notice("WPS", "lock", "WPS AP 없음",
                              "WPS 켜진 AP가 안 보입니다 (어댑터 모니터 모드 확인).")
            return List("WPS · Pixie-Dust",
                        [("lock", essid or bssid, f"ch{ch} · {bssid}",
                          lambda b=bssid, c=ch: self._wifi_wps_run(b, c))
                         for bssid, ch, essid in aps[:30]], f"{len(aps)}개")

        self._background(running, work)

    def _wifi_wps_run(self, bssid: str, channel: str) -> None:
        from . import wifi
        eng, running = self.eng, Running("WPS Pixie", "PIN 계산 중 (최대 ~3분)")

        def work() -> Page:
            try:
                res = wifi.wps_pixie(wifi._iw_iface(), bssid, channel)
            except wifi.WifiError as exc:
                return Notice("WPS Pixie", "lock", "실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("wps_crack", bssid=bssid)
                except OSError:
                    pass
            rows = [("head", res.get("ssid") or bssid)]
            if res.get("pin"):
                rows += [("label", "WPS PIN"), ("body", res["pin"])]
            if res.get("psk"):
                rows += [("label", "WPA PSK"), ("body", res["psk"])]
            return Text("WPS 결과", rows, bssid)

        self._background(running, work)

    def _wifi_crack(self) -> None:
        from . import wifi
        eng, running = self.eng, Running("PMKID 캡처", "모니터 어댑터로 수신 (~25초)")

        def work() -> Page:
            try:
                hashf, targets = wifi.capture_pmkid(seconds=25)
            except wifi.WifiError as exc:
                return Notice("PMKID", "lock", "캡처 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("wifi_pmkid_capture", count=str(len(targets)))
                except OSError:
                    pass
            if not targets:
                return Notice("PMKID", "lock", "수집된 PMKID 없음",
                              "범위에 WPA2 AP가 있는지, 어댑터가 모니터 모드인지 확인하세요.")
            return List("PMKID · 크랙",
                        [("lock", essid or "(숨김)", bssid, lambda h=hashf: self._wifi_crack_run(h))
                         for bssid, essid in targets[:30]], f"{len(targets)}개")

        self._background(running, work)

    def _wifi_crack_run(self, hashfile: str) -> None:
        from . import wifi
        eng, running = self.eng, Running("WPA 크랙", "사전 대입 중 (시간 걸릴 수 있음)")

        def work() -> Page:
            try:
                cracked = wifi.crack(hashfile)
            except wifi.WifiError as exc:
                return Notice("WPA 크랙", "lock", "크랙 불가", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("wifi_crack", found=str(len(cracked)))
                except OSError:
                    pass
            if not cracked:
                return Notice("WPA 크랙", "lock", "비밀번호 못 찾음",
                              "워드리스트에 없음 — 더 큰/맞춤 사전이 필요합니다.")
            rows = []
            for essid, pw in cracked:
                rows += [("label", essid), ("body", pw)]
            return Text("WPA 크랙 결과", rows, f"{len(cracked)}개")

        self._background(running, work)

    def _cat_radio(self) -> None:
        self._stack.append(Grid("무선", [
            ("usb", "플리퍼 캡처", "USB로 .sub/.nfc/.ir 가져와 분석", self._pull),
            ("radio", "Sub-GHz", "433/868MHz 리모콘·센서 (SDR)", self._subghz),
            ("radio", "BLE 스캔", "주변 블루투스/BLE 기기 (읽기)", self._ble),
            ("usb", "IR 리모콘", "적외선 수신·재전송", self._ir)],
            self._stack.pop))

    def _ble(self) -> None:
        from . import ble
        if not ble.available():
            self._stack.append(Notice("BLE", "radio", "도구 없음",
                                      "bluetoothctl(bluez)를 설치하고 어댑터를 켜세요."))
            return
        eng, running = self.eng, Running("BLE 스캔", "주변 기기 탐색 (~8초)")

        def work() -> Page:
            try:
                devs = ble.scan(seconds=8)
            except ble.BleError as exc:
                return Notice("BLE", "radio", "스캔 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("ble_scan", count=str(len(devs)))
                except OSError:
                    pass
            if not devs:
                return Notice("BLE", "radio", "기기 없음", "주변에 광고 중인 BLE 기기가 없습니다.")
            return List(f"BLE · {len(devs)}",
                        [("radio", d.name or "(이름없음)", d.mac, lambda: None) for d in devs[:40]],
                        f"{len(devs)}")

        self._background(running, work)

    def _ir(self) -> None:
        from . import ir
        if not ir.available():
            self._stack.append(Notice("IR", "usb", "장치 없음",
                                      "IR 수신/송신 모듈 + ir-ctl(v4l-utils)이 필요합니다."))
            return
        caps = ir.saved(str(self.eng.captures)) if self.eng is not None else []
        items = [("alert", "새로 수신", "리모콘 버튼 캡처 (~8초)", self._ir_record)]
        for p in caps[:20]:
            items.append(("usb", os.path.basename(p), "재전송", lambda p=p: self._ir_replay(p)))
        self._stack.append(List("IR 리모콘", items, f"{len(caps)}개"))

    def _ir_record(self) -> None:
        from . import ir
        base = str(self.eng.captures) if self.eng is not None else "/tmp"
        path = os.path.join(base, f"ir-{int(time.time())}.ir")
        eng, running = self.eng, Running("IR 수신", "리모콘을 겨누고 버튼 누르기 (~8초)")

        def work() -> Page:
            try:
                size = ir.record(path, seconds=8)
            except ir.IrError as exc:
                return Notice("IR 수신", "usb", "수신 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("ir_record", file=os.path.basename(path))
                except OSError:
                    pass
            return Notice("IR 수신", "usb", "캡처 완료",
                          f"{os.path.basename(path)} ({size}B)\n목록에서 재전송할 수 있어요.")

        self._background(running, work)

    def _ir_replay(self, path: str) -> None:
        from . import ir
        eng, running = self.eng, Running("IR 송신", "재전송 중")

        def work() -> Page:
            try:
                ir.replay(path)
            except ir.IrError as exc:
                return Notice("IR 송신", "usb", "송신 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("ir_replay", file=os.path.basename(path))
                except OSError:
                    pass
            return Notice("IR 송신", "usb", "전송됨", os.path.basename(path))

        self._background(running, work)

    def _subghz(self) -> None:
        from . import subghz
        if not subghz.available():
            self._stack.append(Notice("Sub-GHz", "radio", "SDR 도구 없음",
                "rtl-sdr+rtl_433를 설치하고 RTL-SDR 동글을 연결하세요 (docs/subghz.md)."))
            return
        self._stack.append(List("Sub-GHz · 수신", [
            ("radio", "433.92MHz", "20초 — 리모콘·센서 탐지", lambda: self._subghz_scan("433.92M")),
            ("radio", "315MHz", "20초 — 북미 리모콘", lambda: self._subghz_scan("315M")),
            ("radio", "868.3MHz", "20초 — 유럽 대역", lambda: self._subghz_scan("868.3M"))],
            "RX"))

    def _subghz_scan(self, freq: str) -> None:
        from . import subghz
        eng, running = self.eng, Running("Sub-GHz", f"{freq} 20초 수신")

        def work() -> Page:
            try:
                events = subghz.scan(freq=freq, seconds=20)
            except subghz.SubGhzError as exc:
                return Notice("Sub-GHz", "radio", "수신 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("subghz_scan", freq=freq, hits=str(len(events)))
                except OSError:
                    pass
            seen = subghz.summarize(events)
            if not seen:
                return Notice("Sub-GHz", "radio", "신호 없음",
                              "주파수·안테나를 확인하거나 다시 시도하세요.")
            return List(f"Sub-GHz · {freq}",
                        [("target", label, f"{cnt}회", lambda: None) for label, cnt in seen[:40]],
                        f"{len(seen)}종")

        self._background(running, work)

    def _cat_tools(self) -> None:
        self._stack.append(Grid("도구", [
            ("ports", "셸", "기기에서 바로 명령 실행", self._shell),
            ("usb", "CAN/OBD", "차량 버스 — 승인 프로젝트용", self._can),
            ("ports", "Serial", "UART/RS232 콘솔 (임베디드)", self._serial),
            ("ports", "BadUSB", "USB 키보드 페이로드 (승인 대상)", self._badusb),
            ("shield", "승인 범위", "대상·기간 설정 (비우면 자유 모드)", self._scope),
            ("radio", "업데이트", "최신 코드 확인·적용 (리빌드 없이)", self._update)],
            self._stack.pop))

    def _update(self) -> None:
        from . import update as upd
        eng, running = self.eng, Running("업데이트", "최신 확인 중")

        def work() -> Page:
            try:
                st = upd.check()
            except upd.UpdateError as exc:
                return Notice("업데이트", "alert", "확인 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("update_check", version=st["version"],
                                    deployed=st["deployed"], latest=st["latest"],
                                    update=str(st["update"]))
                except OSError:
                    pass
            if not st["update"]:
                return Notice("업데이트", "shield", f"최신입니다 · {st['version']}",
                              f"커밋 {st['latest'][:8]} · {st['branch']}")
            note = f"{st['deployed'][:8] or '-'} → {st['latest'][:8]}"
            return List("업데이트 있음", [
                ("radio", "지금 업데이트", note, self._update_apply),
                ("file", "나중에", "돌아가기", self._stack.pop)], f"현재 {st['version']}")

        self._background(running, work)

    def _update_apply(self) -> None:
        from . import update as upd
        if self._stack and getattr(self._stack[-1], "title", "") == "업데이트 있음":
            self._stack.pop()
        eng, running = self.eng, Running("업데이트", "받는 중…")

        def work() -> Page:
            try:
                res = upd.apply(log=lambda s: setattr(running, "target", s))
            except upd.UpdateError as exc:
                return Notice("업데이트", "alert", "업데이트 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("update_apply", to=res["to"], version=res["version"])
                except OSError:
                    pass
            return Notice("업데이트", "shield", f"완료 · {res['version']}",
                          "새 코드 적용됨. 콘솔·대시보드를 다시 열면 반영됩니다.")

        self._background(running, work)

    def _serial(self) -> None:
        from . import serialcon
        ps = serialcon.ports()
        if not ps:
            self._stack.append(Notice("Serial", "ports", "포트 없음",
                                      "USB-시리얼 어댑터를 연결하세요 (TTL 3.3V 또는 USB-RS232)."))
            return
        self._stack.append(List("Serial · 포트",
                                [("ports", os.path.basename(p), "보드레이트 선택",
                                  lambda p=p: self._serial_port(p)) for p in ps],
                                f"{len(ps)}개"))

    def _serial_port(self, dev: str) -> None:
        """Pick the baud: auto-detect, or a common preset."""
        from . import serialcon
        items = [("radio", "자동탐지", "보드레이트 자동 탐색", lambda: self._serial_detect(dev))]
        for b in serialcon.COMMON_BAUDS:
            items.append(("ports", str(b), "이 보드레이트로 열기",
                          lambda b=b: self._stack.append(self._serial_actions(dev, b))))
        items.append(("usb", str(serialcon.KLINE_BAUD), "자동차 K-line (커스텀 baud)",
                      lambda: self._stack.append(self._serial_actions(dev, serialcon.KLINE_BAUD))))
        self._stack.append(List(f"Serial · {os.path.basename(dev)}", items, "보드레이트 선택"))

    def _serial_actions(self, dev: str, baud: int, note: str = "") -> Page:
        from . import serialcon
        items = [
            ("file", "부트로그 캡처", "8초 수신·저장", lambda: self._serial_capture(dev, baud)),
            ("ports", "명령 전송", "한 줄 보내고 응답", lambda: self._serial_send(dev, baud))]
        if baud == serialcon.KLINE_BAUD:
            items.append(("usb", "K-line 진단", "자동차 ECU (KWP2000/ISO9141)",
                          lambda: self._kline(dev)))
        return List(f"Serial · {baud}{note}", items, os.path.basename(dev))

    def _kline(self, dev: str) -> None:
        self._stack.append(List("K-line 진단", [
            ("radio", "자동 연결 스캔", "init·주소 자동탐지 · 식별·DTC", lambda: self._kline_scan(dev, "auto")),
            ("usb", "슬로우 init 스캔", "5-baud init · ECU 식별·DTC", lambda: self._kline_scan(dev, "slow")),
            ("usb", "패스트 init 스캔", "WuP init · ECU 식별·DTC", lambda: self._kline_scan(dev, "fast")),
            ("alert", "DTC 클리어", "고장코드 삭제 (쓰기)", lambda: self._kline_clear_confirm(dev))],
            "승인 차량만"))

    def _kline_scan(self, dev: str, mode: str) -> None:
        from . import kline
        eng = self.eng
        running = Running("K-line", f"{mode} init · ECU 통신")

        def work() -> Page:
            try:
                res = kline.scan(dev, mode)
            except kline.KLineError as exc:
                return Notice("K-line", "usb", "실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("kline_scan", dev=os.path.basename(dev), mode=mode,
                                    protocol=res.get("protocol") or "?", dtcs=str(len(res["dtcs"])))
                except OSError:
                    pass
            kb = res["keybytes"]
            rows = [("head", res.get("protocol") or f"{mode} init")]
            addr = res.get("address")
            if kb:
                rows.append(("body", f"KB {kb[0]:02X} {kb[1]:02X}"
                             + (f" · addr {addr:02X}" if addr is not None else "")))
            rows.append(("body", res["ident"][:46]))
            rows.append(("label", f"DTC {len(res['dtcs'])}개"))
            for code in (res["dtcs"][:10] or ["(없음)"]):
                rows.append(("body", code))
            return Text("K-line 결과", rows, os.path.basename(dev))

        self._background(running, work)

    def _kline_clear_confirm(self, dev: str) -> None:
        self._stack.append(List("DTC 클리어", [
            ("alert", "지우기 실행", "ECU 고장코드를 모두 삭제", lambda: self._kline_clear(dev)),
            ("file", "취소", "돌아가기", self._stack.pop)],
            "되돌릴 수 없음 · 승인 차량만"))

    def _kline_clear(self, dev: str) -> None:
        from . import kline
        eng = self.eng
        running = Running("K-line", "자동 연결 · DTC 삭제")

        def work() -> Page:
            try:
                sess = kline.auto_init(dev)
                try:
                    ok = kline.clear_dtcs(sess)
                finally:
                    sess.close()
            except kline.KLineError as exc:
                return Notice("DTC 클리어", "alert", "실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("kline_clear", dev=os.path.basename(dev),
                                    result="ok" if ok else "거부")
                except OSError:
                    pass
            return Notice("DTC 클리어", "usb", "완료" if ok else "거부됨",
                          "고장코드를 삭제했습니다." if ok else "ECU가 삭제를 거부했습니다.")

        self._background(running, work)

    def _serial_detect(self, dev: str) -> None:
        from . import serialcon
        eng, running = self.eng, Running("Serial", f"{os.path.basename(dev)} 보드레이트 탐지")

        def work() -> Page:
            try:
                res = serialcon.detect_baud(dev)
            except serialcon.SerialError as exc:
                return Notice("Serial", "ports", "열기 실패", str(exc))
            baud = res["baud"] if res else 115200
            if eng is not None:
                try:
                    eng.audit.write("serial_detect", dev=os.path.basename(dev), baud=str(baud))
                except OSError:
                    pass
            return self._serial_actions(dev, baud, "" if res else " (무응답)")

        self._background(running, work)

    def _serial_capture(self, dev: str, baud: int) -> None:
        from . import serialcon
        base = str(self.eng.captures) if self.eng is not None else "/tmp"
        path = os.path.join(base, f"serial-{int(time.time())}.log")
        eng, running = self.eng, Running("Serial 캡처", f"{baud} · 8초 수신")

        def work() -> Page:
            try:
                text = serialcon.capture(dev, baud, seconds=8)
            except serialcon.SerialError as exc:
                return Notice("Serial", "file", "캡처 실패", str(exc))
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            except OSError:
                pass
            if eng is not None:
                try:
                    eng.audit.write("serial_capture", dev=os.path.basename(dev), baud=str(baud))
                except OSError:
                    pass
            rows = [("head", f"{os.path.basename(dev)} @ {baud}")]
            for ln in (text.strip().splitlines()[-12:] or ["(수신 데이터 없음)"]):
                rows.append(("body", ln[:46]))
            return Text("Serial 로그", rows, os.path.basename(path))

        self._background(running, work)

    def _serial_send(self, dev: str, baud: int) -> None:
        from . import serialcon

        def submit(text: str) -> None:
            self._stack.pop()                           # drop the keyboard
            cmd = text.rstrip("\n")
            try:
                out = serialcon.send_line(dev, baud, cmd)
            except serialcon.SerialError as exc:
                self._stack.append(Notice("Serial 전송", "ports", "전송 실패", str(exc)))
                return
            if self.eng is not None:
                try:
                    self.eng.audit.write("serial_send", dev=os.path.basename(dev), line=cmd)
                except OSError:
                    pass
            rows = [("head", f"> {cmd or '(엔터)'}")]
            for ln in (out.strip().splitlines()[-12:] or ["(응답 없음)"]):
                rows.append(("body", ln[:46]))
            self._stack.append(Text("Serial 응답", rows, os.path.basename(dev)))

        self._ask("명령 전송", f"{os.path.basename(dev)} @ {baud}", submit)

    def _badusb(self) -> None:
        from . import badusb
        if not badusb.available():
            self._stack.append(Notice("BadUSB", "ports", "USB 가젯 없음",
                                      "Pi를 USB HID 가젯으로 설정하세요 (docs/badusb.md)."))
            return
        extra = str(self.eng.captures) if self.eng is not None else None
        pls = badusb.list_payloads(extra)
        if not pls:
            self._stack.append(Notice("BadUSB", "ports", "페이로드 없음",
                                      "payloads/ 또는 캡처 폴더에 .txt 페이로드를 두세요."))
            return
        self._stack.append(List("BadUSB",
                                [("ports", os.path.basename(p), "USB로 타이핑 실행",
                                  lambda p=p: self._badusb_run(p)) for p in pls[:30]],
                                f"{len(pls)}개"))

    def _badusb_run(self, path: str) -> None:
        from . import badusb
        eng, running = self.eng, Running("BadUSB", f"{os.path.basename(path)} 실행")

        def work() -> Page:
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                n = badusb.run_payload(text)
            except (badusb.BadUsbError, OSError) as exc:
                return Notice("BadUSB", "ports", "실행 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("badusb_run", file=os.path.basename(path), keys=str(n))
                except OSError:
                    pass
            return Notice("BadUSB", "ports", "실행됨",
                          f"{os.path.basename(path)} · {n}개 키 입력\n승인 범위에서만 사용.")

        self._background(running, work)

    def _can(self) -> None:
        from . import can
        if not can.available():
            self._stack.append(Notice("CAN/OBD", "usb", "리눅스 전용",
                                      "SocketCAN은 파이·PC(리눅스)에서만 됩니다."))
            return
        ifaces = can.interfaces()
        if not ifaces:
            self._stack.append(Notice("CAN/OBD", "usb", "인터페이스 없음",
                "USB-CAN 또는 MCP2515를 연결하고 can0를 올리세요 (docs/can-obd.md)."))
            return
        iface = ifaces[0]
        self._stack.append(List(f"CAN · {iface}", [
            ("eye", "버스 스니핑", "5초 수신 → ID 목록 (읽기)", lambda: self._can_sniff(iface)),
            ("alert", "OBD 기본값", "속도·RPM·냉각수 조회 (읽기)", lambda: self._can_obd(iface)),
            ("usb", "프레임 전송", "승인 대상에만 · ID#DATA", lambda: self._can_send(iface))],
            iface))

    def _can_sniff(self, iface: str) -> None:
        from . import can
        eng, running = self.eng, Running("CAN 스니핑", f"{iface} 5초 수신")

        def work() -> Page:
            try:
                frames = can.sniff(iface, seconds=5)
            except can.CanError as exc:
                return Notice("CAN 스니핑", "usb", "실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("can_sniff", iface=iface, frames=str(len(frames)))
                except OSError:
                    pass
            seen = can.summarize(frames)
            if not seen:
                return Notice("CAN 스니핑", "usb", "트래픽 없음",
                              "버스가 조용하거나 비트레이트가 다릅니다 (500k/250k 확인).")
            return List(f"CAN · {len(frames)}프레임",
                        [("target", f"ID {cid}", f"{cnt}회", lambda: None)
                         for cid, cnt in seen[:40]], f"{len(seen)} ID")

        self._background(running, work)

    def _can_obd(self, iface: str) -> None:
        from . import can
        eng, running = self.eng, Running("OBD-II", f"{iface} 조회")

        def work() -> Page:
            try:
                vals = can.obd_basics(iface)
            except can.CanError as exc:
                return Notice("OBD-II", "usb", "실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("can_obd", iface=iface)
                except OSError:
                    pass
            if not vals:
                return Notice("OBD-II", "usb", "응답 없음",
                              "OBD-II 미지원이거나 시동 OFF. 스니핑으로 원시 트래픽을 보세요.")
            rows = []
            for label, value in vals:
                rows += [("label", label), ("body", value)]
            return Text("OBD-II", rows, iface)

        self._background(running, work)

    def _can_send(self, iface: str) -> None:
        from . import can

        def submit(text: str) -> None:
            self._stack.pop()                           # drop the keyboard
            text = text.strip()
            if not text:
                return
            try:
                cid, data, ext = can.parse_frame(text)
                can.send(iface, cid, data, ext=ext)
            except can.CanError as exc:
                self._stack.append(Notice("CAN 전송", "usb", "전송 실패", str(exc)))
                return
            if self.eng is not None:
                try:
                    self.eng.audit.write("can_send", iface=iface, frame=text)
                except OSError:
                    pass
            self._stack.append(Notice("CAN 전송", "usb", "전송됨",
                                      f"{text}\n승인 범위·정지 차량에서만 사용하세요."))

        self._ask("CAN 전송", "ID#DATA (hex)", submit)

    def _cat_report(self) -> None:
        self._stack.append(Grid("결과", [
            ("alert", "발견 사항", "지금까지 저장된 결과", self._findings),
            ("file", "보고서", "report.md로 저장", self._report)],
            self._stack.pop))

    def _recon(self) -> None:
        if self._broken():
            return
        self._stack.append(List("라이브 정찰", [
            ("radio", "지금 네트워크 스캔", "이 기기가 연결된 대역을 바로 훑기", self._recon_local),
            ("shield", "승인 대역 전체", "engagement.toml의 networks·hosts", lambda: self._sweep(None)),
            ("target", "IP 직접 입력", "승인된 대상 하나를 입력해 점검", self._recon_manual)]))

    def _sweep(self, network: object, title: str = "라이브 정찰") -> None:
        """Ping a set of addresses (scope's own, or `network`) and list the live ones."""
        eng, running = self.eng, Running(title, "스캔 준비")

        def work() -> Page:
            def tick(done: int, total: int, found: int) -> None:
                running.target, running.found = f"{done}/{total} 스캔", found
            try:
                hosts = eng.sweep(progress=tick, networks=None if network is None else [network])
            except ScopeError as exc:
                if network is not None and not eng.scope.free and "승인 범위 밖" in str(exc):
                    return self._authorize(
                        title, str(network), "승인하고 스캔합니다",
                        apply=lambda: eng.scope.add_target(str(network)),
                        proceed=lambda: self._sweep(network, title),
                        audit=dict(event="scope_add", kind="network", value=str(network)))
                return Notice(title, "alert", "승인 범위가 아닙니다", str(exc))
            except OSError as exc:
                return Notice(title, "alert", "핑을 쓸 수 없습니다", str(exc))
            if not hosts:
                return Notice(title, "target", "응답한 호스트가 없습니다",
                              "대역을 확인하거나 대상이 켜져 있는지 보세요.")
            return List(title, [("target", host, rtt, lambda host=host: self._host_modules(host))
                                for host, rtt in hosts], f"{len(hosts)}대")

        self._background(running, work)

    def _recon_local(self) -> None:
        ip = _local_ipv4()
        if ip is None:
            self._stack.append(Notice("지금 네트워크", "alert", "현재 IP를 알 수 없습니다",
                                      "네트워크(이더넷·Wi-Fi)에 연결됐는지 확인하세요."))
            return
        net = ipaddress.ip_network(f"{ip}/24", strict=False)
        if not self.eng.scope.free and not any(net.overlaps(sn) for sn in self.eng.scope.networks):
            self._stack.append(self._authorize(
                "지금 네트워크", str(net), f"{net} 대역을 승인하고 스캔합니다",
                apply=lambda: self.eng.scope.add_target(str(net)),
                proceed=lambda: self._sweep(net, f"지금 네트워크 {net}"),
                audit=dict(event="scope_add", kind="network", value=str(net))))
            return
        self._sweep(net, f"지금 네트워크 {net}")

    def _ask(self, title: str, prompt: str, on_submit: Callable[[str], None], text: str = "") -> Entry:
        """An on-screen text box. On web/desktop the real keyboard drives it and the
        drawn keypad is hidden; on the handheld the six-key keypad stays."""
        entry = Entry(title, prompt, on_submit, self._stack.pop, text)
        entry.soft = self.soft_keyboard
        self._stack.append(entry)
        return entry

    def _recon_manual(self) -> None:
        def submit(text: str) -> None:
            self._stack.pop()                 # drop the keyboard
            if not text:
                return
            try:
                Target.parse(text)
            except ValueError as exc:
                self._stack.append(Notice("IP 직접 입력", "alert", "형식이 올바르지 않습니다", str(exc)))
                return
            self._host_modules(text)

        self._ask("IP 직접 입력", "점검할 IP 또는 호스트 이름", submit)

    def _host_modules(self, host: str) -> None:
        items = [(m.icon, m.name, m.help, lambda m=m: self._run(m, host))
                 for m in self.modules.values() if m.side == "one"]
        self._stack.append(List(host, items, "ONE"))

    def _shell(self) -> None:
        home = Path.home()
        cwd = str(home) if home.is_dir() else str(self.root)
        shell = Shell(lambda: self._close(shell), lambda cmd: self._shell_run(shell, cmd), cwd)
        shell.soft = self.soft_keyboard
        self._stack.append(shell)

    def _shell_run(self, shell: Shell, cmd: str) -> None:
        if self.eng is not None:                 # keep the audit trail: log every command
            try:
                self.eng.audit.write("shell", command=cmd[:500], cwd=shell.cwd)
            except OSError:
                pass

        def work() -> None:
            lines, cwd = run_command(cmd, shell.cwd)
            with self._lock:
                shell.finish(lines, cwd)

        threading.Thread(target=work, daemon=True).start()

    def _close(self, page: Page) -> None:
        if page in self._stack and len(self._stack) > 1:
            self._stack.remove(page)

    def _targets(self, module: Module) -> None:
        if module.side == "zero":
            pairs = [(p.name, str(p)) for p in self.eng.capture_files(module)]
            icon, head = "file", "캡처 파일이 없습니다"
            hint = f"captures 폴더에 {', '.join(module.suffixes)} 파일을 넣으세요."
        else:
            pairs = [(t, t) for t in self.eng.scope.targets]
            icon, head = "target", "등록된 대상이 없습니다"
            hint = "'라이브 정찰'로 바로 훑거나, '승인 범위'에서 대상을 추가하세요."
        if pairs:
            page: Page = List(module.name, [(icon, label, "", lambda t=t: self._run(module, t))
                                            for label, t in pairs], f"{len(pairs)}개")
        else:
            page = Notice(module.name, module.icon, head, hint)
        self._stack.append(page)

    def _run(self, module: Module, target: str) -> None:
        name = Path(target).name if module.side == "zero" else target
        running = Running(module.name, name)
        eng = self.eng

        def work() -> Page:
            found: list[Finding] = []
            try:
                for finding in eng.run(module, target):
                    found.append(finding)
                    running.found = len(found)
            except ScopeError as exc:
                if module.side == "one" and not eng.scope.free and "승인 범위 밖" in str(exc):
                    return self._authorize(
                        f"{module.name} · 승인?", target, "승인하고 실행합니다",
                        apply=lambda: eng.scope.add_target(target),
                        proceed=lambda: self._run(module, target),
                        audit=dict(event="scope_add", kind="host", value=target))
                raise
            return self._results(module.name, found)

        self._background(running, work)

    def _background(self, running: Running, work: Callable[[], Page]) -> None:
        """Show `running` until `work` returns the page that replaces it."""
        self._stack.append(running)

        def body():
            try:
                page = work()
            except Exception as exc:  # nothing may take the device down
                page = Notice(running.title, "alert", "작업이 중단됐습니다", str(exc) or type(exc).__name__)
            with self._lock:
                self._stack[self._stack.index(running)] = page

        threading.Thread(target=body, daemon=True).start()

    def _pull(self) -> None:
        running, eng = Running("플리퍼", "캡처 파일 복사"), self.eng

        def work() -> Page:
            saved = flipperlink.pull(eng, progress=lambda n: setattr(running, "found", n))
            return Notice("플리퍼", "file", f"새 파일 {len(saved)}개", "ZERO 모드에서 분석하세요." if saved else "이미 모두 가져왔습니다.")

        self._background(running, work)

    def _phones(self) -> None:
        def work() -> Page:
            found = phone.scan()
            if not found:
                return Notice("진단폰", "phone", "연결된 폰이 없습니다", "USB로 연결하고 폰 잠금을 푸세요.")
            return List("진단폰", [("phone", p.model or p.serial, phone.plan(p).summary, lambda p=p: self._phone(p))
                                for p in found], f"{len(found)}대")

        self._background(Running("진단폰", "USB 장치"), work)

    def _phone(self, p: phone.Phone) -> None:
        plan, blocked = phone.plan(p), phone.check(self.eng, p)
        if plan.step and not blocked:        # FLIPFLOP can run this one: the button screen
            self._stack.append(self._prep_screen(p, plan))
            return
        # The only thing stopping a supported phone is that it is not yet an
        # authorized target — ask right here instead of making them edit a file.
        if (plan.step and blocked and self.eng is not None
                and p.serial not in self.eng.scope.devices):
            active = True
            try:
                self.eng.scope.require_active()
            except Exception:
                active = False
            if active:
                label = f"{p.model or p.serial} / {p.version}".strip(" /")
                self._stack.append(self._authorize(
                    "진단 대상으로 추가?", label, p.serial,
                    apply=lambda: self.eng.scope.devices.add(p.serial),
                    proceed=lambda: self._phone(p),
                    audit=dict(event="scope_device_add", serial=p.serial,
                               model=p.model or "", version=p.version or "")))
                return
        rows = [("head", plan.summary), *(("body", n) for n in plan.notes)]
        if blocked:
            rows += [("label", "잠김"), ("body", blocked)]
        elif plan.tool not in ("-", ""):
            rows += [("label", "셸에서 실행"), ("body", f"flipflop phone prep {p.serial}")]
        rows += [("label", "기기"), ("body", f"{p.model} / {p.version}"), ("body", p.serial)]
        self._stack.append(Text("진단폰", rows, plan.tool))

    def _authorize(self, title: str, label: str, note: str,
                   apply: Callable[[], object], proceed: Callable[[], None],
                   audit: dict) -> Page:
        """A 예/아니오 gate that brings a just-found target into scope right here —
        operator consent, written to engagement.toml and the audit log — then
        continues. So nothing in hand ever needs a text editor to authorize."""
        def yes() -> None:
            self._stack.pop()                               # drop this 예/아니오 page
            apply()
            self.eng.scope.save(self.root / "engagement.toml")
            try:
                self.eng.audit.write(**audit)
            except OSError:
                pass
            proceed()
        return List(title, [
            ("shield", "예 — 승인 대상에 추가", label, yes),
            ("file", "아니오", "돌아가기", self._stack.pop)], note)

    def _prep_screen(self, p: phone.Phone, plan: phone.Plan) -> Prep:
        """The themed Root!/JailBreak! screen; the button runs the real Workshop."""
        label = f"{p.model or p.serial} / {p.version}".strip(" /")
        page = Prep(p.os, plan.tool, label, lambda pw: None)

        def on_start(password: str) -> None:
            eng = self.eng

            def say(line: str) -> None:
                with self._lock:
                    page.say(line)

            def report(pct: float) -> None:
                with self._lock:
                    page.set_percent(pct)

            def work() -> None:
                try:
                    shop = phone.Workshop(eng, p.serial, lambda _q: p.serial,
                                          lambda _q: password, say, report, self._console_run)
                    shop.prep()
                    with self._lock:
                        page.finish(True, "준비 완료")
                except Exception as exc:     # the UI must never go down
                    with self._lock:
                        page.finish(False, str(exc) or type(exc).__name__)

            def pace() -> None:              # keep the bar moving between real milestones
                while page.mode == "run":
                    with self._lock:
                        if page.percent < 92:
                            page.set_percent(page.percent + 1)
                    time.sleep(0.5)

            threading.Thread(target=work, daemon=True).start()
            threading.Thread(target=pace, daemon=True).start()

        page.on_start = on_start
        return page

    def _results(self, title: str, found: list[Finding]) -> Page:
        if not found:
            return Notice(title, "shield", "발견 사항이 없습니다", "저장된 결과가 없습니다.")
        return List(title, [(f.severity, f.title, f.detail, lambda f=f: self._detail(f)) for f in found],
                    f"발견 {len(found)}건")

    def _detail(self, f: Finding) -> None:
        target = Path(f.target).name if self.modules[f.module].side == "zero" else f.target
        rows = [("head", f.title), ("body", f.detail)] if f.detail else [("head", f.title)]
        rows += [("label", "조치"), ("body", f.fix)] if f.fix else []
        self._stack.append(Text("상세", rows + [("label", "대상"), ("body", target)], f"위험도 {LABEL[f.severity]}"))

    def _findings(self) -> None:
        known = [f for f in self.eng.findings() if f.module in self.modules]
        self._stack.append(self._results("발견 사항", known))

    def _report(self) -> None:
        try:
            page = Notice("보고서", "file", "저장했습니다", save(self.eng).name)
        except (OSError, ValueError) as exc:
            page = Notice("보고서", "alert", "만들지 못했습니다", str(exc))
        self._stack.append(page)

    def _scope(self) -> None:
        if self._broken():
            return
        s = self.eng.scope
        allowed = [str(n) for n in s.networks] + sorted(s.hosts)
        mode = "자유 모드 · 제한 없음" if s.free else f"엄격 모드 · 허용 {len(allowed)}"
        self._stack.append(List("승인 범위", [
            ("target", "대상·대역 추가", "IP · CIDR · 호스트 이름", self._scope_add),
            ("alert", "제외 추가", "항상 차단할 IP·대역", self._scope_exclude),
            ("shield", "승인 문서 번호", s.authorization or "미입력", self._scope_auth),
            ("file", "현재 범위 보기", mode, self._scope_view),
            ("radio", "모두 지우기", "자유 모드로 되돌리기", self._scope_clear)], mode))

    def _save_scope(self) -> None:
        self.eng.scope.save(self.root / "engagement.toml")
        self._stamp = None
        self._reload()

    def _scope_apply(self, change: Callable[[object], str]) -> None:
        """Mutate the scope, persist it to engagement.toml, reload, and refresh the screen."""
        try:
            note = change(self.eng.scope)
        except (ValueError, OSError) as exc:
            self._stack.append(Notice("승인 범위", "alert", "처리하지 못했습니다", str(exc)))
            return
        self._save_scope()
        if self._stack and getattr(self._stack[-1], "title", "") == "승인 범위":
            self._stack.pop()                 # replace the stale setup list
        self._scope()
        self._stack.append(Notice("승인 범위", "shield", note, "저장했습니다."))

    def _scope_add(self) -> None:
        def submit(text: str) -> None:
            self._stack.pop()
            if text.strip():
                self._scope_apply(lambda s: s.add_target(text))
        self._ask("대상 추가", "IP · 대역(CIDR) · 호스트 이름", submit)

    def _scope_exclude(self) -> None:
        def submit(text: str) -> None:
            self._stack.pop()
            if text.strip():
                self._scope_apply(lambda s: s.add_exclude(text))
        self._ask("제외 추가", "차단할 IP 또는 대역", submit)

    def _scope_auth(self) -> None:
        def submit(text: str) -> None:
            self._stack.pop()

            def change(s):
                s.authorization = text.strip()
                return f'승인 문서: {text.strip() or "지움"}'
            self._scope_apply(change)
        self._ask("승인 문서", "계약/승인 문서 번호", submit, self.eng.scope.authorization)

    def _scope_clear(self) -> None:
        def change(s):
            s.networks.clear()
            s.hosts.clear()
            s.targets.clear()
            s.exclude.clear()
            s.authorization = ""
            return "자유 모드로 되돌렸습니다"
        self._scope_apply(change)

    def _scope_view(self) -> None:
        s = self.eng.scope
        allowed = [str(n) for n in s.networks] + sorted(s.hosts)
        self._stack.append(Text("승인 범위", [
            ("head", s.name), ("body", "자유 모드 · 제한 없음" if s.free else f"{s.start} ~ {s.end}"),
            ("label", "고객사"), ("body", s.client or "미입력"),
            ("label", "승인 문서"), ("body", s.authorization or "미입력"),
            ("label", "허용"), *(("body", a) for a in allowed or ["전체 (자유 모드)"]),
            ("label", "제외"), *(("body", str(n)) for n in s.exclude or ["없음"])]))

    def _wifi(self) -> None:
        from . import wifi
        running, eng = Running("주변 와이파이", "스캔 준비"), self.eng

        def work() -> Page:
            try:
                aps = wifi.scan(progress=lambda n: setattr(running, "found", n))
            except wifi.WifiError as exc:
                return Notice("주변 와이파이", "radio", "스캔할 수 없습니다", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("wifi_scan", count=len(aps))
                except OSError:
                    pass
            if not aps:
                return Notice("주변 와이파이", "radio", "AP가 안 잡혔습니다",
                              "와이파이가 켜져 있는지 확인하세요.")
            return List("주변 와이파이", [("radio", ap.ssid or "(숨김 SSID)",
                        f"{ap.signal}  ch{ap.channel}  {ap.security}", lambda ap=ap: self._wifi_detail(ap))
                        for ap in aps], f"{len(aps)}개")

        self._background(running, work)

    def _guard(self) -> None:
        """'Check this place': scan nearby Wi-Fi and flag defensive concerns —
        evil-twin clones, open/weak APs, hidden SSIDs. Read-only, no connecting."""
        from . import wifi
        running, eng = Running("주변 점검", "둘레를 듣는 중"), self.eng

        def work() -> Page:
            try:
                aps = wifi.scan(progress=lambda n: setattr(running, "found", n))
            except wifi.WifiError as exc:
                return Notice("주변 점검", "eye", "점검할 수 없습니다", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("guard_scan", count=len(aps))
                except OSError:
                    pass
            findings = wifi.audit_aps(aps)
            if not findings:
                return Notice("주변 점검", "shield", f"이상 징후 없음 · AP {len(aps)}개",
                              "주변 와이파이에서 뚜렷한 위협 신호는 보이지 않습니다.")
            return List("주변 점검", [(sev, title, "", lambda t=title, d=detail: self._guard_detail(t, d))
                                   for sev, title, detail in findings], f"{len(findings)}건")

        self._background(running, work)

    def _guard_detail(self, title: str, detail: str) -> None:
        self._stack.append(Text("주변 점검", [("head", title), ("body", detail)]))

    def _wifi_detail(self, ap) -> None:
        self._stack.append(Text(ap.ssid or "(숨김 SSID)", [
            ("head", ap.ssid or "(숨김 SSID)"),
            ("label", "BSSID"), ("body", ap.bssid or "불명"),
            ("label", "신호"), ("body", ap.signal),
            ("label", "채널"), ("body", str(ap.channel)),
            ("label", "보안"), ("body", ap.security or "불명")], "AP"))

    def _nfc(self) -> None:
        from . import nfc
        running, eng = Running("라이브 NFC", "태그를 리더에 대세요"), self.eng

        def work() -> Page:
            try:
                tag = nfc.read_any(timeout=20)     # 13.56MHz + 125kHz, 붙은 리더 자동 사용
            except nfc.NfcError as exc:
                return Notice("라이브 NFC", "card", "읽을 수 없습니다", str(exc))
            if tag is None:
                return Notice("라이브 NFC", "card", "태그가 없습니다",
                              "리더에 태그를 대고 다시 시도하세요.")
            if eng is not None:
                try:
                    eng.audit.write("nfc_read", uid=tag.uid, kind=tag.kind)
                except OSError:
                    pass
            rows = [("head", tag.kind), ("label", "UID"), ("body", tag.uid)]
            rows += [("label", "정보"), *(("body", d) for d in tag.detail)]
            info = Text("라이브 NFC", rows, "탭 완료")
            if "Classic" in tag.kind:          # CRYPTO1 is broken, so cloning is possible
                return List("NFC · 복제 가능", [
                    ("card", "이 카드 복제", "원본 키 복구 → 매직카드에 기록",
                     lambda t=tag: self._nfc_clone(t)),
                    ("file", "정보만 보기", tag.uid, lambda p=info: self._stack.append(p))],
                    tag.uid)
            return info

        self._background(running, work)

    def _nfc_clone(self, tag) -> None:
        """Step 1: recover the card's keys and dump it. Authorized targets only;
        the device logs it. On success, offer to write the dump to a magic card."""
        from . import nfc
        import os
        import tempfile
        eng = self.eng
        dump = tempfile.NamedTemporaryFile(prefix="ff-", suffix=".mfd", delete=False).name
        os.unlink(dump)                        # keep only the path; mfoc writes it fresh
        running = Running("NFC 복제", "원본 키 복구 중 (몇 분 걸릴 수 있음)")

        def work() -> Page:
            try:
                found, total = nfc.recover_and_dump(dump, timeout=240)
            except nfc.NfcError as exc:
                return Notice("NFC 복제", "card", "키 복구 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("nfc_clone_dump", uid=tag.uid, sectors=f"{found}/{total}")
                except OSError:
                    pass
            return List("NFC 복제", [
                ("card", "매직카드에 기록", "빈 매직카드(gen1a)를 리더에 올리고 선택",
                 lambda: self._nfc_write(dump, tag))], f"키 {found}/{total}")

        self._background(running, work)

    def _nfc_write(self, dump: str, tag) -> None:
        """Step 2: write the dump onto a magic (UID-writable) card."""
        from . import nfc
        eng = self.eng
        running = Running("NFC 복제", "매직카드에 기록 중")

        def work() -> Page:
            try:
                nfc.write_clone(dump, timeout=120)
            except nfc.NfcError as exc:
                return Notice("NFC 복제", "card", "기록 실패", str(exc))
            if eng is not None:
                try:
                    eng.audit.write("nfc_clone_write", uid=tag.uid)
                except OSError:
                    pass
            return Notice("NFC 복제", "card", "복제 완료",
                          f"{tag.uid} → 매직카드에 기록했습니다. 승인 범위 내에서만 사용하세요.")

        self._background(running, work)

import datetime as dt
import http.server
import hashlib
import ipaddress
import json
import os
import pty
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import tty
import unittest
import urllib.error
import urllib.request
import warnings
from pathlib import Path
from unittest import mock

from flipflop import flipperlink, phone, prep, report, secret
from flipflop.core import Engagement, Finding, Target, load_modules
from flipflop import shell
from flipflop.device import Device
from flipflop.pages import Entry
from flipflop.shell import Shell
from flipflop.scope import ScopeError
from flipflop.canvas import BODY, HEIGHT, WIDTH
from flipflop.webui import make_server

SAMPLES = Path(__file__).parent.parent / "samples"
MODS = load_modules()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def eng(self, **over):
        today = dt.date.today()
        conf = {"name": '"t"', "authorization": '"A-1"', "start": today, "end": today,
                "networks": '["127.0.0.0/8"]', "max_connections_per_second": 1000, **over}
        (self.root / "engagement.toml").write_text("\n".join(f"{k} = {v}" for k, v in conf.items()))
        return Engagement(self.root)

    def serve(self, tls=None):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Set-Cookie", "sid=1; HttpOnly")
                self.end_headers()

            def log_message(self, *a):
                pass

        class Quiet(http.server.ThreadingHTTPServer):
            def handle_error(self, *a):
                pass

        srv = Quiet(("127.0.0.1", 0), H)
        if tls:
            srv.socket = tls.wrap_socket(srv.socket, server_side=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_port

    def titles(self, eng, mod, target):
        return [f.title for f in eng.run(MODS[mod], str(target))]


class ScopeTests(Base):
    def events(self):
        return [json.loads(x)["event"] for x in (self.root / "audit.jsonl").read_text().splitlines()]

    def test_blocks_outside_scope(self):
        # A scoped engagement still blocks excluded hosts and out-of-window dates.
        yesterday = dt.date.today() - dt.timedelta(days=1)
        for over in ({"exclude": '["127.0.0.1"]'}, {"start": yesterday, "end": yesterday}):
            with self.subTest(over), mock.patch("socket.create_connection") as dial:
                with self.assertRaises(ScopeError):
                    self.titles(self.eng(**over), "ports", "127.0.0.1:80")
                dial.assert_not_called()
        self.assertIn("blocked", self.events())

    def test_free_mode_runs_without_scope(self):
        # No targets configured = free mode: runs, exclude still applies, still audited.
        eng = self.eng(networks="[]", authorization='""', targets="[]")
        self.assertTrue(eng.scope.free)
        eng.scope.require_active()                      # free mode: no gate
        eng.scope.check("8.8.8.8", "8.8.8.8")           # anything allowed
        with self.assertRaises(ScopeError):             # except an explicit exclude
            self.eng(networks="[]", exclude='["127.0.0.1"]').scope.check("h", "127.0.0.1")

    def test_name_resolving_out_of_scope_is_blocked(self):
        info = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.9", 80))]
        with mock.patch("socket.getaddrinfo", return_value=info), self.assertRaises(ScopeError):
            self.titles(self.eng(), "ports", "inside.test:80")

    def test_exclude_beats_host_and_mapped_ipv6(self):
        eng = self.eng(hosts='["a.test"]', exclude='["10.0.0.1"]')
        for address in ("10.0.0.1", "::ffff:10.0.0.1"):
            with self.assertRaises(ScopeError):
                eng.scope.check("a.test", address)
        eng.scope.check("A.test.", "10.0.0.2")

    def test_init_template_is_free_mode_and_not_overwritten(self):
        Engagement.init(self.root)
        scope = Engagement(self.root).scope
        self.assertTrue(scope.free)               # a fresh template is free mode
        scope.require_active()                    # which runs without a gate
        with self.assertRaises(FileExistsError):
            Engagement.init(self.root)

    def test_target_parsing(self):
        self.assertEqual(Target.parse("::1").host, "::1")
        self.assertEqual(Target.parse("https://a.test/x?y=1").path, "/x?y=1")
        for bad in ("", "ftp://a", "a:99999", "http://u@a", "a b"):
            with self.assertRaises(ValueError):
                Target.parse(bad)


class ReconTests(Base):
    def _icmp_ok(self):
        try:
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP).close()
            return True
        except OSError:
            return False

    def test_sweep_skips_excluded_and_audits(self):
        if not self._icmp_ok():
            self.skipTest("ICMP 사용 불가 환경")
        eng = self.eng(networks='["127.0.0.0/29"]', exclude='["127.0.0.3"]', hosts='["localhost"]')
        hosts = [h for h, _ in eng.sweep()]
        self.assertNotIn("127.0.0.3", hosts)           # excluded address is never probed
        self.assertIn("127.0.0.1", hosts)              # loopback answers
        self.assertIn("localhost", hosts)              # named host too
        events = [json.loads(x)["event"] for x in (self.root / "audit.jsonl").read_text().splitlines()]
        self.assertIn("blocked", events)               # the excluded address, logged
        self.assertIn("ping", events)                  # the real probes, logged

    def test_sweep_without_icmp_explains(self):
        with mock.patch("flipflop.core.socket.socket", side_effect=OSError("no icmp")):
            with self.assertRaises(OSError) as err:
                self.eng().sweep()
        self.assertIn("ICMP", str(err.exception))       # a message the UI can show, not a crash

    def test_recon_chooser_and_manual_entry(self):
        self.eng()
        dev = Device(self.root)
        dev.press("down")                                # home -> menu (WiFi)
        dev.press("ok")                                  # -> WiFi 서브메뉴 (정찰)
        dev.press("ok")                                  # 정찰 -> chooser
        chooser = dev._stack[-1]
        self.assertEqual([i[1] for i in chooser.items],
                         ["지금 네트워크 스캔", "승인 대역 전체", "IP 직접 입력"])
        chooser.pos = 2
        dev.press("ok")                                  # -> Entry keyboard
        entry = dev._stack[-1]
        self.assertIsInstance(entry, Entry)
        entry.text = "bad host!!"                         # a malformed target
        entry._press("OK")
        self.assertEqual(type(dev._stack[-1]).__name__, "Notice")   # refused, not a crash

    def test_manual_entry_opens_one_modules(self):
        got = []
        entry = Entry("t", "p", got.append, lambda: got.append("cancel"))
        for ch in "10.0.0.5":
            entry._press(ch)
        entry._press("OK")
        self.assertEqual(got, ["10.0.0.5"])
        entry.key("back")                                # back cancels
        self.assertEqual(got[-1], "cancel")

    def test_local_scan_offers_authorize_out_of_scope(self):
        # Out-of-scope current network no longer dead-ends: it offers 예/아니오,
        # and 예 authorizes the /24 in place (persisted) instead of a text editor.
        self.eng(networks='["10.9.9.0/24"]')
        dev = Device(self.root)
        with mock.patch("flipflop.device._local_ipv4", return_value="192.168.50.10"):
            dev.press("down")
            dev.press("ok")                              # WiFi 서브메뉴
            dev.press("ok")                              # chooser
            dev._stack[-1].pos = 0                        # 지금 네트워크 스캔
            dev.press("ok")
        gate = dev._stack[-1]
        self.assertEqual(type(gate).__name__, "List")
        self.assertEqual(gate.title, "지금 네트워크")
        net = "192.168.50.0/24"
        self.assertTrue(all(ipaddress.ip_network(net) != n for n in dev.eng.scope.networks))
        gate.pos = 0                                      # 예 — 승인 대상에 추가
        dev.press("ok")
        self.assertIn(ipaddress.ip_network(net), dev.eng.scope.networks)
        self.assertIn(net, (self.root / "engagement.toml").read_text())


class ShellTests(Base):
    def test_complete_and_run_command(self):
        self.assertIn("echo", shell.complete("ech", "/")[1])
        self.assertEqual(shell.complete("", "/"), (None, []))       # bare ⇥ lists nothing
        self.assertEqual(shell.run_command("echo hi", "/"), (["hi"], "/"))
        self.assertEqual(shell.run_command("cd /tmp", "/")[1], "/tmp")   # cd persists
        self.assertIn("없습니다", shell.run_command("cd /no-such-xyz", "/")[0][0])
        self.assertIn("종료 코드", shell.run_command("false", "/")[0][-1])

    def test_shell_page_runs_and_exits(self):
        ran, exited = [], []
        sh = Shell(lambda: exited.append(1), ran.append, "/")
        for ch in "echo hi":
            sh._press(ch if ch != " " else "SPC")
        self.assertEqual(sh.line, "echo hi")
        sh._press("RUN")
        self.assertEqual(sh.mode, "run")                            # busy; device will run it
        self.assertTrue(sh.busy)
        self.assertEqual(ran, ["echo hi"])
        sh.finish(["hi"], "/")                                      # device's callback
        self.assertEqual(sh.mode, "keys")
        self.assertIn("hi", sh.out)
        sh.mode = "console"
        sh.key("back")                                              # console back = exit
        self.assertEqual(exited, [1])

    def test_shell_tab_opens_picker(self):
        sh = Shell(lambda: None, lambda c: None, "/")
        sh.line = "l"
        sh._tab()
        self.assertEqual(sh.mode, "pick")
        self.assertGreaterEqual(len(sh.matches), 2)
        sh._pick_key("ok")                                          # choose the highlighted one
        self.assertEqual(sh.mode, "keys")
        self.assertTrue(sh.line.startswith("l"))

    def test_typed_text_reaches_shell(self):
        self.eng()
        dev = Device(self.root)
        self.assertFalse(dev.accepts_text())            # the home screen does not type
        dev.press("down")                               # home -> menu
        menu = dev._stack[-1]
        menu.pos = [i[1] for i in menu.items].index("도구")
        dev.press("ok")                                 # -> 도구 서브메뉴
        sub = dev._stack[-1]
        sub.pos = [i[1] for i in sub.items].index("셸")
        dev.press("ok")                                 # -> 셸
        self.assertTrue(dev.accepts_text())
        dev.type_text("echo hi")
        self.assertEqual(dev._stack[-1].line, "echo hi")
        dev.type_text("\b")                             # backspace
        self.assertEqual(dev._stack[-1].line, "echo h")

    def test_shell_command_is_audited(self):
        self.eng()
        dev = Device(self.root)
        dev.press("down")                               # home -> menu
        menu = dev._stack[-1]
        menu.pos = [i[1] for i in menu.items].index("도구")
        dev.press("ok")                                 # -> 도구 서브메뉴
        sub = dev._stack[-1]
        sub.pos = [i[1] for i in sub.items].index("셸")
        dev.press("ok")                                 # -> 셸
        sh = dev._stack[-1]
        sh.line = "echo audited"
        sh._press("RUN")
        for _ in range(100):
            if sh.mode != "run":
                break
            time.sleep(0.05)
        events = [json.loads(x)["event"] for x in (self.root / "audit.jsonl").read_text().splitlines()]
        self.assertIn("shell", events)


class AuditTests(Base):
    def test_detects_edit(self):
        eng = self.eng()
        for i in range(3):
            eng.audit.write("x", i=i)
        self.assertEqual(eng.audit.verify()[0], 3)
        path = self.root / "audit.jsonl"
        path.write_text(path.read_text().replace('"i": 1', '"i": 9'))
        with self.assertRaises(ValueError):
            eng.audit.verify()


    def test_two_writers_keep_one_chain(self):
        a, b = self.eng(), self.eng()
        for eng in (a, b, a):
            eng.audit.write("x")
        self.assertEqual(a.audit.verify()[0], 3)


class ModuleTests(Base):
    def test_offline(self):
        eng = self.eng()
        self.assertEqual(self.titles(eng, "subghz", SAMPLES / "gate_static.sub"), ["고정 코드 무선 리모컨"])
        found = list(eng.run(MODS["nfc"], str(SAMPLES / "badge_classic.nfc")))
        self.assertIn("섹터 0에서", found[1].detail)
        self.assertEqual(self.titles(eng, "badusb", SAMPLES / "usb_awareness.txt"), ["스크립트: 알려진 위험 패턴 없음"])
        bad = self.root / "x.txt"
        bad.write_text("REM iex\nSTRING powershell -w hidden iex (x)\n")
        self.assertEqual(len(self.titles(eng, "badusb", bad)), 2)
        with self.assertRaises(ValueError):
            self.titles(eng, "nfc", SAMPLES / "gate_static.sub")

    def test_network(self):
        eng, port = self.eng(), self.serve()
        self.assertEqual(self.titles(eng, "ports", f"127.0.0.1:{port}"), [f"열린 포트 {port}/tcp"])
        titles = self.titles(eng, "web", f"http://127.0.0.1:{port}/")
        self.assertIn("암호화되지 않은 HTTP", titles)
        self.assertIn("쿠키 속성 누락: sid", titles)

    def test_ping(self):
        try:
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP).close()
        except PermissionError:
            self.skipTest("ICMP sockets are not allowed here")
        eng = self.eng(exclude='["127.0.0.2"]')
        self.assertEqual(self.titles(eng, "ping", "127.0.0.1"), ["ICMP 응답 있음"])
        titles = self.titles(eng, "ping", "127.0.0.0/30")
        self.assertIn("살아 있는 호스트 127.0.0.1", titles)
        self.assertNotIn("살아 있는 호스트 127.0.0.2", titles)
        with self.assertRaises(ScopeError):
            self.titles(eng, "ping", "192.0.2.0/30")

    @unittest.skipUnless(shutil.which("openssl"), "openssl needed")
    def test_tls(self):
        cert, key = self.root / "c.pem", self.root / "k.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=x",
                        "-keyout", key, "-out", cert, "-days", "2"], check=True, capture_output=True)
        for legacy in (False, True):
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            if legacy:
                ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", DeprecationWarning)
                    ctx.minimum_version = ssl.TLSVersion.TLSv1
            else:
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            titles = self.titles(self.eng(), "tls", f"127.0.0.1:{self.serve(ctx)}")
            self.assertIn("인증서 검증 실패", titles)
            self.assertEqual("TLS 1.0 허용" in titles, legacy)


class FrontEndTests(Base):
    def test_device_flow_and_report(self):
        (self.root / "captures").mkdir()
        shutil.copy(SAMPLES / "gate_static.sub", self.root / "captures")
        self.eng()
        dev = Device(self.root)
        for key in ("ok", "up", "ok", "ok"):  # ZERO > Sub-GHz (last) > file
            dev.press(key)
        deadline = time.time() + 5
        while dev.busy and time.time() < deadline:
            time.sleep(0.01)
        self.assertIn("고정 코드", dev.describe())
        dev.press("ok")
        self.assertIn("조치", dev.describe())
        self.assertEqual(len(dev.frame().packed()), WIDTH * HEIGHT // 4)
        self.assertIn("고정 코드", report.build(dev.eng))

    def test_device_prep_screen_runs_workshop(self):
        self.eng(devices='["SER123"]')
        dev = Device(self.root)
        p = phone.Phone("SER123", "ios", "ready", "iPhone X", "16.3", {"chip": "t8015", "passcode": "false"})
        seen = {}

        class FakeShop:
            def __init__(s, eng, serial, ask, secret_, say, report, run):
                seen["pw"], seen["serial"] = secret_(""), serial
                s.report, s.say, s.run = report, say, run

            def prep(s):
                s.say("DFU 확인")
                s.report(50)
                seen["code"] = s.run(["palera1n"])     # goes through the console lender
                seen["ran"] = True

        self.enterContext(mock.patch.object(phone, "check", lambda e, ph: ""))
        self.enterContext(mock.patch.object(phone, "Workshop", FakeShop))
        dev.enable_console()
        dev._phone(p)
        page = dev._stack[-1]
        self.assertIsInstance(page, prep.Prep)
        self.assertEqual(page.button, "JailBreak!")
        for key in ("ok", "ok", "back", "down", "ok"):  # open kbd, type '1', close, button, go
            dev.press(key)
        deadline = time.time() + 5
        while page.mode == "run" and time.time() < deadline:
            req = dev.console_pending()  # stand in for the framebuffer lending its terminal
            if req:
                req["code"] = 0
                req["event"].set()
            time.sleep(0.01)
        self.assertEqual(page.mode, "done")
        self.assertEqual(seen, {"pw": "1", "serial": "SER123", "code": 0, "ran": True})
        self.assertEqual(len(dev.frame().packed()), WIDTH * HEIGHT // 4)
        dev.press("ok")                 # any key closes the finished screen
        self.assertIsNot(dev._stack[-1], page)

    def test_console_lending(self):
        self.eng()
        dev = Device(self.root)
        dev.enable_console()
        got = {}

        def worker():
            got["code"] = dev._console_run(["palera1n", "-x"])

        t = threading.Thread(target=worker)
        t.start()
        req, deadline = None, time.time() + 2
        while req is None and time.time() < deadline:
            req = dev.console_pending()
            time.sleep(0.005)
        self.assertEqual(req["cmd"], ["palera1n", "-x"])    # the front end sees the request
        req["code"] = 0
        req["event"].set()
        t.join(2)
        self.assertEqual(got["code"], 0)                    # and the worker unblocks with the code

    def test_console_falls_back_without_front_end(self):
        self.eng()
        dev = Device(self.root)                             # no enable_console(): run it directly
        self.assertEqual(dev._console_run(["true"]), 0)
        self.assertNotEqual(dev._console_run(["false"]), 0)

    def test_untrusted_text(self):
        self.assertNotIn("\x1b", Finding("info", "a\x1b[31m\n# b").title)
        self.assertNotIn("<img", report._md("<img src=x>"))
        self.assertTrue(all(BODY.width(r) <= 60 for r in BODY.wrap("가나다" * 20 + " a b", 60)))

    def device(self):
        self.eng()
        return Device(self.root)

    def test_broken_scope_is_shown_then_reloaded(self):
        (self.root / "engagement.toml").write_text("name = ")
        dev = Device(self.root)
        dev.press("ok")
        self.assertIn("설정 오류", dev.describe())
        dev.press("back")
        self.eng()
        dev.press("ok")
        self.assertIn("ZERO", dev.describe())

    def test_web_requires_token(self):
        srv, url = make_server(self.device(), 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base, token = url.split("/#")
        with self.assertRaises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(base + "/api/screen")
        self.assertEqual(err.exception.code, 403)
        err.exception.close()
        req = urllib.request.Request(base + "/api/key/down", method="POST", headers={"X-Token": token})
        with urllib.request.urlopen(req) as res:
            self.assertIn("WiFi", json.load(res)["text"])   # home -> 메뉴 그리드 (pos0 WiFi)

    def test_web_typing_to_shell(self):
        self.eng()
        srv, url = make_server(Device(self.root), 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base, token = url.split("/#")

        def post(path, body=None):
            data = body.encode() if body else None
            req = urllib.request.Request(base + path, method="POST", data=data, headers={"X-Token": token})
            with urllib.request.urlopen(req) as res:
                return json.load(res)

        def get():
            req = urllib.request.Request(base + "/api/screen", headers={"X-Token": token})
            with urllib.request.urlopen(req) as res:
                return json.load(res)

        self.assertFalse(get()["typing"])                   # home: no typing
        post("/api/key/down")                               # -> menu grid (pos 0: WiFi)
        post("/api/key/down")                               # 2열: 한 줄씩 -> pos 2 (무선)
        post("/api/key/down")                               # -> pos 4 (도구)
        post("/api/key/ok")                                 # -> 도구 서브메뉴 (pos 0: 셸)
        self.assertTrue(post("/api/key/ok")["typing"])      # shell: typing on
        bare = urllib.request.Request(base + "/api/text", method="POST", data=b"x")
        with self.assertRaises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(bare)                    # text endpoint needs the token too
        self.assertEqual(err.exception.code, 403)
        err.exception.close()
        self.assertIn("echo ok", post("/api/text", "echo ok")["text"])

    def test_oscillation_easter_egg(self):
        dev = self.device()
        for _ in range(4):
            dev.press("right")
            dev.press("left")
        self.assertIn("발진", dev.describe())


class PhoneTests(Base):
    PROPS = ("[ro.product.manufacturer]: [Google]\n[ro.product.model]: [Pixel 7]\n[ro.build.version.release]: [14]\n"
             "[ro.build.fingerprint]: [fp/1]\n[ro.product.first_api_level]: [33]\n[sys.oem_unlock_allowed]: [1]\n"
             "[ro.boot.flash.locked]: [%s]\n")

    def bench(self, locked, answers, passwords=(), devices='["SER123"]'):
        """A fake phone on USB; returns the workshop and every command it was sent."""
        eng, calls = self.eng(devices=devices), []
        patched = self.root / "remote"

        def fake(*args, timeout=0):
            calls.append(" ".join(args))
            line = calls[-1]
            if "getprop" in line:
                return self.PROPS % ("1" if locked else "0")
            if " pull " in line:
                Path(args[-1]).write_bytes(b"ANDROID!patched")
            return {"adb devices": "List of devices attached\nSER123\tdevice",
                    "fastboot devices": "SER123\tfastboot" if any("reboot bootloader" in c for c in calls) else "",
                    "fastboot -s SER123 getvar unlocked": "unlocked: yes",
                    "fastboot -s SER123 getvar has-slot:init_boot": "has-slot:init_boot: yes"}.get(
                line, "/sdcard/Download/magisk_patched-1.img" if "ls -t" in line and patched.exists() else "")

        self.enterContext(mock.patch.object(phone, "sh", fake))
        self.enterContext(mock.patch.object(phone.shutil, "which", lambda t: t if t in ("adb", "fastboot") else None))
        self.enterContext(mock.patch.object(phone.time, "sleep"))
        self.enterContext(mock.patch.object(secret, "PATH", self.root / "unlock.json"))
        ask, hidden = iter(answers), iter(passwords)
        shop = phone.Workshop(eng, "SER123", lambda _: next(ask), lambda _: next(hidden), lambda _: None)
        return shop, calls

    def changed(self, calls):
        return [c for c in calls if any(w in c for w in ("flash", "reboot bootloader", "install", "push"))]

    def test_unlock_needs_password_and_serial(self):
        good = "correct horse"
        cases = [(None, [good], ["SER123"], False), (good, ["a", "b", "c"], ["SER123"], False),
                 (good, [good], ["yes"], False), (good, ["bad", good], ["SER123"], True)]
        for stored, typed, answers, allowed in cases:
            with self.subTest(stored=stored, typed=typed, answers=answers):
                shop, calls = self.bench(True, answers, typed)
                secret.PATH.unlink(missing_ok=True)
                if stored:
                    secret.store(stored)
                    self.assertNotIn(stored, secret.PATH.read_text())
                if allowed:
                    shop.prep()
                    self.assertIn("fastboot -s SER123 flashing unlock", calls)
                else:
                    with self.assertRaises(phone.PhoneError):
                        shop.prep()
                    self.assertEqual(self.changed(calls), [])
        with self.assertRaises(ValueError):
            secret.store("short")

    def test_unregistered_phone_is_never_touched(self):
        shop, calls = self.bench(True, [], devices="[]")
        with self.assertRaises(ScopeError):
            shop.prep()
        self.assertEqual(calls, [])

    def test_magisk_two_step_flash(self):
        shop, calls = self.bench(False, ["SER123", "SER123"])
        with self.assertRaises(phone.PhoneError):  # no stock image yet
            shop.prep()
        shop.dir.mkdir(parents=True)
        (shop.dir / "init_boot.img").write_bytes(b"ANDROID!stock")
        (shop.files / "Magisk.apk").write_bytes(b"apk")
        shop.prep()
        self.assertTrue(any("install -r" in c for c in calls))
        self.assertFalse(any(" flash " in c for c in calls))
        (self.root / "remote").touch()
        shop.prep()
        self.assertIn(f"fastboot -s SER123 flash init_boot {shop.dir / 'patched.img'}", calls)
        self.assertEqual(calls[-1], "fastboot -s SER123 reboot")

    def test_ios_tool_choice(self):
        for chip, version, tool in (("t8015", "16.7.10", "palera1n"), ("t8010", "15.0", "palera1n"),
                                    ("t8010", "14.8", "checkra1n"), ("t8020", "18.7.1", "Dopamine"),
                                    ("t8030", "26.0.1", "Dopamine"), ("t8030", "26.1", "-"),
                                    ("t8110", "17.3.1", "Dopamine"), ("t8110", "18.0", "-"), ("t9999", "17.0", "-"),
                                    # older-version tools, and A12+ sideload jailbreaks
                                    ("s8000", "11.3", "unc0ver"), ("t8030", "14.4", "unc0ver"),
                                    ("s8000", "13.5", "checkra1n"), ("t8101", "15.7", "Dopamine")):
            got = phone.plan(phone.Phone("u", "ios", "ready", "", version, {"chip": chip}))
            self.assertEqual(got.tool, tool, (chip, version))

    def test_ios_checkm8_mentions_winra1n_and_alternatives(self):
        got = phone.plan(phone.Phone("u", "ios", "ready", "", "14.8", {"chip": "t8015"}))
        joined = " ".join(got.notes)
        self.assertIn("winra1n", joined)            # the Windows GUI gets a mention
        self.assertIn("unc0ver", joined)            # and the sideload alternatives
        self.assertEqual(got.step, "")              # checkra1n is guidance, not automated


class FlipperTests(Base):
    FILES = {"/ext/subghz/my gate.sub": (SAMPLES / "gate_static.sub").read_bytes(),
             "/ext/nfc/a/badge.nfc": b"Filetype: x\r\n>: tricky\n", "/ext/nfc/assets/keys.nfc": b"db",
             "/ext/lfrfid/readme.md": b"no"}

    def fake_flipper(self, fd):
        def reply(line):
            verb, path = re.fullmatch(r'storage (\w+) "(.+)"', line).groups()
            if verb == "tree":
                rows = [f"\t[F] {p} {len(d)}b\r\n" for p, d in self.FILES.items() if p.startswith(path + "/")]
                return "".join(rows or ["Storage error: file/dir not exist\r\n"]).encode()
            data = self.FILES[path]
            return b"Size: %d\r\n%s\r\n" % (len(data), data) if verb == "read" else hashlib.md5(data).hexdigest().encode() + b"\r\n"

        line = b""
        os.write(fd, b"Welcome\r\n>: ")
        while True:
            try:
                char = os.read(fd, 1)
            except OSError:
                return
            if char == b"\r":
                os.write(fd, line + b"\r\n" + (reply(line.decode()) if line else b"") + b"\r\n>: ")
                line = b""
            else:
                line += char

    def test_pull(self):
        master, slave = pty.openpty()
        tty.setraw(slave)
        self.addCleanup(os.close, slave)
        threading.Thread(target=self.fake_flipper, args=(master,), daemon=True).start()
        eng, port = self.eng(), Path(os.ttyname(slave))
        self.assertEqual({p.name for p in flipperlink.pull(eng, port)}, {"my gate.sub", "badge.nfc"})
        self.assertEqual((eng.captures / "badge.nfc").read_bytes(), self.FILES["/ext/nfc/a/badge.nfc"])
        (eng.captures / "badge.nfc").write_bytes(b"mine")
        self.assertEqual([p.name for p in flipperlink.pull(eng, port)], ["badge-1.nfc"])
        self.assertEqual((eng.captures / "badge.nfc").read_bytes(), b"mine")

    def test_new_file_types(self):
        eng = self.eng()
        for mod, name, body, title in (
                ("lfrfid", "a.rfid", "Filetype: Flipper RFID key\nKey type: EM4100\nData: 01", "125 kHz 출입카드 사용"),
                ("ibutton", "a.ibtn", "Filetype: Flipper iButton key\nProtocol: DS1990\n", "iButton 접촉식 키 사용"),
                ("infrared", "a.ir", "Filetype: IR signals file\nname: Power\n", "인증 없는 적외선 제어")):
            (self.root / name).write_text(body)
            self.assertEqual(self.titles(eng, mod, self.root / name), [title])


class SetupAndLiveTests(Base):
    def device(self):
        Engagement.init(self.root)
        return Device(self.root)

    def test_scope_edit_writes_toml_and_gates(self):
        d = self.device()
        d.soft_keyboard = True
        self.assertTrue(d.eng.scope.free)                   # fresh = free mode
        d._scope()
        d._scope_add()
        self.assertIsInstance(d._stack[-1], Entry)
        self.assertTrue(d._stack[-1].soft)                  # web/desktop hides the keypad
        d.type_text("10.20.0.0/24")
        self.assertEqual(d.edit_text(), "10.20.0.0/24")     # native input mirror
        d.type_text("\n")                                   # submit
        self.assertIn("10.20.0.0/24", (self.root / "engagement.toml").read_text())
        self.assertFalse(d.eng.scope.free)                  # now a scoped engagement
        d._scope()
        d._scope_clear()
        self.assertTrue(d.eng.scope.free)                   # cleared back to free mode

    def test_soft_shell_types_and_exits(self):
        d = self.device()
        d.soft_keyboard = True
        d._shell()
        sh = d._stack[-1]
        self.assertTrue(sh.soft and d.accepts_text())
        d.type_text("echo hi")
        self.assertEqual(d.edit_text(), "echo hi")
        d.frame()                                           # soft draw must not raise
        before = len(d._stack)
        d.press("back")                                     # back exits the shell
        self.assertLess(len(d._stack), before)

    def test_samples_seeded_on_init(self):
        Engagement.init(self.root)
        self.assertTrue({p.name for p in (self.root / "captures").iterdir()})

    def test_wifi_parse_and_no_tool(self):
        from flipflop import wifi
        self.assertEqual(wifi._split_terse(r"Lab:DE\:AD\:BE\:EF\:00\:01:11:88:WPA2"),
                         ["Lab", "DE:AD:BE:EF:00:01", "11", "88", "WPA2"])
        with mock.patch("shutil.which", return_value=None), self.assertRaises(wifi.WifiError):
            wifi.scan()

    def test_nfc_parse_and_no_reader(self):
        from flipflop import nfc
        tag = nfc._parse("ISO/IEC 14443A (106 kbps) target:\n"
                         "    ATQA (SENS_RES): 00  04\n"
                         "       UID (NFCID1): 04  a2  b3  c4\n"
                         "      SAK (SEL_RES): 08\n")
        self.assertEqual(tag.uid, "04:A2:B3:C4")
        self.assertIn("Classic 1K", tag.kind)
        with mock.patch("shutil.which", return_value=None), self.assertRaises(nfc.NfcError):
            nfc.read_tag(timeout=2)

    def test_nfc_clone_recover_and_write(self):
        from flipflop import nfc
        with mock.patch("flipflop.nfc.shutil.which", return_value=None), \
             self.assertRaises(nfc.NfcError):                         # mfoc 없음 → 친절한 오류
            nfc.recover_and_dump("/tmp/none.mfd")
        dump = tempfile.NamedTemporaryFile(suffix=".mfd", delete=False)
        dump.write(b"x" * 1024); dump.close()
        recovered = subprocess.CompletedProcess([], 0,
            "Sector 00 ... Found Key: A\nSector 01 ... Found Key: B\nSector 02 ...\n", "")
        with mock.patch("flipflop.nfc.shutil.which", return_value="mfoc"), \
             mock.patch("flipflop.nfc.subprocess.run", return_value=recovered):
            self.assertEqual(nfc.recover_and_dump(dump.name), (2, 3))
        ok = subprocess.CompletedProcess([], 0, "32 blocks written, done.", "")
        with mock.patch("flipflop.nfc.shutil.which", return_value="nfc-mfclassic"), \
             mock.patch("flipflop.nfc.subprocess.run", return_value=ok):
            self.assertIsNone(nfc.write_clone(dump.name))            # 매직카드 기록 성공
        bad = subprocess.CompletedProcess([], 1, "", "not a magic card: block 0 locked")
        with mock.patch("flipflop.nfc.shutil.which", return_value="nfc-mfclassic"), \
             mock.patch("flipflop.nfc.subprocess.run", return_value=bad), \
             self.assertRaises(nfc.NfcError):                         # 매직카드 아님 → 오류
            nfc.write_clone(dump.name)
        os.unlink(dump.name)

    def test_nfc_lf_parse_and_read_any(self):
        from flipflop import nfc
        # EM4100 frame: STX + 10 hex (5 bytes) + 2 hex XOR + ETX
        data = [0x12, 0x34, 0x56, 0x78, 0x9A]
        x = 0
        for b in data:
            x ^= b
        frame = bytearray(b"\x02" + b"123456789A" + f"{x:02X}".encode() + b"\x03")
        tag = nfc._parse_lf(frame)
        self.assertEqual(tag.uid, "12:34:56:78:9A")
        self.assertIn("125kHz", tag.kind)
        self.assertIsNone(nfc._parse_lf(bytearray(b"\x02garbage")))      # incomplete -> None
        # read_any routing across the two readers
        with mock.patch("flipflop.nfc.readers", return_value=[]), \
             self.assertRaises(nfc.NfcError):                            # nothing attached
            nfc.read_any()
        with mock.patch("flipflop.nfc.readers", return_value=["HF"]), \
             mock.patch("flipflop.nfc.read_tag",
                        return_value=nfc.Tag("AA", "MIFARE Classic 1K")):
            self.assertEqual(nfc.read_any().uid, "AA")                   # HF hit
        with mock.patch("flipflop.nfc.readers", return_value=["HF", "LF"]), \
             mock.patch("flipflop.nfc.read_tag", return_value=None), \
             mock.patch("flipflop.nfc.read_lf",
                        return_value=nfc.Tag("12:34", "EM4100 (125kHz LF)")):
            self.assertIn("125kHz", nfc.read_any().kind)                 # HF empty -> LF

    def test_can_parse_summarize_and_obd(self):
        from flipflop import can
        cid, data, ext = can.parse_frame("7DF#0201050000000000")
        self.assertEqual((cid, ext), (0x7DF, False))
        self.assertEqual(data, bytes.fromhex("0201050000000000"))
        self.assertTrue(can.parse_frame("18DAF110#1122")[2])          # 29-bit extended id
        with self.assertRaises(can.CanError):
            can.parse_frame("no-hash")                                # missing '#'
        with self.assertRaises(can.CanError):
            can.parse_frame("7DF#ZZ")                                 # not hex
        frames = [can.Frame(0x123, b"\x01"), can.Frame(0x123, b"\x02"), can.Frame(0x7E8, b"")]
        self.assertEqual(can.summarize(frames)[0], ("123", 2))       # most frequent first
        packed = can.CAN_FRAME.pack(0x7E8, 3, bytes([0x41, 0x0D, 0x28]) + b"\x00" * 5)
        f = can._parse(packed)
        self.assertEqual((f.id_hex(), f.data), ("7E8", bytes([0x41, 0x0D, 0x28])))
        def fake_pid(iface, pid, timeout=1.0):
            return {0x0D: bytes([40]), 0x0C: bytes([0x0F, 0xA0])}.get(pid)
        with mock.patch("flipflop.can.obd_pid", side_effect=fake_pid):
            vals = dict(can.obd_basics("vcan0"))
        self.assertEqual(vals["속도"], "40 km/h")
        self.assertEqual(vals["RPM"], str((0x0F * 256 + 0xA0) // 4))  # 1000

    def test_wifi_pmkid_parse_and_crack_guards(self):
        from flipflop import wifi
        self.assertEqual(wifi._mac("aabbccddeeff"), "AA:BB:CC:DD:EE:FF")
        self.assertEqual(wifi._essid("464c4950"), "FLIP")            # hex -> text
        p = self.root / "cap.22000"
        p.write_text(
            "WPA*01*ab*aabbccddeeff*112233445566*464c4950*x\n"
            "WPA*01*cd*aabbccddeeff*112233445566*464c4950*x\n"       # dup -> deduped
            "WPA*02*ef*001122334455*665544332211*6d796e6574*x\n")
        self.assertEqual(wifi._parse_22000(str(p)),
                         [("AA:BB:CC:DD:EE:FF", "FLIP"), ("00:11:22:33:44:55", "mynet")])
        show = "WPA*01*x*aabbccddeeff*y*464c4950*z:hunter2\n"
        self.assertEqual(wifi._parse_cracked(show), [("FLIP", "hunter2")])
        with self.assertRaises(wifi.WifiError):
            wifi.crack("/no/such/hash.22000")                        # no hash -> guarded

    def test_wifi_wps_parse(self):
        from flipflop import wifi
        wash = ("BSSID               Ch  dBm  WPS  Lck  ESSID\n"
                "------------------------------------------------\n"
                "AA:BB:CC:DD:EE:FF    6  -50  2.0  No   My Home AP\n"
                "11:22:33:44:55:66   11  -70  1.0  Yes  Cafe\n"
                "garbage row\n")
        aps = wifi._parse_wash(wash)
        self.assertEqual(aps[0], ("AA:BB:CC:DD:EE:FF", "6", "My Home AP"))
        self.assertEqual(aps[1], ("11:22:33:44:55:66", "11", "Cafe"))
        res = wifi._parse_reaver("[+] WPS PIN: '12345670'\n[+] WPA PSK: 'secretpass'\n"
                                 "[+] AP SSID: 'My Home AP'\n")
        self.assertEqual((res["pin"], res["psk"], res["ssid"]),
                         ("12345670", "secretpass", "My Home AP"))

    def test_subghz_parse_and_summarize(self):
        from flipflop import subghz
        lines = ('{"model":"Honeywell","id":123,"channel":1}\n'
                 'not-json\n'
                 '{"model":"Honeywell","id":123,"channel":1}\n'
                 '{"model":"TPMS","id":"0xAB","button":2}\n')
        evs = subghz._parse(lines)
        self.assertEqual(len(evs), 3)
        self.assertEqual((evs[0].model, evs[0].ident, evs[0].extra),
                         ("Honeywell", "123", "channel=1"))
        seen = dict(subghz.summarize(evs))
        self.assertEqual(seen["Honeywell #123"], 2)                 # deduped+counted
        self.assertIn("TPMS #0xAB", seen)

    def test_ble_and_ir_helpers(self):
        from flipflop import ble, ir
        devs = ble._parse_devices(
            "Device AA:BB:CC:DD:EE:01 Galaxy Buds\n"
            "not a device line\n"
            "Device AA:BB:CC:DD:EE:02 \n")
        self.assertEqual(len(devs), 2)
        self.assertEqual((devs[0].mac, devs[0].name), ("AA:BB:CC:DD:EE:01", "Galaxy Buds"))
        self.assertEqual(devs[1].name, "")                          # unnamed device kept
        (self.root / "ir-1.ir").write_bytes(b"x")
        (self.root / "ir-2.ir").write_bytes(b"y")
        (self.root / "note.txt").write_text("no")
        self.assertEqual([os.path.basename(p) for p in ir.saved(str(self.root))],
                         ["ir-1.ir", "ir-2.ir"])                     # only .ir files

    def test_badusb_compiles_payload(self):
        from flipflop import badusb
        ops = badusb.compile_payload(
            "REM comment\nSTRING Ab\nENTER\nGUI r\nDELAY 100\n")
        reports = [v for k, v in ops if k == "report"]
        self.assertEqual(reports[0], bytes([0x02, 0, 0x04, 0, 0, 0, 0, 0]))   # Shift+A
        self.assertEqual(reports[1], bytes(8))                                # release
        self.assertEqual(reports[2], bytes([0, 0, 0x05, 0, 0, 0, 0, 0]))      # b
        self.assertIn(bytes([0, 0, 0x28, 0, 0, 0, 0, 0]), reports)            # ENTER
        self.assertIn(bytes([0x08, 0, 0x15, 0, 0, 0, 0, 0]), reports)         # GUI+r
        self.assertIn(("delay", 0.1), ops)
        with self.assertRaises(badusb.BadUsbError):                           # no gadget
            badusb.run_payload("STRING hi", hidg="/no/such/hidg9")
        self.assertTrue(any(os.path.basename(p) == "demo.txt"
                            for p in badusb.list_payloads()))                 # ships demo

    def test_console_snapshot_and_tui_dispatch(self):
        import contextlib
        import io
        self.eng()
        from flipflop import console, tui
        from flipflop.core import Engagement
        eng = Engagement(self.root)
        eng.audit.write("wifi_scan", count="3")
        snap = console.snapshot(eng)
        self.assertEqual(snap["scope"]["name"], "t")
        self.assertEqual(len(snap["hardware"]), 9)                  # capability slots
        self.assertGreaterEqual(snap["counts"]["audit"], 1)
        self.assertEqual(snap["audit"][-1]["event"], "wifi_scan")
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):                     # dispatch prints ANSI
            self.assertFalse(tui.dispatch(eng, "quit"))            # quit stops the loop
            for cmd in ("help", "status", "scope", "hw", "audit", "findings", "nope"):
                self.assertTrue(tui.dispatch(eng, cmd))            # others continue, no crash

    def test_dashboard_server_token_and_api(self):
        import json as J
        import re
        import threading
        import urllib.error
        import urllib.request
        self.eng()
        from flipflop.core import Engagement
        from flipflop.dashboard import make_server
        server, _ = make_server(Engagement(self.root), port=0)   # ephemeral port
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        try:
            html = urllib.request.urlopen(base + "/").read().decode()
            tok = re.search(r'TOKEN="([^"]+)"', html).group(1)
            with self.assertRaises(urllib.error.HTTPError) as cm:                # no token
                urllib.request.urlopen(base + "/api/state")
            self.assertEqual(cm.exception.code, 403)
            req = urllib.request.Request(base + "/api/state", headers={"X-Token": tok})
            data = J.loads(urllib.request.urlopen(req).read())                   # live snapshot
            self.assertIn("hardware", data)
            self.assertEqual(data["scope"]["name"], "t")
            req = urllib.request.Request(base + "/api/action", data=b'{"name":"nope"}',
                                         headers={"X-Token": tok, "Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as cm:                # unknown action
                urllib.request.urlopen(req)
            self.assertEqual(cm.exception.code, 400)
        finally:
            server.shutdown()

    def test_serialcon_over_pty(self):
        import os as _os
        from flipflop import serialcon
        self.assertGreater(serialcon._printable_score(b"login: root\n"), 0.9)
        self.assertLess(serialcon._printable_score(bytes([0x80, 0x81, 0xfe, 0xff])), 0.1)
        master, slave = _os.openpty()
        dev = _os.ttyname(slave)
        try:
            _os.write(master, b"U-Boot 2021.01\r\nHit any key to stop autoboot\r\n")
            self.assertIn("U-Boot", serialcon.capture(dev, 115200, seconds=1))
            _os.write(master, b"login: ")                              # detect finds text
            res = serialcon.detect_baud(dev, candidates=[115200, 9600], seconds_each=0.4)
            self.assertIsNotNone(res)
            self.assertIn("login", res["sample"])
            serialcon.send_line(dev, 115200, "help", wait=0.2)         # writes to the device
            self.assertIn("help", _os.read(master, 64).decode())       # master sees it
            import struct as _st                                        # custom baud (K-line)
            fd = serialcon._open(dev, serialcon.KLINE_BAUD)
            buf = bytearray(_st.calcsize(serialcon._TERMIOS2))
            import fcntl as _f
            _f.ioctl(fd, serialcon._TCGETS2, buf, True)
            self.assertEqual(_st.unpack(serialcon._TERMIOS2, buf)[24], 10400)
            _os.close(fd)
        finally:
            _os.close(master)
            _os.close(slave)

    def test_kline_framing_and_init(self):
        import os as _os
        from flipflop import kline, serialcon
        # checksum + build/parse round-trip
        frame = kline.build_request(bytes([kline.READ_ECU_ID, 0x9B]))
        self.assertEqual(frame[-1], sum(frame[:-1]) & 0xFF)
        msgs = kline.parse_responses(frame)
        self.assertEqual(len(msgs), 1)
        self.assertTrue(msgs[0]["ok"])
        self.assertEqual(msgs[0]["data"], bytes([kline.READ_ECU_ID, 0x9B]))
        # DTC decoding (ISO 15031-6)
        self.assertEqual(kline._decode_dtcs(bytes([0x01, 0x23, 0x00, 0x00])), ["P0123"])
        # Session.request over a pty: master plays the ECU (no wire echo there)
        master, slave = _os.openpty()
        dev = _os.ttyname(slave)
        try:
            fd = serialcon._open(dev, kline.BAUD, write=True)
            sess = kline.Session(dev, fd, (0x08, 0x8F))
            reply = kline.build_request(bytes([kline.START_COMM + kline.POSITIVE, 0xEA, 0x8F]),
                                        target=kline.TESTER, source=kline.ECU)
            _os.write(master, reply)
            got = sess.request(kline.START_COMM, wait=0.3)
            self.assertTrue(any(m["data"] and m["data"][0] == kline.START_COMM + kline.POSITIVE
                                for m in got))
            _os.close(fd)
            # slow_init reads the 0x55 sync + two key bytes
            _os.write(master, bytes([0x55, 0x08, 0x8F]))
            s2 = kline.slow_init(dev)
            self.assertEqual(s2.keybytes, (0x08, 0x8F))
            # clear_dtcs: ECU sends the positive 0x54 response
            clear = kline.build_request(bytes([kline.CLEAR_DTC + kline.POSITIVE]),
                                        target=kline.TESTER, source=kline.ECU)
            _os.write(master, clear)
            self.assertTrue(kline.clear_dtcs(s2))
            _os.close(s2.fd)
        finally:
            _os.close(master)
            _os.close(slave)
        # protocol naming + auto_init failure path (nothing answers)
        self.assertEqual(kline.protocol_name((0x08, 0x8F)), "KWP2000 (ISO 14230)")
        self.assertEqual(kline.protocol_name((0x08, 0x08)), "ISO 9141-2")
        m2, s2fd = _os.openpty()
        try:
            with self.assertRaises(kline.KLineError):
                kline.auto_init(_os.ttyname(s2fd))
        finally:
            _os.close(m2)
            _os.close(s2fd)

    def test_phone_authorize_in_place(self):
        from flipflop import phone as phmod
        from flipflop.device import Device
        from flipflop.pages import List as LPage
        from flipflop.prep import Prep
        self.eng()                                             # scoped+active engagement, no devices
        dev = Device(self.root)
        p = phmod.Phone(serial="UDID42", os="ios", state="ready",
                        model="iPhone10,4", version="16.7.12")
        real = phmod.plan
        phmod.plan = lambda ph: phmod.Plan(tool="palera1n", summary="탈옥", notes=[], step="checkm8")
        try:
            dev._phone(p)                                      # blocked → 예/아니오 confirm, not a dead end
            top = dev._stack[-1]
            self.assertIsInstance(top, LPage)
            self.assertEqual(top.title, "진단 대상으로 추가?")
            self.assertNotIn("UDID42", dev.eng.scope.devices)
            top.pos = 0
            dev.press("ok")                                    # 예
            self.assertIn("UDID42", dev.eng.scope.devices)     # authorized + persisted
            self.assertIn('"UDID42"', (self.root / "engagement.toml").read_text())
            self.assertIsInstance(dev._stack[-1], Prep)        # straight to jailbreak screen
            events = [json.loads(l)["event"]
                      for l in (self.root / "audit.jsonl").read_text().splitlines()]
            self.assertIn("scope_device_add", events)
        finally:
            phmod.plan = real

    def test_host_authorize_in_place(self):
        import time
        from flipflop.device import Device
        from flipflop.pages import List as LPage
        from flipflop.scope import ScopeError as SE
        self.eng()                                             # scoped+active, 127.0.0.0/8 only
        dev = Device(self.root)

        class M:                                               # minimal module stand-in
            name, icon, help, side, suffixes = "정찰", "target", "", "one", []

        target = "203.0.113.9"                                 # out of scope
        real_run = dev.eng.run
        dev.eng.run = lambda mod, tgt: (_ for _ in ()).throw(
            SE(f"{tgt} ({tgt}): 승인 범위 밖입니다"))
        dev._run(M(), target)                                  # runs in a thread
        page = None
        for _ in range(200):
            top = dev._stack[-1]
            if isinstance(top, LPage) and top.title.startswith("정찰"):
                page = top
                break
            time.sleep(0.01)
        self.assertIsNotNone(page)                             # 예/아니오, not a dead end
        self.assertNotIn(target, dev.eng.scope.targets)
        page.pos = 0
        dev.eng.run = lambda mod, tgt: iter(())                # retry succeeds, no findings
        dev.press("ok")                                        # 예
        self.assertIn(target, dev.eng.scope.targets)           # authorized + persisted
        self.assertIn(target, (self.root / "engagement.toml").read_text())
        dev.eng.run = real_run

    def test_guard_audits_nearby_aps(self):
        from flipflop.wifi import AP, audit_aps
        aps = [
            AP("Corp", "AA:00:00:00:00:01", "6", "80%", "WPA2"),
            AP("Corp", "AA:00:00:00:00:02", "11", "60%", "열림"),   # evil-twin: open clone
            AP("Cafe", "DD:00:00:00:00:01", "1", "50%", "열림"),     # open
            AP("Old", "11:00:00:00:00:01", "6", "40%", "WEP"),       # weak
            AP("", "99:00:00:00:00:01", "3", "30%", "WPA2"),         # hidden
            AP("Safe", "BB:00:00:00:00:01", "6", "70%", "WPA2/3"),   # fine -> no finding
        ]
        found = audit_aps(aps)
        self.assertEqual(found[0][0], "high")                        # most serious first
        self.assertIn("이블 트윈", found[0][1])
        sevs = [sev for sev, _, _ in found]
        self.assertIn("medium", sevs)                                # WEP
        self.assertIn("info", sevs)                                  # hidden SSID
        self.assertFalse(any("Safe" in title for _, title, _ in found))
        self.assertEqual(audit_aps([aps[5]]), [])                    # a clean AP: nothing to flag


class UpdaterTests(Base):
    def _git(self, *a, cwd):
        subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))

    def test_check_and_apply_over_local_remote(self):
        import importlib
        pkg = Path("flipflop").resolve()
        work = self.root
        remote, inst = work / "remote", work / "inst"

        remote.mkdir()
        self._git("init", "-q", "-b", "main", cwd=remote)
        shutil.copytree(pkg, remote / "flipflop", ignore=shutil.ignore_patterns("__pycache__"))
        self._git("add", "-A", cwd=remote)
        self._git("commit", "-q", "-m", "v1", cwd=remote)

        inst.mkdir()                                     # an older install, version 0.9.0, no .commit
        shutil.copytree(pkg, inst / "flipflop", ignore=shutil.ignore_patterns("__pycache__"))
        (inst / "flipflop" / "__init__.py").write_text('__version__ = "0.9.0"\n')

        env = {"FLIPFLOP_INSTALL": str(inst), "FLIPFLOP_REPO": str(remote),
               "FLIPFLOP_BRANCH": "main"}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            import flipflop.update as U
            importlib.reload(U)
            st = U.check()
            self.assertTrue(st["update"])
            self.assertEqual(st["version"], "0.9.0")

            res = U.apply()                              # installs the remote's 1.0.0
            self.assertEqual(res["version"], __import__("flipflop").__version__)
            self.assertEqual((inst / "flipflop" / ".commit").read_text().strip(), res["to"])
            self.assertFalse(U.check()["update"])        # now up to date

            (remote / "flipflop" / "__init__.py").write_text('__version__ = "9.9.9"\n')
            self._git("add", "-A", cwd=remote)
            self._git("commit", "-q", "-m", "bump", cwd=remote)
            self.assertTrue(U.check()["update"])          # sees the new commit
            self.assertEqual(U.apply()["version"], "9.9.9")
            self.assertFalse(U.check()["update"])
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            importlib.reload(U)

    def test_token_injected_and_scrubbed(self):
        import flipflop.update as U
        self.assertEqual(
            U._scrub("fatal: https://x-access-token:ghp_secret@github.com/x refused"),
            "fatal: https://x-access-token:***@github.com/x refused")
        os.environ["FLIPFLOP_TOKEN"] = "ghp_demo"
        try:
            url = U._auth_url("https://github.com/woongmur/flipflop.git")
            self.assertEqual(url, "https://x-access-token:ghp_demo@github.com/woongmur/flipflop.git")
            # an already-authed URL is left alone
            self.assertEqual(U._auth_url("https://u:p@host/x.git"), "https://u:p@host/x.git")
        finally:
            os.environ.pop("FLIPFLOP_TOKEN", None)


if __name__ == "__main__":
    unittest.main()

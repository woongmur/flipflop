from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from . import flipperlink, phone, secret
from .core import Engagement, load_modules
from .report import LABEL, save
from .scope import ScopeError


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="flipflop", description="승인 범위 기반 휴대용 점검 콘솔")
    ap.add_argument("-e", "--engagement", type=Path, default=Path("."), help="프로젝트 폴더")
    sub = ap.add_subparsers(dest="cmd")
    web = sub.add_parser("web", help="브라우저 화면 (기본)")
    web.add_argument("--port", type=int, default=8765)
    sub.add_parser("fb", help="리눅스 프레임버퍼 전체 화면 (핸드헬드 이미지용)")
    gui = sub.add_parser("gui", help="가상 기기 창 (데스크탑 이미지용)")
    gui.add_argument("--fullscreen", action="store_true", help="전체 화면(키오스크)로 시작")
    sub.add_parser("tui", help="터미널 오퍼레이터 콘솔 (CLI)")
    dash = sub.add_parser("dash", help="웹 오퍼레이터 대시보드 (PC·브라우저)")
    dash.add_argument("--port", type=int, default=8770)
    sub.add_parser("init", help="프로젝트 폴더 만들기")
    sub.add_parser("list", help="모듈 목록")
    run = sub.add_parser("run", help="모듈 실행")
    run.add_argument("module")
    run.add_argument("target")
    ph = sub.add_parser("phone", help="진단폰 준비 (Magisk, palera1n)")
    ph.add_argument("action", choices=["list", "prep", "restore"])
    ph.add_argument("serial", nargs="?")
    sub.add_parser("pull", help="USB로 연결한 Flipper Zero에서 캡처 복사")
    sub.add_parser("passwd", help="언락 비밀번호 설정 (root)")
    sub.add_parser("report", help="보고서 생성")
    sub.add_parser("audit", help="감사 로그 검증")
    upd = sub.add_parser("update", help="최신 코드로 자기 업데이트 (리빌드 불필요)")
    upd.add_argument("action", nargs="?", choices=["check", "apply", "auto"], default="check")
    args = ap.parse_args(argv)
    if args.cmd is None:
        args.cmd, args.port = "web", 8765
    try:
        return _dispatch(args)
    except (ScopeError, phone.PhoneError, flipperlink.LinkError, ValueError, OSError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _dispatch(args) -> int:
    if args.cmd == "init":
        print(f"생성: {Engagement.init(args.engagement)}")
        return 0
    if args.cmd == "list":
        for m in load_modules().values():
            print(f"{m.side:<5}{m.id:<9}{m.help}")
        return 0
    if args.cmd == "update":
        from . import update as upd
        conf = upd.config()
        if args.action in ("check", "auto"):
            st = upd.check(conf)
            print(f"현재 {st['version']}  배포 {st['deployed'][:8] or '-'}  최신 {st['latest'][:8]}  ({st['branch']})")
            if not st["update"]:
                print("최신입니다.")
                return 0
            if args.action == "check" or not upd.auto_on(conf):
                print("업데이트가 있습니다." + ("" if args.action == "check" else " (AUTO 꺼짐 — 'flipflop update apply')"))
                return 0
        res = upd.apply(conf, log=lambda s: print(s, flush=True))
        print(f"업데이트 완료: {res['version']} ({res['to'][:8]})")
        return 0
    if args.cmd == "passwd":
        first = getpass.getpass("새 언락 비밀번호: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
        if sys.stdin.isatty() and getpass.getpass("한 번 더: ") != first:
            raise ValueError("두 비밀번호가 다릅니다")
        secret.store(first)
        print("저장했습니다.")
        return 0
    if args.cmd == "tui":
        from .tui import run as run_tui
        run_tui(Engagement(args.engagement))
        return 0
    if args.cmd == "dash":
        from .dashboard import make_server
        server, url = make_server(Engagement(args.engagement), args.port)
        print(f"오퍼레이터 대시보드: {url}  (브라우저 풀스크린 권장)", flush=True)
        server.serve_forever()
        return 0
    if args.cmd in ("web", "fb", "gui"):
        from .device import Device
        device = Device(args.engagement)  # shows a broken scope file on screen
        if args.cmd == "fb":
            from .fb import run as run_fb
            run_fb(device)
        elif args.cmd == "gui":
            from .gui import run as run_gui
            run_gui(device, fullscreen=getattr(args, "fullscreen", False))
        else:
            from .webui import make_server
            server, url = make_server(device, args.port)
            print(f"이 기기의 브라우저에서 여세요: {url}", flush=True)
            server.serve_forever()
        return 0
    eng = Engagement(args.engagement)
    if args.cmd == "run":
        module = load_modules().get(args.module)
        if module is None:
            raise ValueError(f"모르는 모듈: {args.module}")
        for f in eng.run(module, args.target):
            print(f"[{LABEL[f.severity]}] {f.title}" + (f" - {f.detail}" if f.detail else ""))
    elif args.cmd == "pull":
        for path in (saved := flipperlink.pull(eng)):
            print(path)
        print(f"새 파일 {len(saved)}개")
    elif args.cmd == "phone":
        if args.action == "list":
            for p in phone.scan():
                print(f"{p.serial}  {p.model or p.os} {p.version}  {phone.plan(p).summary}  {phone.check(eng, p)}")
        elif not args.serial:
            raise ValueError("시리얼을 적으세요. 확인: flipflop phone list")
        else:
            getattr(phone.Workshop(eng, args.serial, input, getpass.getpass, print), args.action)()
    elif args.cmd == "report":
        print(f"저장: {save(eng)}")
    elif args.cmd == "audit":
        count, head = eng.audit.verify()
        print(f"정상: {count}건, 마지막 해시 {head}")
    return 0
